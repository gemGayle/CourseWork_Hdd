from collections import deque
from dataclasses import dataclass
from cache import SegmentedLRU

from disk import Disk, FifoDisk, LookDisk, NLookDisk

@dataclass
class Process:
    name: str
    operations: list

    remaining_us: int = 0
    phase: str = "new"
    index: int = 0

    @property
    def action(self):
        return self.operations[self.index][0]

    @property
    def sector(self):
        return self.operations[self.index][1]

def simulate(scenario: dict) -> list:
    system = scenario["system"]
    config = Disk(**scenario["disk"])

    if config.strategy == "FIFO":
        disk = FifoDisk(config)
    elif config.strategy == "LOOK":
        disk = LookDisk(config)
    elif config.strategy == "NLOOK":
        disk = NLookDisk(config)
    else:
        raise ValueError(f"Unknown disk strategy: {config.strategy}")

    # track_read_max diagnostic
    # print(f"Driver: {type(disk).__name__}, track_read_max: {config.track_read_max}")

    quantum = system.get("quantum_us", 20000)
    if quantum <= 0:
        raise ValueError("Quantum must be positive.")

    specs = scenario.get("processes")
    if specs is None:
        specs = [scenario["process"]]

    ready = deque()

    for spec in specs:
        operations = spec["operations"]

        if not operations:
            raise ValueError(f"Process {spec['name']} has no operations.")

        for operation in operations:
            if len(operation) != 2 or operation[0] not in ("read", "write"):
                raise ValueError(f"Invalid operation for {spec['name']}: {operation}")

        process = Process(
            name=spec["name"],
            operations=operations,
        )
        ready.append(process)

    current = None
    slice_left = 0
    now = 0
    irq_at = None

    buffer_count = system["buffers"]
    if buffer_count < 1:
        raise ValueError("The system needs at least one buffer")

    right_limit = system.get("right_segment_size", min(2, buffer_count - 1))
    if not 0 <= right_limit < buffer_count:
        raise ValueError("right_segment_size must be smaller than buffers")

    lru = SegmentedLRU(right_limit)

    dirty = set()
    writeback = {}
    buffers = {}
    waiting = {}
    buffer_waiters = deque()
    free_buffers = list(range(buffer_count))
    journal = []

    def log(component, message):
        journal.append(f"{now:>7} us | {component:<5} | {message}")

    def start_disk():
        deadline = disk.start_io(now)
        operation, sector = disk.active_req
        log(config.strategy, f"Start {operation}({sector}), IRQ at {deadline} us.")
        return deadline

    def finish_operation(process):
        process.index += 1
        process.phase = "new"
        process.remaining_us = 0

    while current is not None or ready or irq_at is not None:
        if irq_at == now:
            command, sector = disk.finish_io()
            log("IRQ", f"Completed {command}({sector}).")

            if command == "READ":
                lru.add_loaded(sector)
                log("CACHE", f"Loaded sector {sector}: {lru}")

                for position, process in enumerate(waiting.pop(sector)):
                    process.phase = "loaded" if position == 0 else "resume"
                    process.remaining_us = 0
                    ready.append(process)
                    log("CPU", f"{process.name} is ready.")
            else:
                target = writeback.pop(sector)
                disk.enqueue_io("READ", target)

            while buffer_waiters:
                ready.append(buffer_waiters.popleft())

            cost = system["interrupt_us"]
            now += cost

            if current is not None:
                slice_left -= cost

            irq_at = start_disk() if disk.queue else None
            continue

        if current is None:
            if not ready:
                log("CPU", f"Idle for {irq_at - now} us.")
                now = irq_at
                continue

            current = ready.popleft()
            slice_left = quantum
            log("CPU", f"Run {current.name} in {current.phase}.")

        if current.phase == "user" and current.remaining_us == 0:
            finish_operation(current)

        if current.index == len(current.operations):
            log("CPU", f"{current.name} exited.")
            current = None
            continue

        if current.phase in ("new", "prepare", "user") and slice_left <= 0:
            ready.append(current)
            log("CPU", f"Quantum expired for {current.name}.")
            current = None
            continue

        if current.phase == "new":
            if current.action == "write":
                current.phase = "prepare"
                current.remaining_us = system["before_write_us"]
            else:
                current.phase = "syscall"
                current.remaining_us = system["syscall_read_us"]
                log("CPU", f"{current.name} invokes read({current.sector}).")

        if current.phase == "prepare" and current.remaining_us == 0:
            current.phase = "syscall"
            current.remaining_us = system["syscall_write_us"]
            log("CPU", f"{current.name} invokes write({current.sector}).")

        if current.remaining_us > 0:
            step = current.remaining_us

            if current.phase in ("prepare", "user"):
                step = min(step, slice_left)

            if irq_at is not None:
                step = min(step, irq_at - now)

            log("CPU", f"{current.name}: {current.phase} for {step} us.")

            now += step
            current.remaining_us -= step
            slice_left -= step
            continue

        #buffer change in cache
        sector = current.sector

        if sector in writeback:
            buffer_waiters.append(current)
            log("CACHE", f"{current.name} waits for WRITE({sector}).")

        elif sector in waiting:
            waiting[sector].append(current)
            log("CACHE", f"{current.name} waits for existing READ({sector})")

        elif sector in buffers:
            if current.phase != "loaded":
                lru.touch(sector)
                log("CACHE", f"Hit for {current.name}, sector {sector}: {lru}")

            if current.action == "write":
                dirty.add(sector)
                log("CACHE", f"{current.name} modified sector {sector}: dirty.")
                finish_operation(current)
            else:
                current.phase = "user"
                current.remaining_us = system["after_read_us"]

            continue

        else:
            victim = None

            if free_buffers:
                buffer_id = free_buffers.pop()
            else:
                victim = lru.pop_victim()

                if victim is None:
                    buffer_waiters.append(current)
                    log("CACHE", f"{current.name} waits for an available buffer")
                    current = None
                    continue

                buffer_id = buffers.pop(victim)

            buffers[sector] = buffer_id
            waiting[sector] = [current]

            if victim in dirty:
                dirty.remove(victim)
                writeback[victim] = sector
                log("CACHE", f"Evict dirty sector {victim} before loading {sector}")
                disk.enqueue_io("WRITE", victim)
            else:
                if victim is not None:
                    log(
                        "CACHE",
                        f"Evict clean sector {victim}; "
                        f"reuse buffer {buffer_id} for sector {sector}"
                    )

                disk.enqueue_io("READ", sector)

            if irq_at is None:
                irq_at = start_disk()

        log("CPU", f"{current.name} blocked.")
        current = None

    for sector, buffer_id in buffers.items():
        if sector in dirty:
            disk.enqueue_io("WRITE", sector)
        else:
            log("CACHE", f"Release clean buffer {buffer_id} for sector {sector}")

    while disk.queue:
        now = start_disk()
        _, sector = disk.finish_io()

        log("IRQ", f"Completed WRITE({sector})")
        now += system["interrupt_us"]

        dirty.remove(sector)
        log("CACHE", f"Release buffer {buffers[sector]} for sector {sector}")

    return journal
from collections import deque
from dataclasses import dataclass
from cache import SegmentedLRU

from disk import Disk, FifoDisk

@dataclass
class Process:
    name: str
    operations: list

    remaining_us: int
    phase: str = "syscall"
    index: int = 0

    @property
    def sector(self) -> int:
        return self.operations[self.index][1]

def simulate(scenario: dict) -> list:
    system = scenario["system"]
    config = Disk(**scenario["disk"])
    disk = FifoDisk(config)

    quantum = system.get("quantum_us", 20000)
    if config.strategy != "FIFO" or quantum <= 0:
        raise ValueError("Expected FIFO and positive quantum.")

    specs = scenario.get("processes")
    if specs is None:
        specs = [scenario["process"]]

    ready = deque()

    for spec in specs:
        operations = spec["operations"]

        if not operations:
            raise ValueError(f"Process {spec['name']} has no operations.")

        for operation in operations:
            if len(operation) != 2 or operation[0] != "read":
                raise ValueError(
                    f"Expected ['read', sector] for process {spec['name']}."
                )

        process = Process(
            name=spec["name"],
            operations=operations,
            remaining_us=system["syscall_read_us"]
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
        log("FIFO", f"Start {operation}({sector}), IRQ at {deadline} us.")
        return deadline

    def enter_user(process):
        process.phase = "user"
        process.remaining_us = system["after_read_us"]

    while current is not None or ready or irq_at is not None:
        if irq_at == now:
            operation, sector = disk.finish_io()
            log("IRQ", f"Completed {operation}({sector})")

            lru.add_loaded(sector)
            log("CACHE", f"Loaded sector {sector}: {lru}")

            waiters = waiting.pop(sector)

            for position, process in enumerate(waiters):
                if position == 0:
                    enter_user(process)
                else:
                    process.phase = "resume_read"
                    process.remaining_us = 0

                ready.append(process)
                log("CPU",f"{process.name} is ready")

            while buffer_waiters:
                process = buffer_waiters.popleft()
                ready.append(process)
                log("CPU", f"{process.name} ready to retry buffer allocation")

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
            log("CPU", f"{current.name} finished processing sector {current.sector}.")
            current.index += 1

            if current.index == len(current.operations):
                log("CPU", f"{current.name} exited.")
                current = None
                continue

            current.phase = "syscall"
            current.remaining_us = system["syscall_read_us"]

            if slice_left <= 0:
                log("CPU", f"Quantum expired for {current.name}.")
                ready.append(current)
                current = None
            else:
                log("CPU", f"{current.name} invokes read({current.sector}).")

            continue

        if current.phase == "user" and slice_left <= 0:
            ready.append(current)
            log("CPU", f"Quantum expired for {current.name}.")
            current = None
            continue

        if current.remaining_us > 0:
            step = current.remaining_us

            if current.phase == "user":
                step = min(step, slice_left)

            if irq_at is not None:
                step = min(step, irq_at - now)

            log("CPU", f"{current.name}: {current.phase} for {step} us.")

            now += step
            current.remaining_us -= step
            slice_left -= step
            continue

        sector = current.sector
        print(f"DEBUG: sector={sector!r}, type={type(sector).__name__}")

        if sector in waiting:
            waiting[sector].append(current)
            log("CACHE", f"{current.name} waits for existing READ({sector})")

        elif sector in buffers:
            lru.touch(sector)
            log("CACHE", f"Hit for {current.name}, sector {sector}: {lru}")
            enter_user(current)
            continue


        else:
            if free_buffers:
                buffer_id = free_buffers.pop()

            else:
                victim = lru.pop_victim()

                if victim is None:
                    buffer_waiters.append(current)
                    log("CACHE", f"{current.name} waits for available buffer")
                    current = None
                    continue

                buffer_id = buffers.pop(victim)

                log("CACHE",f"Evict clean sector {victim}; "
                            f"reuse buffer {buffer_id} for sector {sector}")

            buffers[sector] = buffer_id
            waiting[sector] = [current]
            disk.enqueue_io("READ", sector)

            if irq_at is None:
                irq_at = start_disk()

        log("CPU", f"{current.name} blocked.")

        current = None

    for sector, buffer_id in buffers.items():
        log("CACHE", f"Release clean buffer {buffer_id} for sector {sector}.")

    return journal
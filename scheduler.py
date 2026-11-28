from collections import deque
from dataclasses import dataclass

from disk import Disk, FifoDisk

@dataclass
class Process:
    name: str
    sector: int
    remaining_us: int
    phase: str = "syscall"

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
        ops = spec["operations"]

        if len(ops) != 1 or ops[0][0] != "read":
            raise ValueError("Expected one read for process.")

        ready.append(
            Process(spec["name"], ops[0][1], system["syscall_read_us"])
        )

    current = None
    slice_left = 0
    now = 0
    irq_at = None

    buffers = {}
    waiting = {}
    free_buffers = list(range(system["buffers"]))
    journal = []

    def log(component, message):
        journal.append(f"{now:>7} us | {component:<5} | {message}")

    def start_disk():
        deadline = disk.start_read(now)
        log("FIFO", f"Start READ({disk.active_sector}), IRQ at {deadline} us.")
        return deadline

    def enter_user(process):
        process.phase = "user"
        process.remaining_us = system["after_read_us"]

    while current is not None or ready or irq_at is not None:
        if irq_at == now:
            sector = disk.finish_read()
            log("IRQ", f"Completed READ({sector}).")

            for process in waiting.pop(sector):
                enter_user(process)
                ready.append(process)
                log("CPU", f"{process.name} is ready.")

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
            log("CPU", f"{current.name} exited.")
            current = None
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

        if sector in waiting:
            waiting[sector].append(current)
            log("CACHE", f"{current.name} waits for existing READ({sector}).")

        elif sector in buffers:
            log("CACHE", f"Hit for {current.name}, sector {sector}.")
            enter_user(current)
            continue

        else:
            if not free_buffers:
                raise ValueError("This scenario needs buffer eviction (stage 3).")

            buffers[sector] = free_buffers.pop()
            waiting[sector] = [current]

            disk.enqueue_read(sector)

            if irq_at is None:
                irq_at = start_disk()

        log("CPU", f"{current.name} blocked.")
        current = None

    for sector, buffer_id in buffers.items():
        log("CACHE", f"Release clean buffer {buffer_id} for sector {sector}.")

    return journal
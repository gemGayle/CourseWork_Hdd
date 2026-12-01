import json
from pathlib import Path

from scheduler import simulate

#Scenarios
read_100 = "read_100.json"
repeat_read_100 = "repeat_read_100.json"
two_read_100 = "two_read_100.json"
slow_cpu = "slow_cpu.json"

write_100 = "write_100.json"
mixed_read_write = "mixed_read_write.json"
shared_write_read_100 = "shared_write_read_100.json"

lru_segments = "lru_segments.json"
lru_clean_eviction = "lru_clean_eviction.json"
wait_for_buffer = "wait_for_buffer.json"

dirty_eviction = "dirty_eviction.json"
shared_dirty_one_buffer = "shared_dirty_one_buffer.json"

three_reads_fifo = "three_reads_fifo.json"
three_reads_look_1 = "three_reads_look_1.json"
three_reads_look_2 = "three_reads_look_2.json"

five_reads_fifo = "five_reads_fifo.json"
five_reads_look = "five_reads_look.json"

nlook_two_queues = "nlook_two_queues.json"
nlook_slow_cpu = "nlook_slow_cpu.json"
nlook_slow_disk = "nlook_slow_disk.json"

cache_right_0 = "cache_right_0.json"
cache_right_1 = "cache_right_1.json"

PROJECT_DIR = Path(__file__).resolve().parent

# Change scenario
SCENARIO_FILE = PROJECT_DIR / "scenarios" / shared_dirty_one_buffer

def main():
    with SCENARIO_FILE.open(encoding="utf-8") as file:
        scenario = json.load(file)

    print("Scenario:", SCENARIO_FILE.resolve())

    processes = scenario.get("processes")
    if processes is None:
        processes = [scenario["process"]]

    for process in processes:
        print("Operations:", process["name"], process["operations"])

    print("Buffer count:", scenario["system"]["buffers"])
    print("Right segment size:", scenario["system"].get("right_segment_size"))

    journal = simulate(scenario)
    report = "\n".join(journal) + "\n"

    print(report, end="")

    log_file = PROJECT_DIR / "logs" / f"{SCENARIO_FILE.stem}_log.txt"
    log_file.parent.mkdir(exist_ok=True)
    log_file.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
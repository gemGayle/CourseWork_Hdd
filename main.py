import json
from pathlib import Path

from scheduler import simulate

#Scenarios
read_100 = "read_100.json"
two_read_100 = "two_read_100.json"
slow_cpu = "slow_cpu.json"

PROJECT_DIR = Path(__file__).resolve().parent
SCENARIO_FILE = PROJECT_DIR / "scenarios" / two_read_100

def main():
    with SCENARIO_FILE.open(encoding="utf-8") as file:
        scenario = json.load(file)

    journal = simulate(scenario)
    report = "\n".join(journal) + "\n"

    print(report, end="")

    log_file = PROJECT_DIR / "logs" / f"{SCENARIO_FILE.stem}_log.txt"
    log_file.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
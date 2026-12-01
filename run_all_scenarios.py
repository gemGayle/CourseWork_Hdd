from pathlib import Path

import main as app

def main():
    scenario_dir = Path(__file__).resolve().parent / "scenarios"
    scenario_files = sorted(scenario_dir.glob("*.json"))

    if not scenario_files:
        raise SystemExit(f"No JSON scenarios found in {scenario_dir}")

    failed = []

    for number, scenario_file in enumerate(scenario_files, start=1):
        print(f"\n[{number}/{len(scenario_files)}] {scenario_file.name}")
        app.SCENARIO_FILE = scenario_file

        try:
            app.main()
        except Exception as error:
            failed.append(scenario_file.name)
            print(f"FAILED: {type(error).__name__}: {error}")

    completed = len(scenario_files) - len(failed)
    print(f"\nCompleted: {completed}/{len(scenario_files)}")

    if failed:
        raise SystemExit("Failed scenarios: " + ", ".join(failed))


if __name__ == "__main__":
    main()
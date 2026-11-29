import json
from pathlib import Path

from disk import Disk, FifoDisk


def test_fifo_read_write():
    scenario_file = Path(__file__).parent / "scenarios" / "wait_for_buffer.json"
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    disk = FifoDisk(Disk(**scenario["disk"]))

    # Both reqs in queue when disk starting
    disk.enqueue_io("READ", 100)
    disk.enqueue_io("WRITE", 110)

    read_end = disk.start_io(150)
    first_request = disk.finish_io()

    assert first_request == ("READ", 100), first_request
    assert read_end == 4166, read_end

    write_start = read_end + scenario["system"]["interrupt_us"]
    write_end = disk.start_io(write_start)
    second_request = disk.finish_io()

    assert second_request == ("WRITE", 110), second_request
    assert write_end == 8232, write_end

    print(f"{read_end} us: {first_request}")
    print(f"{write_end} us: {second_request}")
    print("FIFO read/write test passed.")


if __name__ == "__main__":
    test_fifo_read_write()
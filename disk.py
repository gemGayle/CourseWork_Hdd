from collections import deque
from dataclasses import dataclass

@dataclass
class Disk: #characteristics
    strategy: str
    tracks: int
    sectors_per_track: int
    init_track: int
    track_seek_us: int
    rewind_seek_us: int
    rotation_delay_us: int
    sector_access_us: int

class FifoDisk: #curr state
    def __init__(self, config: Disk):
        self.config = config #json disc params
        self.cur_track = config.init_track
        self.queue = deque()
        self.active_req = None

    def enqueue_io(self, operation: str, sector: int):
        if operation not in ("READ", "WRITE"):
            raise ValueError(f"Unknown disk operation: {operation}")

        total_sectors = self.config.tracks * self.config.sectors_per_track

        if not 0 <= sector < total_sectors:
            raise ValueError(f"Sector {sector} is out of range.")

        self.queue.append((operation, sector))

    def seek_time(self, target_track: int) -> int:
        # Calc time of transition to the tracks
        if target_track == self.cur_track:
            return 0

        distance = abs(target_track - self.cur_track)
        direct_time = distance * self.config.track_seek_us

        if target_track > self.cur_track:
            edge_track = self.config.tracks - 1
        else:
            edge_track = 0

        distance_from_edge = abs(edge_track - target_track)
        via_edge_time = (self.config.rewind_seek_us + distance_from_edge * self.config.track_seek_us)

        return min(direct_time, via_edge_time)

    def start_io(self, now_us: int) -> int:
        if self.active_req is not None:
            raise RuntimeError("Disk already active.")

        if not self.queue:
            raise RuntimeError("Disk queue is empty")

        self.active_req = self.queue.popleft()
        _, sector = self.active_req

        target_track = sector // self.config.sectors_per_track
        duration_us = (self.seek_time(target_track) + self.config.rotation_delay_us + self.config.sector_access_us)

        return now_us + duration_us

    def finish_io(self) -> tuple:
        if self.active_req is None:
            raise RuntimeError("No active disk request")

        operation, sector = self.active_req
        self.cur_track = sector // self.config.sectors_per_track
        self.active_req = None

        return operation, sector
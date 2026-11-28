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
        self.active_sector = None

    def enqueue_read(self, sector: int):
        #add req for readin in queue end
        total_sectors = self.config.tracks * self.config.sectors_per_track

        if not 0 <= sector < total_sectors:
            raise ValueError(f"sector {sector} is out of range")

        self.queue.append(sector)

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

    def start_read(self, now_us: int) -> int:
        # Start readin and return moment of future interruption
        if self.active_sector is not None:
            raise RuntimeError("Disk already active.")

        if not self.queue:
            raise RuntimeError("Queue is empty.")

        self.active_sector = self.queue.popleft()
        target_track = self.active_sector // self.config.sectors_per_track

        duration_us = (self.seek_time(target_track) + self.config.rotation_delay_us + self.config.sector_access_us)

        return now_us + duration_us

    def finish_read(self) -> int:
        #Finish active readin and return sector number
        if self.active_sector is None:
            raise RuntimeError("Немає активного читання.")

        sector = self.active_sector
        self.cur_track = sector // self.config.sectors_per_track
        self.active_sector = None

        return sector
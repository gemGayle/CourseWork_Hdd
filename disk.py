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
    track_read_max: int = 1
    nlook_queue_size: int = 1

''' FIFO - class '''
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

        self._queue_request((operation, sector))

    def _queue_request(self, request):
        self.queue.append(request)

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

    def next_request(self):
        return self.queue.popleft()

    def start_io(self, now_us: int) -> int:
        if self.active_req is not None:
            raise RuntimeError("Disk already active.")

        if not self.queue:
            raise RuntimeError("Disk queue is empty")

        self.active_req = self.next_request()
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

''' LOOK - class '''
class LookDisk(FifoDisk):
    def __init__(self, config: Disk):
        super().__init__(config)

        if config.track_read_max < 1:
            raise ValueError("track_read_max must be positive.")

        self.direction = 1
        self.last_sector = config.init_track * config.sectors_per_track
        self.track_run = 0

    def next_request(self):
        size = self.config.sectors_per_track

        # look req by sector number in the current direction
        requests = sorted(
            self.queue,
            key=lambda req: req[1],
            reverse=self.direction < 0
        )

        # after reachin the limit, can serve another track
        if self.track_run >= self.config.track_read_max:
            other_tracks = [
                req for req in requests
                if req[1] // size != self.cur_track
            ]

            if other_tracks:
                requests = other_tracks

        for req in requests:
            if (req[1] - self.last_sector) * self.direction >= 0:
                chosen = req
                break
        else:
            # No more reqs available in the current direction
            low = min(requests, key=lambda req: req[1])
            high = max(requests, key=lambda req: req[1])

            chosen = min((low, high), key=lambda req: self.seek_time(req[1] // size))

            if low[1] != high[1]:
                self.direction = 1 if chosen == low else -1
            elif chosen[1] != self.last_sector:
                self.direction = 1 if chosen[1] > self.last_sector else -1

        self.queue.remove(chosen)

        sector = chosen[1]
        if sector // size == self.cur_track:
            self.track_run += 1
        else:
            self.track_run = 1

        self.last_sector = sector
        return chosen

''' NLOOK - class '''
class NLookDisk(FifoDisk):
    def __init__(self, config: Disk):
        super().__init__(config)

        limit = config.nlook_queue_size
        if type(limit) is not int or limit < 1:
            raise ValueError("nlook_queue_size must be a positive integer")

    def _queue_request(self, request):
        if not self.queue or len(self.queue[-1]) == self.config.nlook_queue_size:
            self.queue.append([])

        self.queue[-1].append(request)

    def next_request(self):
        oldest = self.queue[0]
        first_sector = self.cur_track * self.config.sectors_per_track

        chosen = min(
            oldest,
            key=lambda req: (req[1] < first_sector, req[1])
        )

        oldest.remove(chosen)

        if not oldest:
            self.queue.popleft()

        return chosen
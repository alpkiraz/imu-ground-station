"""Link health: is the telemetry stream OK, weak, or lost?

Every time the ground station reads from the port, it tells the monitor how
many good frames arrived and how many errors (CRC errors, lost frames, bad
lengths) the parser saw. The monitor keeps the last second of these counts.
"""
from collections import deque
from enum import Enum

from gcs.protocol import ParserStats


class LinkState(Enum):
    OK = "OK"
    WEAK = "ZAYIF"
    LOST = "KOPUK"


def errors_between(before: ParserStats, after: ParserStats) -> int:
    """How many new errors the parser counted between two snapshots."""
    return ((after.crc_errors - before.crc_errors)
            + (after.lost_frames - before.lost_frames)
            + (after.bad_length - before.bad_length))


class LinkMonitor:
    def __init__(self, expected_hz: float = 100.0, window_s: float = 1.0,
                 lost_after_s: float = 1.0, min_rate_ratio: float = 0.9):
        self.expected_hz = expected_hz
        self.window_s = window_s
        self.lost_after_s = lost_after_s
        self.min_rate_ratio = min_rate_ratio
        self._events: deque[tuple[float, int, int]] = deque()   # (time, good, errors)
        self._start: float | None = None
        self._last_good: float | None = None

    def record(self, now: float, good: int, errors: int) -> None:
        if self._start is None:
            self._start = now
        if good > 0:
            self._last_good = now
        self._events.append((now, good, errors))
        while self._events and self._events[0][0] <= now - self.window_s:
            self._events.popleft()

    def rate_hz(self, now: float) -> float:
        """Good frames per second over the window (a shorter span right after start)."""
        if self._start is None:
            return 0.0
        span = min(self.window_s, now - self._start)
        if span <= 0:
            return 0.0
        good = sum(g for t, g, _ in self._events if t > now - self.window_s)
        return good / span                                 # BOŞLUK 6

    def errors(self, now: float) -> int:
        return sum(e for t, _, e in self._events if t > now - self.window_s)

    def state(self, now: float) -> LinkState:
        if self._last_good is None or now - self._last_good > self.lost_after_s:   # BOŞLUK 7
            return LinkState.LOST
        if self.errors(now) > 0 or self.rate_hz(now) < self.min_rate_ratio * self.expected_hz:  # BOŞLUK 8
            return LinkState.WEAK
        return LinkState.OK

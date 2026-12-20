"""Step 6: record a flight, play it back, export it to CSV.

A recording is a .bin file of frames in the same format the ESP32 sends,
written back-to-back after the parser has checked them. So a recording can be
read by the very same StreamParser, and played back through the very same
ReaderThread as the live board or the simulator.

    python -m gcs.recording export recordings/2026-12-21_101500.bin
"""
import csv
import sys
import time
from pathlib import Path

from gcs.attitude import ComplementaryFilter
from gcs.protocol import MSG_IMU, Frame, StreamParser, encode_frame, unpack_imu

MAX_STEP_US = 1_000_000        # a longer jump in t_us (e.g. a board reset) is played as one sample period
DEFAULT_STEP_US = 10_000


class Recorder:
    """Appends checked frames to a .bin file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.path, "w+b")                                  # BOŞLUK 1
        self.frames = 0

    def write(self, frames: list[Frame]) -> None:
        for f in frames:
            self._f.write(encode_frame(f.type, f.seq, f.payload))        # BOŞLUK 2
        self.frames += len(frames)

    def close(self) -> None:
        self._f.close()


def read_recording(path: str | Path) -> list[Frame]:
    parser = StreamParser()
    return parser.feed(Path(path).read_bytes())


class ReplayStream:
    """Plays a recording back in real time (or faster), like a live stream."""

    def __init__(self, path: str | Path, speed: float = 1.0):
        self.speed = speed
        frames = read_recording(path)
        # Give every frame a playback time in µs, from the gaps between IMU timestamps.
        self._items: list[tuple[int, bytes]] = []
        play_us, last_t = 0, None
        for f in frames:
            if f.type == MSG_IMU:
                t = unpack_imu(f.payload).t_us
                if last_t is not None:
                    step = (t - last_t) & 0xFFFFFFFF
                    play_us += step if 0 < step <= MAX_STEP_US else DEFAULT_STEP_US
                last_t = t
            self._items.append((play_us, encode_frame(f.type, f.seq, f.payload)))
        self._i = 0
        self._t0 = time.monotonic()

    @property
    def finished(self) -> bool:
        return self._i >= len(self._items)

    def read(self, n: int) -> bytes:
        now_us = (time.monotonic() - self._t0) * self.speed * 1e6
        out = bytearray()
        # Hand out every frame whose playback time has come.
        while self._i < len(self._items) and self._items[self._i][0] <= now_us:   # BOŞLUK 3
            out += self._items[self._i][1]
            self._i += 1
        if not out:
            if self.finished:
                raise EOFError("kayit bitti")   # the reader thread reports it and stops
            time.sleep(0.01)
        return bytes(out)

    def close(self) -> None:
        pass


CSV_HEADER = ["t_s", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps", "roll_deg", "pitch_deg"]


def export_csv(bin_path: str | Path, csv_path: str | Path | None = None,
               gyro_bias: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> Path:
    """One row per IMU sample, with the filtered roll and pitch. Returns the CSV path."""
    bin_path = Path(bin_path)
    csv_path = Path(csv_path) if csv_path else bin_path.with_suffix(".csv")
    filt = ComplementaryFilter()
    filt.gyro_bias = gyro_bias
    with open(csv_path, "w", newline="") as out:
        w = csv.writer(out)
        w.writerow(CSV_HEADER)
        for f in read_recording(bin_path):
            if f.type != MSG_IMU:
                continue
            s = unpack_imu(f.payload)
            roll, pitch = filt.update(s)                                  # BOŞLUK 4
            w.writerow([f"{s.t_us / 1e6:.6f}",                            # BOŞLUK 5
                        *(f"{a:.5f}" for a in s.accel_g),
                        *(f"{g:.4f}" for g in s.gyro_dps),
                        f"{roll:.3f}", f"{pitch:.3f}"])
    return csv_path


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "export":
        print("kullanim: python -m gcs.recording export <kayit.bin>")
        return 2
    print(f"yazildi: {export_csv(argv[1])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

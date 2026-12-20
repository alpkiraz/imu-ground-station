import csv
import time

import pytest

from gcs.protocol import MSG_IMU, StreamParser, unpack_imu
from gcs.recording import CSV_HEADER, Recorder, ReplayStream, export_csv, read_recording
from gcs.sim import SimulatedImu, true_attitude


def record_sim(path, n=500, **sim_kwargs):
    frames = StreamParser().feed(SimulatedImu(seed=1, **sim_kwargs).read(n))
    r = Recorder(path)
    for i in range(0, len(frames), 7):          # written in chunks, like the live signal
        r.write(frames[i:i + 7])
    r.close()
    return frames


def test_recording_round_trips_every_frame(tmp_path):
    original = record_sim(tmp_path / "a.bin")
    assert read_recording(tmp_path / "a.bin") == original


def test_recording_keeps_only_checked_frames(tmp_path):
    # Corrupted frames are dropped by the parser before they reach the file,
    # so the recording itself reads back with zero CRC errors.
    original = record_sim(tmp_path / "b.bin", n=2000, corrupt_prob=0.05)
    p = StreamParser()
    back = p.feed((tmp_path / "b.bin").read_bytes())
    assert back == original
    assert p.stats.crc_errors == 0 and p.stats.discarded_bytes == 0


def test_recorder_creates_its_folder(tmp_path):
    r = Recorder(tmp_path / "new" / "deeper" / "c.bin")
    r.close()
    assert (tmp_path / "new" / "deeper" / "c.bin").exists()


def drain(stream, seconds):
    data = bytearray()
    end = time.monotonic() + seconds
    while time.monotonic() < end and not stream.finished:
        data += stream.read(4096)
    return bytes(data)


def test_replay_runs_at_the_recorded_rate(tmp_path):
    record_sim(tmp_path / "d.bin", n=1000)          # 10 s of data
    s = ReplayStream(tmp_path / "d.bin", speed=1.0)
    frames = StreamParser().feed(drain(s, 0.5))
    imu = sum(f.type == MSG_IMU for f in frames)
    assert 35 <= imu <= 65                          # ~50 samples in 0.5 s, not all 1000


def test_replay_faster_and_to_the_end(tmp_path):
    original = record_sim(tmp_path / "e.bin", n=300)  # 3 s of data
    s = ReplayStream(tmp_path / "e.bin", speed=10.0)
    p = StreamParser()
    frames = p.feed(drain(s, 2.0))
    assert s.finished
    assert frames == original and p.stats.lost_frames == 0


def test_replay_survives_a_reset_inside_the_recording(tmp_path):
    a = StreamParser().feed(SimulatedImu(seed=1).read(100))
    b = StreamParser().feed(SimulatedImu(seed=2).read(100))    # t_us starts again at 0
    r = Recorder(tmp_path / "f.bin")
    r.write(a)
    r.write(b)
    r.close()
    s = ReplayStream(tmp_path / "f.bin", speed=20.0)
    drain(s, 3.0)
    assert s.finished                               # no endless wait after the jump back


def test_csv_has_one_row_per_sample_with_good_angles(tmp_path):
    record_sim(tmp_path / "g.bin", n=1500, gyro_bias_dps=(0, 0, 0))
    path = export_csv(tmp_path / "g.bin")
    assert path == tmp_path / "g.csv"
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == CSV_HEADER
    assert len(rows) == 1 + 1500
    t, roll = float(rows[-1][0]), float(rows[-1][7])
    assert t == pytest.approx(14.99, abs=1e-6)
    assert roll == pytest.approx(true_attitude(t)[0], abs=1.0)
    assert float(rows[1][3]) == pytest.approx(1.0, abs=0.05)    # az ≈ 1 g at t = 0

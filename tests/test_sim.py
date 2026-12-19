"""The simulated IMU speaks the same protocol as the ESP32."""
from gcs.protocol import MSG_IMU, StreamParser, unpack_imu
from gcs.sim import MSG_STATUS, SimulatedImu


def parse(data):
    p = StreamParser()
    return p.feed(data), p.stats


def test_clean_stream_parses_without_errors():
    frames, stats = parse(SimulatedImu(seed=1).read(500))
    imu = [f for f in frames if f.type == MSG_IMU]
    assert len(imu) == 500
    assert sum(f.type == MSG_STATUS for f in frames) == 5
    assert stats.crc_errors == stats.lost_frames == stats.discarded_bytes == 0


def test_timestamps_are_10_ms_apart():
    frames, _ = parse(SimulatedImu(seed=1).read(50))
    t = [unpack_imu(f.payload).t_us for f in frames if f.type == MSG_IMU]
    assert {b - a for a, b in zip(t, t[1:])} == {10_000}


def test_corrupted_bytes_are_caught_by_crc():
    frames, stats = parse(SimulatedImu(seed=2, corrupt_prob=0.05).read(2000))
    assert stats.crc_errors > 0
    assert len(frames) > 1800      # the parser keeps going after each bad frame


def test_dropped_frames_show_as_lost():
    _, stats = parse(SimulatedImu(seed=3, drop_prob=0.02).read(2000))
    assert 20 <= stats.lost_frames <= 60

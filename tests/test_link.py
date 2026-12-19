from gcs.link import LinkMonitor, LinkState, errors_between
from gcs.protocol import ParserStats


def feed(m, start, seconds, good_per_tick=3, errors_at=None, tick=0.03):
    """Simulate the ground station reading the port every 30 ms."""
    t = start
    while t < start + seconds - 1e-9:
        m.record(t, good_per_tick, 1 if errors_at is not None and abs(t - errors_at) < tick / 2 else 0)
        t += tick
    return t


def test_nothing_received_is_lost():
    assert LinkMonitor().state(0.0) is LinkState.LOST


def test_steady_100_hz_is_ok():
    m = LinkMonitor()
    t = feed(m, 0.0, 3.0)            # 3 frames / 30 ms = 100 Hz
    assert m.state(t) is LinkState.OK
    assert abs(m.rate_hz(t) - 100) < 5


def test_low_rate_is_weak():
    m = LinkMonitor()
    t = feed(m, 0.0, 3.0, good_per_tick=2)   # ~67 Hz
    assert m.state(t) is LinkState.WEAK


def test_an_error_makes_it_weak_for_one_window_only():
    m = LinkMonitor()
    t = feed(m, 0.0, 3.0, errors_at=2.4)
    assert m.state(t) is LinkState.WEAK
    t = feed(m, t, 1.5)
    assert m.state(t) is LinkState.OK


def test_silence_longer_than_a_second_is_lost_and_it_recovers():
    m = LinkMonitor()
    t = feed(m, 0.0, 2.0)
    assert m.state(t + 0.5) is not LinkState.LOST
    assert m.state(t + 1.5) is LinkState.LOST
    t = feed(m, t + 1.5, 2.0)
    assert m.state(t) is LinkState.OK


def test_errors_between_counts_all_error_kinds():
    a = ParserStats(frames=10, crc_errors=1, lost_frames=2, bad_length=0)
    b = ParserStats(frames=50, crc_errors=3, lost_frames=5, bad_length=1)
    assert errors_between(a, b) == 6

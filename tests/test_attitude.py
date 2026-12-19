import math

import pytest

from gcs.attitude import ComplementaryFilter, accel_angles
from gcs.protocol import MSG_IMU, ImuSample, StreamParser, unpack_imu
from gcs.sim import MEASURED_GYRO_BIAS_DPS, SimulatedImu, true_attitude


@pytest.mark.parametrize("acc, roll, pitch", [
    ((0.0, 0.0, 1.0), 0.0, 0.0),        # flat
    ((0.0, 1.0, 0.0), 90.0, 0.0),       # rolled 90° to the right
    ((-1.0, 0.0, 0.0), 0.0, 90.0),      # nose up 90°
    ((0.0, 0.5, math.sqrt(3) / 2), 30.0, 0.0),
])
def test_accel_angles(acc, roll, pitch):
    r, p = accel_angles(*acc)
    assert r == pytest.approx(roll, abs=1e-9)
    assert p == pytest.approx(pitch, abs=1e-9)


def rmse_against_truth(f: ComplementaryFilter, seconds: int = 60):
    parser = StreamParser()
    err_r, err_p = [], []
    for fr in parser.feed(SimulatedImu(seed=1).read(seconds * 100)):
        if fr.type != MSG_IMU:
            continue
        s = unpack_imu(fr.payload)
        r, p = f.update(s)
        tr, tp = true_attitude(s.t_us / 1e6)
        if s.t_us > 5_000_000:          # skip the first 5 s while the filter settles
            err_r.append((r - tr) ** 2)
            err_p.append((p - tp) ** 2)
    return math.sqrt(sum(err_r) / len(err_r)), math.sqrt(sum(err_p) / len(err_p))


def test_filter_tracks_the_true_attitude():
    roll, pitch = rmse_against_truth(ComplementaryFilter(alpha=0.98))
    assert roll < 1.0 and pitch < 1.0


def test_removing_the_measured_gyro_bias_makes_it_much_better():
    raw = rmse_against_truth(ComplementaryFilter(alpha=0.98))
    f = ComplementaryFilter(alpha=0.98)
    f.gyro_bias = MEASURED_GYRO_BIAS_DPS
    fixed = rmse_against_truth(f)
    assert fixed[0] < raw[0] / 3
    assert fixed[0] < 0.3 and fixed[1] < 0.5


def flat(t_us, gyro_x_counts=0):
    return ImuSample(t_us, (0, 0, 16384), (gyro_x_counts, 0, 0))


def test_first_sample_comes_from_the_accelerometer():
    f = ComplementaryFilter()
    assert f.update(ImuSample(0, (0, 8192, 14189), (0, 0, 0)))[0] == pytest.approx(30.0, abs=0.01)


def test_dt_comes_from_the_timestamps_and_survives_the_32_bit_wrap():
    f = ComplementaryFilter(alpha=1.0)        # gyro only, so the result is pure integration
    f.update(flat(0xFFFFFFFF - 4_999))        # 5 ms before the counter wraps
    roll, _ = f.update(flat(5_000, gyro_x_counts=131 * 100))   # 100 °/s for 10 ms
    assert roll == pytest.approx(1.0, abs=1e-6)


def test_a_long_gap_restarts_from_the_accelerometer():
    f = ComplementaryFilter(alpha=1.0)
    f.update(flat(0))
    f.update(flat(10_000, gyro_x_counts=131 * 100))     # drifts to 1°
    roll, _ = f.update(flat(2_000_000, gyro_x_counts=131 * 100))   # 2 s later (a reset)
    assert roll == pytest.approx(0.0, abs=1e-9)

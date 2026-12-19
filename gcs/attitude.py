"""Roll and pitch from the IMU samples, with the complementary filter from Project 1.

Angles are in degrees here (the screen shows degrees), and the time step comes
from the ESP32's own timestamps, not from the PC clock.
"""
import math

from gcs.protocol import ImuSample

MAX_DT_S = 0.5   # a longer gap (e.g. a board reset) restarts the filter


def accel_angles(ax: float, ay: float, az: float) -> tuple[float, float]:
    """Roll and pitch in degrees from the accelerometer alone (in g)."""
    roll = math.degrees(math.atan2(ay, az ))                                # BOŞLUK 1
    pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))    # BOŞLUK 2
    return roll, pitch


class ComplementaryFilter:
    def __init__(self, alpha: float = 0.98):
        self.alpha = alpha
        self.gyro_bias = (0.0, 0.0, 0.0)   # deg/s, subtracted from every reading
        self.roll: float | None = None
        self.pitch: float | None = None
        self._last_t_us: int | None = None

    def reset(self) -> None:
        self.roll = self.pitch = None
        self._last_t_us = None

    def update(self, s: ImuSample) -> tuple[float, float]:
        ax, ay, az = s.accel_g
        gx, gy, _ = (g - b for g, b in zip(s.gyro_dps, self.gyro_bias))
        roll_acc, pitch_acc = accel_angles(ax, ay, az)

        if self._last_t_us is not None:
            # t_us is a 32-bit counter that wraps every ~71 minutes.
            dt = ((s.t_us - self._last_t_us) & 0xFFFFFFFF) / 1e6           # BOŞLUK 3
        else:
            dt = None
        self._last_t_us = s.t_us

        if self.roll is None or dt is None or dt > MAX_DT_S:
            # First sample, or a long gap: start again from the accelerometer.
            self.roll, self.pitch = roll_acc, pitch_acc
            return self.roll, self.pitch

        a = self.alpha
        self.roll = a * (self.roll + gx * dt) + (1 - a) * roll_acc         # BOŞLUK 4
        self.pitch = a * (self.pitch + gy * dt) + (1 - a) * pitch_acc      # BOŞLUK 5
        return self.roll, self.pitch

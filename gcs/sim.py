"""A simulated IMU that sends exactly the bytes the ESP32 sends.

The motion is known (roll and pitch are sine waves), so anything that reads
this stream can be checked against the true angles. Noise and gyro bias match
what we measured on the real GY-521 in Project 3. Optional faults (corrupted
bytes, dropped frames) exercise the parser and the link monitor.
"""
import math
import random
import struct

from gcs.protocol import (ACCEL_LSB_PER_G, GYRO_LSB_PER_DPS, MSG_IMU, ImuSample,
                          encode_frame, pack_imu)

MSG_STATUS = 0x02

ROLL_AMP_DEG, ROLL_HZ = 30.0, 0.2
PITCH_AMP_DEG, PITCH_HZ, PITCH_PHASE = 15.0, 0.1, 0.5

# Measured on the real sensor at rest (Project 3).
MEASURED_GYRO_BIAS_DPS = (-1.65, 1.09, 0.09)
GYRO_NOISE_DPS = 0.07
ACCEL_NOISE_G = 0.005


def true_attitude(t: float) -> tuple[float, float]:
    """True roll and pitch in degrees at time t (s)."""
    roll = ROLL_AMP_DEG * math.sin(2 * math.pi * ROLL_HZ * t)
    pitch = PITCH_AMP_DEG * math.sin(2 * math.pi * PITCH_HZ * t + PITCH_PHASE)
    return roll, pitch


class SimulatedImu:
    def __init__(self, rate_hz: float = 100.0, seed: int = 0, noise: bool = True,
                 gyro_bias_dps: tuple[float, float, float] = MEASURED_GYRO_BIAS_DPS,
                 corrupt_prob: float = 0.0, drop_prob: float = 0.0, moving: bool = True):
        self.moving = moving   # False: the sensor lies flat and still (for calibration)
        self.dt = 1.0 / rate_hz
        self.noise = noise
        self.gyro_bias = gyro_bias_dps
        self.corrupt_prob = corrupt_prob
        self.drop_prob = drop_prob
        self.rng = random.Random(seed)
        self.k = 0          # index of the next sample
        self.seq = 0

    def time_of(self, k: int) -> float:
        return k * self.dt

    def sample(self, k: int) -> ImuSample:
        t = self.time_of(k)
        roll_d, pitch_d = true_attitude(t) if self.moving else (0.0, 0.0)
        roll, pitch = math.radians(roll_d), math.radians(pitch_d)
        roll_rate = ROLL_AMP_DEG * 2 * math.pi * ROLL_HZ * math.cos(2 * math.pi * ROLL_HZ * t)
        pitch_rate = PITCH_AMP_DEG * 2 * math.pi * PITCH_HZ * math.cos(
            2 * math.pi * PITCH_HZ * t + PITCH_PHASE)

        # Body rates (deg/s) and specific force (g), same model as Project 1.
        if not self.moving:
            roll_rate = pitch_rate = 0.0
        gyro = [roll_rate, pitch_rate * math.cos(roll), -pitch_rate * math.sin(roll)]
        accel = [-math.sin(pitch), math.sin(roll) * math.cos(pitch),
                 math.cos(roll) * math.cos(pitch)]
        for i in range(3):
            gyro[i] += self.gyro_bias[i]
            if self.noise:
                gyro[i] += self.rng.gauss(0, GYRO_NOISE_DPS)
                accel[i] += self.rng.gauss(0, ACCEL_NOISE_G)

        def to_i16(x: float) -> int:
            return max(-32768, min(32767, round(x)))

        return ImuSample(
            t_us=round(t * 1e6) & 0xFFFFFFFF,
            accel=tuple(to_i16(a * ACCEL_LSB_PER_G) for a in accel),
            gyro=tuple(to_i16(g * GYRO_LSB_PER_DPS) for g in gyro),
        )

    def read(self, n_samples: int) -> bytes:
        """Bytes for the next n_samples IMU frames (plus a status frame each second)."""
        out = bytearray()
        for _ in range(n_samples):
            frame = encode_frame(MSG_IMU, self.seq, pack_imu(self.sample(self.k)))
            self.seq = (self.seq + 1) & 0xFF
            self.k += 1
            if self.rng.random() < self.drop_prob:
                continue
            if self.rng.random() < self.corrupt_prob:
                b = bytearray(frame)
                i = self.rng.randrange(2, len(b))
                b[i] ^= 1 << self.rng.randrange(8)
                frame = bytes(b)
            out += frame
            if self.k % 100 == 0:
                out += encode_frame(MSG_STATUS, self.seq, struct.pack("<II", 0, 0))
                self.seq = (self.seq + 1) & 0xFF
        return bytes(out)

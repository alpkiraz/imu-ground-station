# Copied from github.com/alpkiraz/esp32-imu-telemetry (pc/protocol.py), the same frame format the ESP32 sends.
"""PC side of the telemetry protocol: the same frame format as protocol/ (C++).

Frame layout (multi-byte fields little-endian):

    AA 55 | type | seq | len | payload (len bytes) | crc lo | crc hi

The CRC is CRC-16/CCITT-FALSE over type, seq, len and payload.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

SYNC = b"\xAA\x55"
HEADER_SIZE = 5
CRC_SIZE = 2
OVERHEAD = HEADER_SIZE + CRC_SIZE
MAX_PAYLOAD = 64

MSG_IMU = 0x01
IMU_FORMAT = "<I6h"            # uint32 t_us, int16 accel[3], int16 gyro[3]
IMU_PAYLOAD_SIZE = struct.calcsize(IMU_FORMAT)   # 16

# MPU6050 default ranges: +-2 g and +-250 deg/s.
ACCEL_LSB_PER_G = 16384.0
GYRO_LSB_PER_DPS = 131.0


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE, bit by bit, exactly like the C++ version."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8                                     # BOŞLUK 1
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF      # BOŞLUK 2
            else:
                crc = (crc << 1) & 0XFFFF                 # BOŞLUK 2 (aynısı)
    return crc


def encode_frame(msg_type: int, seq: int, payload: bytes) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload is {len(payload)} bytes, max is {MAX_PAYLOAD}")
    body = bytes([msg_type, seq & 0xFF, len(payload)]) + payload
    return SYNC + body + struct.pack("<H", crc16(body))


@dataclass(frozen=True)
class Frame:
    type: int
    seq: int
    payload: bytes


@dataclass(frozen=True)
class ImuSample:
    t_us: int
    accel: tuple[int, int, int]   # raw counts
    gyro: tuple[int, int, int]    # raw counts

    @property
    def accel_g(self) -> tuple[float, ...]:
        return tuple(a / ACCEL_LSB_PER_G for a in self.accel)

    @property
    def gyro_dps(self) -> tuple[float, ...]:
        return tuple(g / GYRO_LSB_PER_DPS for g in self.gyro)


def pack_imu(s: ImuSample) -> bytes:
    return struct.pack(IMU_FORMAT, s.t_us, *s.accel, *s.gyro)


def unpack_imu(payload: bytes) -> ImuSample:
    if len(payload) != IMU_PAYLOAD_SIZE:
        raise ValueError(f"IMU payload must be {IMU_PAYLOAD_SIZE} bytes, got {len(payload)}")
    t_us, ax, ay, az, gx, gy, gz = struct.unpack(IMU_FORMAT, payload)
    return ImuSample(t_us, (ax, ay, az), (gx, gy, gz))


@dataclass
class ParserStats:
    frames: int = 0            # good frames returned
    crc_errors: int = 0        # header looked right, checksum did not match
    bad_length: int = 0        # len field above MAX_PAYLOAD
    discarded_bytes: int = 0   # bytes thrown away while searching for a frame
    lost_frames: int = 0       # gaps in the sequence counter


@dataclass
class StreamParser:
    """Pulls frames out of a byte stream that arrives in arbitrary chunks.

    The serial port gives bytes, not frames: a chunk can hold half a frame,
    three frames, or line noise. feed() keeps the leftovers between calls.
    """

    stats: ParserStats = field(default_factory=ParserStats)
    _buf: bytearray = field(default_factory=bytearray)
    _last_seq: int | None = None

    def feed(self, data: bytes) -> list[Frame]:
        self._buf.extend(data)
        frames: list[Frame] = []

        while True:
            start = self._buf.find(SYNC)                # BOŞLUK 3
            if start < 0:
                # No sync anywhere. Keep a trailing 0xAA: it may be the first
                # half of a sync whose 0x55 arrives in the next chunk.
                keep = 1 if self._buf.endswith(SYNC[:1]) else 0
                self._drop(len(self._buf) - keep)                        # BOŞLUK 4
                break
            self._drop(start)                            # BOŞLUK 5: sync'ten önceki çöp

            if len(self._buf) < HEADER_SIZE:                   # BOŞLUK 6
                break                            # wait for the rest of the header
            length = self._buf[4]                    # BOŞLUK 7
            if length > MAX_PAYLOAD:
                self.stats.bad_length += 1
                self._drop(1)                    # not a real header; search again
                continue

            total = OVERHEAD + length                                # BOŞLUK 8
            if len(self._buf) < total:
                break                            # wait for the rest of the frame

            body = bytes(self._buf[2:HEADER_SIZE + length])           # BOŞLUK 9: type'tan payload sonuna
            received = self._buf[HEADER_SIZE + length] | (self._buf[HEADER_SIZE + length + 1] << 8)                             # BOŞLUK 10
            if crc16(body) != received:
                # Drop one byte only: this "sync" may have been inside another
                # frame's data, and a real frame may start a few bytes later.
                self.stats.crc_errors += 1
                self._drop(1)                        # BOŞLUK 11
                continue

            frames.append(Frame(type= body[0], seq= body[1], payload= body[3:]))   # BOŞLUK 12
            self._count_seq(body[1])
            self.stats.frames += 1
            del self._buf[:total]                        # BOŞLUK 13

        return frames

    def _drop(self, n: int) -> None:
        if n > 0:
            self.stats.discarded_bytes += n
            del self._buf[:n]

    def _count_seq(self, seq: int) -> None:
        if self._last_seq is not None:
            self.stats.lost_frames += (seq - self._last_seq - 1) % 256   # BOŞLUK 14
        self._last_seq = seq

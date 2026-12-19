"""The Python encoder must produce the same bytes as the C++ one.

Expected values are the same vectors as protocol/tests/test_protocol.cpp.
"""

import pytest

from gcs.protocol import (
    MAX_PAYLOAD,
    MSG_IMU,
    ImuSample,
    crc16,
    encode_frame,
    pack_imu,
    unpack_imu,
)


def test_crc_check_value():
    assert crc16(b"123456789") == 0x29B1


def test_crc_of_nothing_is_initial_value():
    assert crc16(b"") == 0xFFFF


def test_crc_stays_16_bit():
    assert 0 <= crc16(bytes(range(256)) * 4) <= 0xFFFF


def test_encode_known_frame():
    frame = encode_frame(MSG_IMU, 7, b"\x01\x02\x03")
    assert frame == bytes.fromhex("aa55 0107 03 010203 89d6")


def test_encode_empty_payload():
    assert encode_frame(MSG_IMU, 0, b"") == bytes.fromhex("aa55 0100 00 acfb")


def test_encode_rejects_long_payload():
    with pytest.raises(ValueError):
        encode_frame(MSG_IMU, 0, bytes(MAX_PAYLOAD + 1))


def test_pack_imu_known_bytes():
    s = ImuSample(123456, (-1, 2, 16384), (-32768, 32767, 0))
    assert pack_imu(s) == bytes.fromhex("40e20100 ffff 0200 0040 0080 ff7f 0000")


def test_unpack_imu_round_trip_and_units():
    s = ImuSample(42, (0, 0, 16384), (131, -262, 0))
    back = unpack_imu(pack_imu(s))
    assert back == s
    assert back.accel_g == (0.0, 0.0, 1.0)
    assert back.gyro_dps == (1.0, -2.0, 0.0)


def test_unpack_rejects_wrong_length():
    with pytest.raises(ValueError):
        unpack_imu(bytes(15))

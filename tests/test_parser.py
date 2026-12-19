"""StreamParser: frames out of a messy byte stream.

A serial port delivers bytes in arbitrary chunks, with noise. These tests
feed the parser the situations a real link produces.
"""

import random

from gcs.protocol import MSG_IMU, StreamParser, encode_frame


def frame(seq, payload=b"\x01\x02\x03"):
    return encode_frame(MSG_IMU, seq, payload)


def test_one_frame_in_one_chunk():
    p = StreamParser()
    out = p.feed(frame(7))
    assert len(out) == 1
    assert (out[0].type, out[0].seq, out[0].payload) == (MSG_IMU, 7, b"\x01\x02\x03")
    assert p.stats.frames == 1
    assert p.stats.discarded_bytes == 0


def test_frame_arriving_one_byte_at_a_time():
    p = StreamParser()
    data = frame(3)
    got = []
    for i, b in enumerate(data):
        out = p.feed(bytes([b]))
        if i < len(data) - 1:
            assert out == [], f"frame returned early, after byte {i}"
        got += out
    assert len(got) == 1 and got[0].seq == 3


def test_several_frames_in_one_chunk():
    p = StreamParser()
    out = p.feed(frame(0) + frame(1) + frame(2))
    assert [f.seq for f in out] == [0, 1, 2]


def test_garbage_before_a_frame_is_skipped_and_counted():
    p = StreamParser()
    garbage = b"\x00\x13\x37\xAA\x00\xFF"
    out = p.feed(garbage + frame(5))
    assert [f.seq for f in out] == [5]
    assert p.stats.discarded_bytes == len(garbage)


def test_corrupted_frame_is_dropped_neighbours_survive():
    p = StreamParser()
    bad = bytearray(frame(1))
    bad[6] ^= 0x10
    out = p.feed(frame(0) + bytes(bad) + frame(2))
    assert [f.seq for f in out] == [0, 2]
    assert p.stats.crc_errors >= 1


def test_sync_bytes_inside_payload_are_fine():
    p = StreamParser()
    out = p.feed(frame(1, payload=b"\xAA\x55\xAA\x55"))
    assert len(out) == 1 and out[0].payload == b"\xAA\x55\xAA\x55"


def test_fake_header_does_not_swallow_the_real_frame():
    # A stray "AA 55" whose len field claims 5 bytes. The parser must not
    # skip the whole claimed frame: the real frame starts inside it.
    p = StreamParser()
    fake = b"\xAA\x55\x01\x00\x05"
    out = p.feed(fake + frame(9))
    assert [f.seq for f in out] == [9]
    assert p.stats.crc_errors >= 1


def test_impossible_length_is_rejected():
    p = StreamParser()
    out = p.feed(b"\xAA\x55\x01\x00\xFF" + frame(4))
    assert [f.seq for f in out] == [4]
    assert p.stats.bad_length == 1


def test_sync_split_across_chunks():
    p = StreamParser()
    data = frame(6)
    assert p.feed(b"\x00\x00" + data[:1]) == []   # chunk ends with 0xAA
    out = p.feed(data[1:])
    assert [f.seq for f in out] == [6]
    assert p.stats.discarded_bytes == 2


def test_lost_frames_from_sequence_gaps():
    p = StreamParser()
    p.feed(b"".join(frame(s) for s in [0, 1, 2, 5, 6]))
    assert p.stats.lost_frames == 2


def test_sequence_wraps_without_counting_a_loss():
    p = StreamParser()
    p.feed(b"".join(frame(s) for s in [254, 255, 0, 1]))
    assert p.stats.lost_frames == 0


def test_noisy_link_returns_only_intact_frames():
    """500 frames, a quarter corrupted, random garbage, random chunk sizes.

    Every frame that was sent intact must come out, in order, and nothing else.
    """
    rng = random.Random(1234)
    stream = bytearray()
    intact = []
    for seq in range(500):
        payload = bytes(rng.randrange(256) for _ in range(16))
        data = bytearray(encode_frame(MSG_IMU, seq % 256, payload))
        if rng.random() < 0.25:
            data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
        else:
            intact.append((seq % 256, payload))
        stream += data
        if rng.random() < 0.1:
            stream += bytes(rng.randrange(256) for _ in range(rng.randrange(1, 12)))

    p = StreamParser()
    got = []
    i = 0
    while i < len(stream):
        n = rng.randrange(1, 40)
        got += p.feed(bytes(stream[i:i + n]))
        i += n

    assert [(f.seq, f.payload) for f in got] == intact
    assert p.stats.frames == len(intact)

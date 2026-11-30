from bench.protocol import Packet, encode, decode, FRAME_MS, MAX_INPUTS


def test_packet_roundtrip():
    p = Packet(10, 7, [(8, 3), (9, 16), (10, 0)], 6, 0xDEADBEEF)
    assert decode(encode(p)) == p


def test_packet_roundtrip_empty_and_negative():
    p = Packet(0, -1, [], -1, 0)
    assert decode(encode(p)) == p


def test_constants():
    assert abs(FRAME_MS - 16.6667) < 1e-3
    assert MAX_INPUTS == 32

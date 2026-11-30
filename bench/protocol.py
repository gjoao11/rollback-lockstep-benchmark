"""Wire format shared by both sync modes."""
import struct
from typing import NamedTuple

FRAME_MS = 1000.0 / 60.0
MAX_INPUTS = 32

_HDR = struct.Struct("<iiiIB")   # frame, ack, chk_frame, chk, n_inputs
_INP = struct.Struct("<iB")      # frame, input bits


class Packet(NamedTuple):
    frame: int                       # sender's current frame
    ack: int                         # last remote frame received contiguously
    inputs: list                     # [(frame, bits)] unacked local inputs
    chk_frame: int                   # last confirmed frame
    chk: int                         # checksum of chk_frame


def encode(p: Packet) -> bytes:
    inputs = p.inputs[-MAX_INPUTS:]
    out = [_HDR.pack(p.frame, p.ack, p.chk_frame, p.chk, len(inputs))]
    out.extend(_INP.pack(f, b) for f, b in inputs)
    return b"".join(out)


def decode(b: bytes) -> Packet:
    frame, ack, chk_frame, chk, n = _HDR.unpack_from(b, 0)
    off = _HDR.size
    inputs = []
    for _ in range(n):
        inputs.append(_INP.unpack_from(b, off))
        off += _INP.size
    return Packet(frame, ack, inputs, chk_frame, chk)


def udp_socket(port: int):
    """Loopback UDP socket, non-blocking. Read it with recv_nowait()."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    s.bind(("127.0.0.1", port))
    s.setblocking(False)
    return s


def recv_nowait(sock):
    """Returns (data, src_port) or None if nothing is pending.

    On Windows a UDP socket raises ConnectionResetError when an earlier send hit a closed
    port (ICMP unreachable); that is not a packet, so it is skipped."""
    while True:
        try:
            data, (_, port) = sock.recvfrom(4096)
            return data, port
        except BlockingIOError:
            return None
        except ConnectionResetError:
            continue

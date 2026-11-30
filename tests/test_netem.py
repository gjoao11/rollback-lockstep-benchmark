import socket
import statistics
import threading
import time

from bench.netem import LinkModel, run_proxy, STOP
from bench.protocol import udp_socket, recv_nowait


def test_link_reproducible():
    a, b = LinkModel(50, 10, 0.05, 1), LinkModel(50, 10, 0.05, 1)
    assert [a.deliver_at(0) for _ in range(500)] == [b.deliver_at(0) for _ in range(500)]


def test_link_stats():
    m = LinkModel(50, 10, 0.05, 3)
    r = [m.deliver_at(0) for _ in range(20000)]
    kept = [x for x in r if x is not None]
    assert 0.04 <= 1 - len(kept) / len(r) <= 0.06
    assert all(0.040 - 1e-9 <= x <= 0.060 + 1e-9 for x in kept)
    assert abs(statistics.mean(kept) - 0.050) < 0.001


def test_link_jitter_truncated_at_zero():
    m = LinkModel(0, 25, 0.0, 1)
    assert all(m.deliver_at(0) >= 0 for _ in range(1000))


def test_link_no_loss_no_jitter_is_exact():
    m = LinkModel(25, 0, 0.0, 1)
    assert all(abs(m.deliver_at(1.0) - 1.025) < 1e-12 for _ in range(100))


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_proxy_forwards_with_delay_both_ways():
    p1, p2 = udp_socket(0), udp_socket(0)
    p1.setblocking(True); p2.setblocking(True)
    p1.settimeout(2); p2.settimeout(2)
    proxy_port = _free_port()
    result = {}
    th = threading.Thread(target=lambda: result.update(run_proxy(
        proxy_port, p1.getsockname()[1], p2.getsockname()[1], 50, 0, 0.0, 1, time.time() + 1.5)))
    th.start()
    time.sleep(0.2)
    t = time.perf_counter()
    p1.sendto(b"hello", ("127.0.0.1", proxy_port))
    data, _ = p2.recvfrom(2048)
    dt = (time.perf_counter() - t) * 1000
    assert data == b"hello" and 45 <= dt <= 70
    p2.sendto(b"back", ("127.0.0.1", proxy_port))
    data, _ = p1.recvfrom(2048)
    assert data == b"back"
    th.join()
    assert result["p1_to_p2"]["sent"] == 1 and result["p2_to_p1"]["sent"] == 1


def test_udp_socket_survives_unreachable_peer():
    s = udp_socket(0)
    s.sendto(b"x", ("127.0.0.1", _free_port()))   # nobody listening -> ICMP unreachable
    time.sleep(0.05)
    assert recv_nowait(s) is None                  # no ConnectionResetError leaks out


def test_proxy_stops_on_stop_packet():
    p1, p2 = udp_socket(0), udp_socket(0)
    proxy_port = _free_port()
    result = {}
    th = threading.Thread(target=lambda: result.update(run_proxy(
        proxy_port, p1.getsockname()[1], p2.getsockname()[1], 10, 0, 0.0, 1, time.time() + 30)))
    th.start()
    time.sleep(0.2)
    t = time.time()
    ctl = udp_socket(0)
    ctl.sendto(STOP, ("127.0.0.1", proxy_port))
    th.join(timeout=5)
    assert not th.is_alive() and time.time() - t < 2 and "p1_to_p2" in result

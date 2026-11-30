"""UDP proxy emulating one-way delay, jitter and loss with a fixed seed."""
import argparse
import heapq
import json
import random
import select
import time
from pathlib import Path

from bench.protocol import udp_socket, recv_nowait

STOP = b"__STOP__"   # control packet: any sender may end the proxy early


class LinkModel:
    """One direction of the link. delay U(-jitter,+jitter) truncated at 0; Bernoulli loss."""

    def __init__(self, delay_ms: float, jitter_ms: float, loss: float, seed: int):
        self.delay = delay_ms / 1000.0
        self.jitter = jitter_ms / 1000.0
        self.loss = loss
        self.rng = random.Random(seed)

    def deliver_at(self, now: float) -> float | None:
        # always draw both numbers so the random stream does not depend on outcomes
        drop = self.rng.random() < self.loss
        d = self.delay + self.rng.uniform(-self.jitter, self.jitter) if self.jitter else self.delay
        if drop:
            return None
        return now + max(0.0, d)


def run_proxy(proxy_port: int, p1_port: int, p2_port: int, delay_ms: float, jitter_ms: float,
              loss: float, seed: int, deadline: float) -> dict:
    sock = udp_socket(proxy_port)
    links = {p1_port: (LinkModel(delay_ms, jitter_ms, loss, seed * 2), p2_port, "p1_to_p2"),
             p2_port: (LinkModel(delay_ms, jitter_ms, loss, seed * 2 + 1), p1_port, "p2_to_p1")}
    stats = {"p1_to_p2": {"sent": 0, "dropped": 0}, "p2_to_p1": {"sent": 0, "dropped": 0}}
    queue: list = []   # (deliver_time, seq, dst_port, data)
    seq = 0
    end = time.perf_counter() + (deadline - time.time())
    try:
        while True:
            now = time.perf_counter()
            while queue and queue[0][0] <= now:
                _, _, dst, data = heapq.heappop(queue)
                sock.sendto(data, ("127.0.0.1", dst))
            if now >= end:
                break
            timeout = min(end - now, (queue[0][0] - now) if queue else 0.05, 0.05)
            r, _, _ = select.select([sock], [], [], max(0.0, timeout))
            if not r:
                continue
            while (pkt := recv_nowait(sock)) is not None:
                data, src = pkt
                if data == STOP:
                    return stats
                if src not in links:
                    continue
                link, dst, name = links[src]
                t = link.deliver_at(time.perf_counter())
                if t is None:
                    stats[name]["dropped"] += 1
                    continue
                stats[name]["sent"] += 1
                seq += 1
                heapq.heappush(queue, (t, seq, dst, data))
    finally:
        sock.close()
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    for a in ("--proxy-port", "--p1-port", "--p2-port", "--seed"):
        ap.add_argument(a, type=int, required=True)
    for a in ("--delay", "--jitter", "--loss", "--deadline"):
        ap.add_argument(a, type=float, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    stats = run_proxy(a.proxy_port, a.p1_port, a.p2_port, a.delay, a.jitter, a.loss, a.seed, a.deadline)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(stats))


if __name__ == "__main__":
    main()

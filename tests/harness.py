"""In-process two-session driver with a fake, tick-based network."""
import random

from bench.protocol import decode, encode


def run_pair(a, b, delay_ticks: int, n_frames: int, drop_every: int = 0, reorder: bool = False,
             max_ticks_factor: int = 5):
    rng = random.Random(0)
    in_flight = []          # (deliver_tick, dst_index, bytes)
    sessions = [a, b]
    sent = 0
    for t in range(n_frames * max_ticks_factor):
        # order mirrors the real peer: receive, tick (samples + simulates), then send
        due = [p for p in in_flight if p[0] <= t]
        in_flight = [p for p in in_flight if p[0] > t]
        if reorder:
            rng.shuffle(due)
        for _, dst, data in due:
            sessions[dst].on_packet(decode(data))
        for s in sessions:
            if s.frame < n_frames:
                s.try_tick()
        for i, s in enumerate(sessions):
            sent += 1
            if drop_every and sent % drop_every == 0:
                continue
            extra = rng.randint(0, 2) if reorder else 0
            in_flight.append((t + 1 + delay_ticks + extra, 1 - i, encode(s.make_packet())))
        if all(s.frame >= n_frames for s in sessions):
            break
    return a, b

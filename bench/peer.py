"""One player process: real UDP, 60 Hz clock, measurement, logs written at the end."""
import argparse
import csv
import gc
import json
import time
from pathlib import Path

from bench.bot import input_sequence
from bench.protocol import FRAME_MS, decode, encode, recv_nowait, udp_socket
from bench.session import LockstepSession, RollbackSession, lockstep_delay_frames

FRAME_S = FRAME_MS / 1000.0
LINGER_S = 0.5           # keep answering after the last frame so the other peer can finish
STALL_POLL_S = 0.0005


def _sleep_until(target: float) -> None:
    rem = target - time.perf_counter()
    if rem > 0:
        time.sleep(rem)


def make_session(mode: str, player: int, seed: int, frames: int, load_us: int, delay_ms: float):
    inputs = input_sequence(seed * 10 + player, frames)
    if mode == "lockstep":
        return LockstepSession(player, inputs, load_us, time.perf_counter,
                               delay_frames=lockstep_delay_frames(delay_ms))
    if mode == "rollback":
        return RollbackSession(player, inputs, load_us, time.perf_counter, window=8)
    raise ValueError(mode)


def run(a) -> dict:
    sock = udp_socket(a.port)
    dst = ("127.0.0.1", a.proxy_port)
    sess = make_session(a.mode, a.player, a.seed, a.frames, a.load_us, a.delay_ms)

    def drain():
        while (pkt := recv_nowait(sock)) is not None:
            sess.on_packet(decode(pkt[0]))

    def send():
        sock.sendto(encode(sess.make_packet()), dst)

    gc.collect()
    gc.disable()
    _sleep_until(time.perf_counter() + (a.start_at - time.time()))
    t0 = time.perf_counter()
    end = t0 + (a.deadline - a.start_at)
    cpu0 = time.process_time()
    rows = []
    next_tick = t0
    timed_out = False

    while sess.frame < a.frames:
        _sleep_until(next_tick)
        t_tick = time.perf_counter()
        drain()
        res = sess.try_tick()
        stall_ms = 0.0
        if res is None:
            ts = last_send = time.perf_counter()
            send()                                   # our freshly sampled input
            while res is None:
                now = time.perf_counter()
                if now >= end:
                    timed_out = True
                    break
                if now - last_send >= FRAME_S:       # keep the link alive under loss
                    send()
                    last_send = now
                time.sleep(STALL_POLL_S)
                drain()
                res = sess.try_tick()
            stall_ms = (time.perf_counter() - ts) * 1000
            if timed_out:
                break
        send()
        rows.append((res.frame, (t_tick - t0) * 1000, res.work_ms, stall_ms,
                     res.rollback_depth, res.resim_frames, int(res.correction)))
        now = time.perf_counter()
        # stalls and overruns re-anchor the clock: no catch-up bursts
        next_tick = max(next_tick + FRAME_S, now) if stall_ms == 0 else now + FRAME_S
        if now >= end:
            timed_out = True
            break

    wall = time.perf_counter() - t0
    cpu = time.process_time() - cpu0
    gc.enable()

    linger_end = min(time.perf_counter() + LINGER_S, end + LINGER_S)
    while time.perf_counter() < linger_end:
        drain()
        send()
        time.sleep(FRAME_S)
    sock.close()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    p = f"p{a.player}"
    with open(out / f"{p}_frames.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "t_tick", "work_ms", "stall_ms", "rollback_depth", "resim_frames",
                    "correction"])
        w.writerows(rows)
    with open(out / f"{p}_cmds.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "effect_frame", "t_sample", "t_effect"])
        for (f, ts, te), (_, eff) in zip(sess.commands, sess.command_frames):
            w.writerow([f, eff, (ts - t0) * 1000, (te - t0) * 1000])
    with open(out / f"{p}_checksums.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "checksum"])
        w.writerows(sorted(sess.checksums.items()))
    summary = {
        "player": a.player, "mode": a.mode, "seed": a.seed, "load_us": a.load_us,
        "delay_ms": a.delay_ms,
        "delay_frames": getattr(sess, "delay_frames", 0),
        "cpu_s": cpu, "wall_s": wall, "cpu_pct": 100.0 * cpu / wall if wall > 0 else 0.0,
        "frames_done": sess.frame,
        "rollbacks": getattr(sess, "rollbacks", 0),
        "resim_total": getattr(sess, "resim_total", 0),
        "stall_total_ms": sum(r[3] for r in rows),
        "completed": sess.frame >= a.frames and not timed_out,
    }
    (out / f"{p}_summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", type=int, choices=(1, 2), required=True)
    ap.add_argument("--mode", choices=("lockstep", "rollback"), required=True)
    for k in ("--port", "--proxy-port", "--seed", "--load-us", "--frames"):
        ap.add_argument(k, type=int, required=True)
    for k in ("--delay-ms", "--start-at", "--deadline"):
        ap.add_argument(k, type=float, required=True)
    ap.add_argument("--out", required=True)
    run(ap.parse_args())


if __name__ == "__main__":
    main()

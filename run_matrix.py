"""Runs the experiment matrix: one netem + two peers per run, sequentially, resumable."""
import argparse
import csv
import ctypes
import shutil
import json
import os
import platform
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

from bench.netem import STOP
from bench.quality import RETRY_ABOVE, is_hiccup
from bench.protocol import FRAME_MS

FRAMES = 1920                 # 120 warm-up + 1800 measured
WARMUP = 120


def conditions(exp: str) -> list[dict]:
    if exp == "exp1":
        return [{"delay": d, "jitter": j, "loss": l, "load_ms": 0}
                for d in (0, 25, 50, 100) for j in (0, 10, 25) for l in (0, 0.02, 0.05)]
    if exp == "exp2":
        return [{"delay": 50, "jitter": 10, "loss": 0.02, "load_ms": c} for c in (0, 1, 2, 3, 4, 6, 8)]
    if exp == "pilot":
        return [{"delay": 50, "jitter": 10, "loss": 0.02, "load_ms": 0}]
    raise ValueError(exp)


def plan_runs(exp: str, reps: int, seed: int = 2026) -> list[dict]:
    runs = []
    for c in conditions(exp):
        for rep in range(1, reps + 1):
            for mode in ("lockstep", "rollback"):
                rid = (f"d{c['delay']}_j{c['jitter']}_l{round(c['loss'] * 100)}"
                       f"_c{c['load_ms']}_{mode}_r{rep}")
                runs.append({**c, "exp": exp, "mode": mode, "rep": rep, "seed": rep,
                             "run_id": rid, "out_dir": f"{exp}/{rid}"})
    random.Random(seed).shuffle(runs)
    return runs


def _free_ports(n: int) -> list[int]:
    socks = []
    for _ in range(n):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        socks.append(s)
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


def is_done(run: dict, root: Path) -> bool:
    d = root / run["out_dir"]
    return all((d / f"p{n}_summary.json").exists() for n in (1, 2))


def execute(run: dict, root: Path) -> bool:
    out = root / run["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    load_us = round(run["load_ms"] * 1000)
    (out / "run.json").write_text(json.dumps({**run, "load_us": load_us, "frames": FRAMES,
                                              "warmup": WARMUP}, indent=2))
    proxy, p1, p2 = _free_ports(3)
    start = time.time() + 2.0
    deadline = start + FRAMES * FRAME_MS / 1000 * 3 + 5
    py = sys.executable
    netem = subprocess.Popen([py, "-m", "bench.netem", "--proxy-port", str(proxy),
                              "--p1-port", str(p1), "--p2-port", str(p2),
                              "--delay", str(run["delay"]), "--jitter", str(run["jitter"]),
                              "--loss", str(run["loss"]), "--seed", str(run["seed"]),
                              "--deadline", str(deadline + 2), "--out", str(out / "netem.json")])
    peers = [subprocess.Popen([py, "-m", "bench.peer", "--player", str(n), "--mode", run["mode"],
                               "--port", str(port), "--proxy-port", str(proxy),
                               "--delay-ms", str(run["delay"]), "--seed", str(run["seed"]),
                               "--load-us", str(load_us), "--frames", str(FRAMES),
                               "--start-at", str(start), "--deadline", str(deadline),
                               "--out", str(out)])
             for n, port in ((1, p1), (2, p2))]
    ok = True
    for p in peers:
        try:
            ok &= p.wait(timeout=max(1.0, deadline - time.time() + 10)) == 0
        except subprocess.TimeoutExpired:
            p.kill()
            ok = False
    ctl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ctl.sendto(STOP, ("127.0.0.1", proxy))
    ctl.close()
    try:
        netem.wait(timeout=5)
    except subprocess.TimeoutExpired:
        netem.kill()
    if not ok:
        return False
    sums = [json.loads((out / f"p{n}_summary.json").read_text()) for n in (1, 2)]
    return all(s["completed"] for s in sums)


def hiccups(out: Path, load_ms: float) -> int:
    n = 0
    for p in (1, 2):
        path = Path(out) / f"p{p}_frames.csv"
        if not path.exists():
            continue
        with open(path, newline="") as fh:
            n += sum(is_hiccup(float(r["work_ms"]), int(r["resim_frames"]), load_ms)
                     for r in csv.DictReader(fh))
    return n


def run_with_retry(run: dict, root: Path, execute_fn=None) -> tuple[bool, bool]:
    """Runs once; if the OS visibly interfered, keeps that run aside and runs it again (once)."""
    execute_fn = execute_fn or execute
    ok = execute_fn(run, root)
    out = Path(root) / run["out_dir"]
    if hiccups(out, run["load_ms"]) <= RETRY_ABOVE:
        return ok, False
    shutil.move(str(out), str(out.parent / f"{out.name}_discarded1"))
    return execute_fn(run, root), True


def _ram_gb() -> float | None:
    if os.name != "nt":
        return None

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(m.ullTotalPhys / 2**30, 1)


def _cpu_name() -> str:
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith(("model name", "cpu part")):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def write_env(root: Path, machine: str) -> None:
    env = {"machine": machine, "cpu_name": _cpu_name(),
           "platform": platform.platform(), "processor": platform.processor(),
           "cpu_count": os.cpu_count(), "ram_gb": _ram_gb(), "python": sys.version,
           "written_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    (root / "env.json").write_text(json.dumps(env, indent=2))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=("pilot", "exp1", "exp2"))
    ap.add_argument("--reps", type=int)
    ap.add_argument("--root", default="results")
    ap.add_argument("--machine", default=platform.node(), help="rótulo da máquina (ex.: notebook, colega)")
    a = ap.parse_args(argv)
    reps = a.reps or {"pilot": 1, "exp1": 5, "exp2": 10}[a.exp]
    root = Path(a.root)
    root.mkdir(parents=True, exist_ok=True)
    write_env(root, a.machine)
    runs = plan_runs(a.exp, reps)
    todo = [r for r in runs if not is_done(r, root)]
    log = root / f"{a.exp}_progress.log"
    t_start = time.time()
    for i, run in enumerate(todo, 1):
        t = time.time()
        ok, retried = run_with_retry(run, root)
        el = time.time() - t
        eta = (time.time() - t_start) / i * (len(todo) - i)
        line = (f"[{time.strftime('%H:%M:%S')}] {i}/{len(todo)} {run['run_id']} "
                f"{'ok' if ok else 'INCOMPLETE'}{' RETRIED' if retried else ''} {el:.0f}s ETA {eta / 60:.0f} min")
        print(line, flush=True)
        with open(log, "a") as fh:
            fh.write(line + "\n")


if __name__ == "__main__":
    main()

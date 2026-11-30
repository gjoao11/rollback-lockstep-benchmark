import csv
import json
import socket
import subprocess
import sys
import time


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _peer(player, mode, port, proxy_port, out, frames, start_at, deadline, delay_ms=0):
    return subprocess.Popen([
        sys.executable, "-m", "bench.peer", "--player", str(player), "--mode", mode,
        "--port", str(port), "--proxy-port", str(proxy_port), "--delay-ms", str(delay_ms),
        "--seed", "1", "--load-us", "0", "--frames", str(frames),
        "--start-at", str(start_at), "--deadline", str(deadline), "--out", str(out)])


def _checksums(path):
    with open(path) as fh:
        return {int(r["frame"]): int(r["checksum"]) for r in csv.DictReader(fh)}


def test_peer_pair_direct(tmp_path):
    p1, p2 = _free_port(), _free_port()
    start = time.time() + 1.0
    deadline = start + 20
    procs = [_peer(1, "rollback", p1, p2, tmp_path, 300, start, deadline),
             _peer(2, "rollback", p2, p1, tmp_path, 300, start, deadline)]
    for p in procs:
        assert p.wait(timeout=30) == 0
    for n in (1, 2):
        s = json.loads((tmp_path / f"p{n}_summary.json").read_text())
        assert s["completed"] is True and s["frames_done"] == 300
        assert 0 <= s["cpu_pct"] <= 100
        assert 4.0 <= s["wall_s"] <= 7.0            # 300 frames at 60 Hz = 5 s
    c1, c2 = _checksums(tmp_path / "p1_checksums.csv"), _checksums(tmp_path / "p2_checksums.csv")
    common = c1.keys() & c2.keys()
    assert len(common) > 280 and all(c1[f] == c2[f] for f in common)
    with open(tmp_path / "p1_frames.csv") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 300
    assert set(rows[0]) == {"frame", "t_tick", "work_ms", "stall_ms", "rollback_depth",
                            "resim_frames", "correction"}
    works = sorted(float(r["work_ms"]) for r in rows)
    assert works[150] < 16.67
    with open(tmp_path / "p1_cmds.csv") as fh:
        cmds = list(csv.DictReader(fh))
    assert cmds and set(cmds[0]) == {"frame", "effect_frame", "t_sample", "t_effect"}


def test_peer_lockstep_pair_direct(tmp_path):
    p1, p2 = _free_port(), _free_port()
    start = time.time() + 1.0
    procs = [_peer(1, "lockstep", p1, p2, tmp_path, 120, start, start + 20, delay_ms=50),
             _peer(2, "lockstep", p2, p1, tmp_path, 120, start, start + 20, delay_ms=50)]
    for p in procs:
        assert p.wait(timeout=30) == 0
    s = json.loads((tmp_path / "p1_summary.json").read_text())
    assert s["completed"] is True and s["delay_frames"] == 4
    with open(tmp_path / "p1_cmds.csv") as fh:
        cmds = list(csv.DictReader(fh))
    lat = sorted(float(c["t_effect"]) - float(c["t_sample"]) for c in cmds)
    assert 55 <= lat[len(lat) // 2] <= 80                # D=4 frames ≈ 66.7 ms


def test_peer_exits_on_deadline(tmp_path):
    p1, p2 = _free_port(), _free_port()
    start = time.time() + 0.5
    t = time.time()
    proc = _peer(1, "lockstep", p1, p2, tmp_path, 1000, start, start + 2.5)
    assert proc.wait(timeout=10) == 0
    assert time.time() - t < 6
    s = json.loads((tmp_path / "p1_summary.json").read_text())
    assert s["completed"] is False and s["frames_done"] < 1000

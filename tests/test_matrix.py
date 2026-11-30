import json

import run_matrix
from run_matrix import conditions, plan_runs


def test_condition_counts():
    assert len(conditions("exp1")) == 36
    assert len(conditions("exp2")) == 7
    assert len(conditions("pilot")) == 1
    assert {c["load_ms"] for c in conditions("exp2")} == {0, 1, 2, 3, 4, 6, 8}
    assert all(c["load_ms"] == 0 for c in conditions("exp1"))


def test_plan_is_reproducible_and_paired():
    r = plan_runs("exp2", 10)
    assert r == plan_runs("exp2", 10) and len(r) == 140
    assert len({x["run_id"] for x in r}) == 140
    pairs = {}
    for x in r:
        pairs.setdefault((x["load_ms"], x["rep"]), {})[x["mode"]] = x["seed"]
    assert all(v["lockstep"] == v["rollback"] for v in pairs.values())
    assert [x["run_id"] for x in r] != sorted(x["run_id"] for x in r)   # shuffled


def test_matrix_skips_completed_runs(tmp_path, monkeypatch):
    runs = plan_runs("pilot", 1)
    done = runs[0]
    (tmp_path / done["out_dir"]).mkdir(parents=True)
    for n in (1, 2):
        (tmp_path / done["out_dir"] / f"p{n}_summary.json").write_text("{}")
    called = []
    monkeypatch.setattr(run_matrix, "execute", lambda run, root: called.append(run["run_id"]) or True)
    run_matrix.main(["pilot", "--root", str(tmp_path)])
    assert called == [r["run_id"] for r in runs[1:]]
    assert (tmp_path / "env.json").exists()


def _frames_csv(d, load_ms, slow_frames):
    import csv
    d.mkdir(parents=True, exist_ok=True)
    for n in (1, 2):
        with open(d / f"p{n}_frames.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["frame", "t_tick", "work_ms", "stall_ms", "rollback_depth", "resim_frames",
                        "correction"])
            for f in range(200):
                resim = 3 if f % 10 == 0 else 0
                work = (1 + resim) * load_ms + 0.2 + (500.0 if (n == 1 and f in slow_frames) else 0)
                w.writerow([f, f * 16.7, work, 0, resim, resim, 0])
        (d / f"p{n}_summary.json").write_text("{}")


def test_hiccups_counts_only_unexplained_slow_frames(tmp_path):
    from run_matrix import hiccups
    _frames_csv(tmp_path, 4, slow_frames={5, 50, 51})
    assert hiccups(tmp_path, 4) == 3          # resim frames cost (1+3)*4 ms and are not hiccups


def test_contaminated_run_is_retried_once(tmp_path):
    from run_matrix import run_with_retry
    run = {"run_id": "x", "out_dir": "exp2/x", "load_ms": 4}
    calls = []

    def fake_execute(r, root):
        calls.append(1)
        _frames_csv(root / r["out_dir"], 4, slow_frames=set(range(30)) if len(calls) == 1 else set())
        return True

    ok, retried = run_with_retry(run, tmp_path, fake_execute)
    assert ok and retried and len(calls) == 2
    assert (tmp_path / "exp2" / "x_discarded1" / "p1_frames.csv").exists()
    assert (tmp_path / "exp2" / "x" / "p1_frames.csv").exists()


def test_clean_run_is_not_retried(tmp_path):
    from run_matrix import run_with_retry
    run = {"run_id": "y", "out_dir": "exp2/y", "load_ms": 4}
    calls = []

    def fake_execute(r, root):
        calls.append(1)
        _frames_csv(root / r["out_dir"], 4, slow_frames={7})
        return True

    assert run_with_retry(run, tmp_path, fake_execute) == (True, False) and len(calls) == 1


def test_env_records_machine_label_and_cpu_name(tmp_path, monkeypatch):
    monkeypatch.setattr(run_matrix, "execute", lambda run, root: True)
    run_matrix.main(["pilot", "--root", str(tmp_path), "--machine", "colega"])
    env = json.loads((tmp_path / "env.json").read_text())
    assert env["machine"] == "colega"
    assert env["cpu_name"] and "Family" not in env["cpu_name"]

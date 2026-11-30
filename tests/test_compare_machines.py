import json

import pandas as pd

from analysis.compare_machines import compare_roots, machine_summary


def _root(tmp_path, name, rb_p99_by_load, ls_resp_extra=0.0):
    root = tmp_path / name
    root.mkdir()
    (root / "env.json").write_text(json.dumps({"machine": name, "cpu_name": f"CPU {name}"}))
    rows = []
    for rep in (1, 2, 3):
        for d in (0, 50, 100):
            dframes = {0: 1, 50: 4, 100: 7}[d]
            rows.append({"exp": "exp1", "mode": "lockstep", "rep": rep, "delay": d, "jitter": 0, "loss": 0.0,
                         "load_ms": 0, "resp_p50_ms": dframes * 1000 / 60 + ls_resp_extra,
                         "work_p99_ms": 0.10, "over_budget_pct": 0.0, "completed": True,
                         "desyncs": 0, "hiccups": 0})
            rows.append({"exp": "exp1", "mode": "rollback", "rep": rep, "delay": d, "jitter": 0, "loss": 0.0,
                         "load_ms": 0, "resp_p50_ms": 0.05, "work_p99_ms": 0.20 + 0.01 * rep,
                         "over_budget_pct": 0.0, "completed": True, "desyncs": 0, "hiccups": 0})
        for load, rb in rb_p99_by_load.items():
            rows.append({"exp": "exp2", "mode": "rollback", "rep": rep, "delay": 50, "jitter": 10, "loss": 0.02,
                         "load_ms": load, "resp_p50_ms": load, "work_p99_ms": rb,
                         "over_budget_pct": 10.0 if rb > 16.67 else 0.0, "completed": True,
                         "desyncs": 0, "hiccups": 0})
            rows.append({"exp": "exp2", "mode": "lockstep", "rep": rep, "delay": 50, "jitter": 10, "loss": 0.02,
                         "load_ms": load, "resp_p50_ms": 70, "work_p99_ms": load + 1,
                         "over_budget_pct": 0.0, "completed": True, "desyncs": 0, "hiccups": 0})
    pd.DataFrame(rows).to_csv(root / "runs.csv", index=False)
    return root


def test_machine_summary_values(tmp_path):
    root = _root(tmp_path, "notebook", {0: 0.2, 2: 12.0, 3: 18.0, 4: 30.0}, ls_resp_extra=2.0)
    s = machine_summary(root)
    assert s["machine"] == "notebook" and s["cpu_name"] == "CPU notebook"
    assert abs(s["ls_resp_excess_ms"] - 2.0) < 1e-6          # lockstep response beyond D frames
    assert s["rb_resp_max_ms"] == 0.05
    assert s["exp1_cliff_work_p99_median"] == 1.0           # rollback costlier in every condition
    assert s["rb_break_load_ms"] == 3 and s["ls_break_load_ms"] is None
    assert s["runs_incomplete"] == 0 and s["runs_with_desync"] == 0


def test_compare_roots_side_by_side(tmp_path):
    a = _root(tmp_path, "notebook", {0: 0.2, 3: 18.0, 4: 30.0})
    b = _root(tmp_path, "colega", {0: 0.2, 3: 14.0, 4: 22.0})
    out = compare_roots([a, b], tmp_path / "cmp")
    assert list(out.columns) == ["notebook", "colega"]
    assert out.loc["rb_break_load_ms", "notebook"] == 3 and out.loc["rb_break_load_ms", "colega"] == 4
    assert (tmp_path / "cmp" / "compare_machines.csv").exists()
    tex = (tmp_path / "cmp" / "compare_machines.tex").read_text(encoding="utf-8")
    assert r"\toprule" in tex and "colega" in tex and "máquina" in tex.lower()

import csv
import json

import pandas as pd

from analysis.analyze import cliffs_delta, compare, summarize_run


def test_cliffs_delta():
    assert cliffs_delta([1, 2, 3], [4, 5, 6]) == -1.0
    assert cliffs_delta([4, 5, 6], [1, 2, 3]) == 1.0
    assert cliffs_delta([1, 2], [1, 2]) == 0.0


def _write(path, header, rows):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def _synthetic_run(d, desync_frame=None):
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.json").write_text(json.dumps({"exp": "exp1", "delay": 50, "jitter": 10, "loss": 0.02,
                                            "load_ms": 0, "mode": "rollback", "rep": 1,
                                            "run_id": "x", "warmup": 120}))
    for n in (1, 2):
        frames = [[f, f * 16.667, 20.0 if f == 150 else 1.0, 0.0, 3 if f % 10 == 0 else 0,
                   3 if f % 10 == 0 else 0, 0] for f in range(200)]
        _write(d / f"p{n}_frames.csv", ["frame", "t_tick", "work_ms", "stall_ms", "rollback_depth",
                                        "resim_frames", "correction"], frames)
        cmds = [[f, f, f * 16.667, f * 16.667 + (5.0 if f >= 120 else 999.0)] for f in range(0, 200, 20)]
        _write(d / f"p{n}_cmds.csv", ["frame", "effect_frame", "t_sample", "t_effect"], cmds)
        chks = [[f, 7 if (n == 2 and f == desync_frame) else 1] for f in range(200)]
        _write(d / f"p{n}_checksums.csv", ["frame", "checksum"], chks)
        (d / f"p{n}_summary.json").write_text(json.dumps({"cpu_pct": 10.0 * n, "completed": True}))


def test_summarize_run_on_synthetic(tmp_path):
    _synthetic_run(tmp_path)
    s = summarize_run(tmp_path)
    assert s["mode"] == "rollback" and s["delay"] == 50
    assert s["work_max_ms"] == 20.0
    assert abs(s["over_budget_pct"] - 100 / 80) < 1e-6
    assert s["resp_p50_ms"] == 5.0                    # warm-up commands discarded
    assert s["desyncs"] == 0 and s["completed"] is True
    assert s["cpu_pct"] == 15.0
    assert s["mean_depth"] == 3.0 and s["max_depth"] == 3


def test_summarize_run_counts_desyncs(tmp_path):
    _synthetic_run(tmp_path, desync_frame=130)
    assert summarize_run(tmp_path)["desyncs"] == 1


def test_compare_detects_clear_difference():
    rows = [{"delay": 50, "mode": "lockstep", "resp_p50_ms": 60 + i} for i in range(5)]
    rows += [{"delay": 50, "mode": "rollback", "resp_p50_ms": 0.1 * i} for i in range(5)]
    out = compare(pd.DataFrame(rows), "resp_p50_ms", ["delay"])
    r = out.iloc[0]
    assert r["med_lockstep"] == 62 and abs(r["med_rollback"] - 0.2) < 1e-9
    assert r["cliffs_delta"] == -1.0 and r["p_value"] < 0.05
    assert r["ci_low"] < r["diff_median"] < r["ci_high"] < 0


def test_main_writes_figures_and_tables(tmp_path):
    from analysis.analyze import main
    for exp, conds in (("exp1", [(d, j, l, 0) for d in (0, 50) for j in (0, 10) for l in (0, 0.02)]),
                       ("exp2", [(50, 10, 0.02, c) for c in (0, 2, 4)])):
        for d, j, l, c in conds:
            for mode in ("lockstep", "rollback"):
                for rep in (1, 2):
                    rd = tmp_path / exp / f"{d}_{j}_{l}_{c}_{mode}_{rep}"
                    _synthetic_run(rd)
                    meta = json.loads((rd / "run.json").read_text())
                    meta.update(exp=exp, delay=d, jitter=j, loss=l, load_ms=c, mode=mode, rep=rep)
                    (rd / "run.json").write_text(json.dumps(meta))
    main(str(tmp_path))
    for f in ("runs.csv", "stats_exp1.csv", "stats_exp2.csv", "tables.tex",
              "figures/resp_exp1.pdf", "figures/work_exp2.pdf", "figures/depth_exp1.pdf"):
        assert (tmp_path / f).exists(), f
    tex = (tmp_path / "tables.tex").read_text(encoding="utf-8")
    assert r"\toprule" in tex and r"\bottomrule" in tex and "repetições" in tex and "Holm" in tex


def test_summarize_run_reports_hiccups(tmp_path):
    _synthetic_run(tmp_path)          # load 0, one frame at 20 ms with no resim -> 1 hiccup per player
    assert summarize_run(tmp_path)["hiccups"] == 2


def test_holm_adjust():
    from analysis.analyze import holm
    adj = holm([0.01, 0.04, 0.03])
    assert [round(x, 6) for x in adj] == [0.03, 0.06, 0.06]


def test_paired_wilcoxon_pairs_by_condition_and_rep():
    from analysis.analyze import paired_wilcoxon
    rows = []
    for c in (0, 1, 2, 3):
        for rep in range(1, 6):
            rows.append({"load_ms": c, "rep": rep, "mode": "lockstep", "work_p99_ms": 1.0 + rep})
            rows.append({"load_ms": c, "rep": rep, "mode": "rollback", "work_p99_ms": 1.5 + rep + 0.01 * c})
    r = paired_wilcoxon(pd.DataFrame(rows), "work_p99_ms", ["load_ms"])
    assert r["n_pairs"] == 20 and r["n_rollback_greater"] == 20
    assert r["p_value"] < 1e-3 and abs(r["median_diff"] - 0.515) < 1e-9

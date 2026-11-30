"""Aggregates runs and compares Rollback vs Lockstep per condition.

Usage: python -m analysis.analyze results
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu, wilcoxon

from bench.quality import is_hiccup

FRAME_MS = 1000.0 / 60.0
COND = ["delay", "jitter", "loss", "load_ms"]


def cliffs_delta(x, y) -> float:
    x, y = np.asarray(x, float), np.asarray(y, float)
    gt = (x[:, None] > y[None, :]).sum()
    lt = (x[:, None] < y[None, :]).sum()
    return float((gt - lt) / (len(x) * len(y)))


def summarize_run(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / "run.json").read_text())
    warm = meta.get("warmup", 120)
    frames, cmds, sums, chks = [], [], [], []
    for n in (1, 2):
        f = pd.read_csv(run_dir / f"p{n}_frames.csv")
        frames.append(f[f.frame >= warm].assign(player=n))
        c = pd.read_csv(run_dir / f"p{n}_cmds.csv")
        cmds.append(c[c.frame >= warm])
        sums.append(json.loads((run_dir / f"p{n}_summary.json").read_text()))
        chks.append(pd.read_csv(run_dir / f"p{n}_checksums.csv").set_index("frame")["checksum"])
    fr = pd.concat(frames)
    cm = pd.concat(cmds)
    resp = cm.t_effect - cm.t_sample
    common = chks[0].index.intersection(chks[1].index)
    rb = fr[fr.rollback_depth > 0]
    per_player_secs = []
    for n in (1, 2):
        t = fr[fr.player == n].t_tick
        per_player_secs.append(max((t.max() - t.min()) / 1000, 1e-9) if len(t) > 1 else np.nan)
    secs = float(np.nansum(per_player_secs))     # player-seconds measured
    out = {k: meta.get(k) for k in ("exp", "run_id", "mode", "rep", *COND)}
    out.update({
        "completed": all(s.get("completed") for s in sums),
        "n_frames": len(fr),
        "n_cmds": len(cm),
        "resp_p50_ms": float(resp.median()) if len(resp) else np.nan,
        "resp_p95_ms": float(resp.quantile(.95)) if len(resp) else np.nan,
        "resp_p99_ms": float(resp.quantile(.99)) if len(resp) else np.nan,
        "resp_p50_frames": float((cm.effect_frame - cm.frame).median()) if len(cm) else np.nan,
        "work_p50_ms": float(fr.work_ms.median()),
        "work_p95_ms": float(fr.work_ms.quantile(.95)),
        "work_p99_ms": float(fr.work_ms.quantile(.99)),
        "work_max_ms": float(fr.work_ms.max()),
        "over_budget_pct": float(100 * (fr.work_ms > FRAME_MS).mean()),
        "stall_frames_pct": float(100 * (fr.stall_ms > 0).mean()),
        "stall_total_ms": float(fr.stall_ms.sum() / 2),          # per player
        "fps": float(len(fr) / secs) if secs else np.nan,
        "cpu_pct": float(np.mean([s.get("cpu_pct", np.nan) for s in sums])),
        "rollbacks_per_s": float(len(rb) / secs) if secs else np.nan,
        "resim_per_s": float(rb.resim_frames.sum() / secs) if secs else np.nan,
        "mean_depth": float(rb.rollback_depth.mean()) if len(rb) else 0.0,
        "max_depth": int(rb.rollback_depth.max()) if len(rb) else 0,
        "corrections": int(fr.correction.sum()),
        "desyncs": int((chks[0][common] != chks[1][common]).sum()),
        "hiccups": int(sum(is_hiccup(w, r, meta.get("load_ms", 0))
                           for w, r in zip(fr.work_ms, fr.resim_frames))),
    })
    return out


def _boot_ci(x, y, n_boot=2000, seed=0):
    rng = np.random.default_rng(seed)
    x, y = np.asarray(x, float), np.asarray(y, float)
    d = [np.median(rng.choice(y, len(y))) - np.median(rng.choice(x, len(x))) for _ in range(n_boot)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def compare(df: pd.DataFrame, metric: str, by: list[str]) -> pd.DataFrame:
    """Per condition: Rollback minus Lockstep. Negative diff/delta = Rollback lower."""
    rows = []
    for key, g in df.groupby(by):
        key = key if isinstance(key, tuple) else (key,)
        ls = g[g["mode"] == "lockstep"][metric].dropna()
        rb = g[g["mode"] == "rollback"][metric].dropna()
        if len(ls) == 0 or len(rb) == 0:
            continue
        if np.ptp(np.r_[ls, rb]) == 0:
            p = 1.0
        else:
            p = float(mannwhitneyu(rb, ls, alternative="two-sided").pvalue)
        lo, hi = _boot_ci(ls, rb)
        rows.append({**dict(zip(by, key)), "metric": metric, "n_lockstep": len(ls), "n_rollback": len(rb),
                     "med_lockstep": float(ls.median()), "med_rollback": float(rb.median()),
                     "diff_median": float(rb.median() - ls.median()),
                     "ci_low": lo, "ci_high": hi, "p_value": p,
                     "cliffs_delta": cliffs_delta(rb, ls)})
    return pd.DataFrame(rows)


def holm(pvals) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    p = np.asarray(pvals, float)
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj.tolist()


def paired_wilcoxon(df: pd.DataFrame, metric: str, by: list[str]) -> dict:
    """Pooled paired test: each (condition, rep) pair shares input and network seeds."""
    piv = df.pivot_table(index=by + ["rep"], columns="mode", values=metric).dropna()
    d = piv["rollback"] - piv["lockstep"]
    p = 1.0 if (d == 0).all() else float(wilcoxon(d).pvalue)
    return {"metric": metric, "n_pairs": int(len(d)), "n_rollback_greater": int((d > 0).sum()),
            "median_diff": float(d.median()), "p_value": p}


def collect(root: Path) -> pd.DataFrame:
    rows = [summarize_run(d) for d in sorted(Path(root).glob("*/*"))
            if "_discarded" not in d.name and (d / "run.json").exists()
            and (d / "p1_summary.json").exists() and (d / "p2_summary.json").exists()]
    return pd.DataFrame(rows)


METRICS = ["resp_p50_ms", "resp_p95_ms", "work_p50_ms", "work_p99_ms", "work_max_ms",
           "over_budget_pct", "cpu_pct", "stall_frames_pct", "fps"]


def main(root: str = "results") -> None:
    root = Path(root)
    df = collect(root)
    df.to_csv(root / "runs.csv", index=False)
    print(f"{len(df)} runs; incomplete={int((~df.completed).sum())}; "
          f"runs with desync={int((df.desyncs > 0).sum())}; "
          f"runs with hiccups>0={int((df.hiccups > 0).sum())}")
    all_stats = {}
    for exp, by in (("exp1", ["delay", "jitter", "loss"]), ("exp2", ["load_ms"])):
        sub = df[df.exp == exp]
        if sub.empty:
            continue
        stats = pd.concat([compare(sub, m, by) for m in METRICS], ignore_index=True)
        stats["p_holm"] = stats.groupby("metric")["p_value"].transform(lambda s: pd.Series(holm(s), index=s.index))
        stats.to_csv(root / f"stats_{exp}.csv", index=False)
        all_stats[exp] = stats
        pd.DataFrame([paired_wilcoxon(sub, m, by) for m in METRICS]).to_csv(
            root / f"paired_{exp}.csv", index=False)
        print(f"{exp}: {len(sub)} runs -> stats_{exp}.csv")
    from analysis import figures, tables
    figures.write_all(df, root)
    tables.write_all(all_stats, root)


if __name__ == "__main__":
    main(*sys.argv[1:])

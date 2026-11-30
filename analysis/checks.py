"""Numbers quoted in the paper that are not in the tables written by analyze.py.

Usage: python -m analysis.checks results
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def _runs(root: Path):
    for exp in ("exp1", "exp2"):
        for d in sorted((Path(root) / exp).glob("*")):
            if "_discarded" not in d.name and (d / "run.json").exists():
                yield d, json.loads((d / "run.json").read_text(encoding="utf-8"))


def realized_loss(root: Path) -> dict[float, list[float]]:
    """Per configured loss, the percentage actually dropped in each run."""
    out: dict[float, list[float]] = {}
    for d, meta in _runs(root):
        net = json.loads((d / "netem.json").read_text(encoding="utf-8"))
        dirs = (net["p1_to_p2"], net["p2_to_p1"])
        total = sum(x["sent"] + x["dropped"] for x in dirs)      # "sent" counts forwarded packets only
        out.setdefault(meta["loss"], []).append(100 * sum(x["dropped"] for x in dirs) / total)
    return out


def rollback_frames(root: Path) -> pd.DataFrame:
    """Measured rollback frames of experiment 2 with load: depth and excess over (1 + k) * c."""
    parts = []
    for d, meta in _runs(root):
        if meta["exp"] != "exp2" or meta["mode"] != "rollback" or meta["load_ms"] == 0:
            continue
        for n in (1, 2):
            f = pd.read_csv(d / f"p{n}_frames.csv")
            f = f[(f.frame >= meta.get("warmup", 120)) & (f.resim_frames > 0)]
            parts.append(pd.DataFrame({"depth": f.resim_frames,
                                       "excess_ms": f.work_ms - (1 + f.resim_frames) * meta["load_ms"]}))
    return pd.concat(parts, ignore_index=True)


def main(root: str = "results") -> None:
    for loss, pct in sorted(realized_loss(Path(root)).items()):
        print(f"configured loss {100 * loss:.0f}%: median {np.median(pct):.2f}% "
              f"({min(pct):.2f} to {max(pct):.2f}%)")
    rb = rollback_frames(Path(root))
    print(f"{len(rb)} rollback frames with load; excess over (1 + k)c: "
          f"median {rb.excess_ms.median():.2f} ms, p99 {rb.excess_ms.quantile(.99):.2f} ms")
    for k, share in (100 * rb.depth.value_counts(normalize=True).sort_index()).items():
        print(f"depth {k}: {share:.1f}%")


if __name__ == "__main__":
    main(*sys.argv[1:])

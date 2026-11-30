"""Side-by-side comparison of the main conclusions across machines (replication, not pooling).

Usage: python -m analysis.compare_machines results results_colega [--out results/compare]
Each root is analysed on its own; runs from different machines are never mixed.
"""
import argparse
import json
import math
from pathlib import Path

import pandas as pd

from analysis.analyze import collect, compare

FRAME_MS = 1000.0 / 60.0

LABELS = {
    "cpu_name": "CPU",
    "runs": "Execuções analisadas",
    "runs_incomplete": "Execuções incompletas",
    "runs_with_desync": "Execuções com dessincronização",
    "runs_with_hiccups": "Execuções com interferência do SO",
    "ls_resp_excess_ms": "Lockstep: resposta além de D quadros, mediana (ms)",
    "rb_resp_max_ms": "Rollback: maior resposta p50 no Exp. 1 (ms)",
    "exp1_cliff_work_p99_median": "Exp. 1: $\\delta$ de Cliff mediano, quadro p99 (R vs L)",
    "exp1_conds_rb_costlier_pct": "Exp. 1: condições com R mais custoso (\\%)",
    "rb_break_load_ms": "Exp. 2: menor carga com R acima de 16,67 ms no p99 (ms)",
    "ls_break_load_ms": "Exp. 2: menor carga com L acima de 16,67 ms no p99 (ms)",
    "rb_over_budget_at_max_load_pct": "Exp. 2: R, quadros acima do orçamento na maior carga (\\%)",
}


def _runs(root: Path) -> pd.DataFrame:
    csv = root / "runs.csv"
    return pd.read_csv(csv) if csv.exists() else collect(root)


def _break_load(e2: pd.DataFrame, mode: str):
    med = e2[e2["mode"] == mode].groupby("load_ms")["work_p99_ms"].median().sort_index()
    over = med[med > FRAME_MS]
    return int(over.index[0]) if len(over) else None


def machine_summary(root: Path) -> dict:
    root = Path(root)
    env = json.loads((root / "env.json").read_text()) if (root / "env.json").exists() else {}
    df = _runs(root)
    df = df[df.exp.isin(["exp1", "exp2"])]
    s = {"machine": env.get("machine", root.name), "cpu_name": env.get("cpu_name", "?"),
         "runs": len(df),
         "runs_incomplete": int((~df.completed.astype(bool)).sum()),
         "runs_with_desync": int((df.desyncs > 0).sum()),
         "runs_with_hiccups": int((df.hiccups > 0).sum()) if "hiccups" in df else None}
    e1 = df[df.exp == "exp1"]
    if not e1.empty:
        ls = e1[e1["mode"] == "lockstep"]
        d_frames = ls.delay.map(lambda d: math.ceil(d / FRAME_MS - 1e-9) + 1)
        s["ls_resp_excess_ms"] = float((ls.resp_p50_ms - d_frames * FRAME_MS).median())
        s["rb_resp_max_ms"] = float(e1[e1["mode"] == "rollback"].resp_p50_ms.max())
        st = compare(e1, "work_p99_ms", ["delay", "jitter", "loss"])
        s["exp1_cliff_work_p99_median"] = float(st.cliffs_delta.median())
        s["exp1_conds_rb_costlier_pct"] = float(100 * (st.cliffs_delta > 0).mean())
    e2 = df[df.exp == "exp2"]
    if not e2.empty:
        s["rb_break_load_ms"] = _break_load(e2, "rollback")
        s["ls_break_load_ms"] = _break_load(e2, "lockstep")
        top = e2[(e2["mode"] == "rollback") & (e2.load_ms == e2.load_ms.max())]
        s["rb_over_budget_at_max_load_pct"] = float(top.over_budget_pct.median())
    return s


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "não atingido"
    if isinstance(v, float):
        return f"{v:.2f}".replace(".", ",")
    return str(v)


def compare_roots(roots: list, out: Path) -> pd.DataFrame:
    sums = [machine_summary(Path(r)) for r in roots]
    table = pd.DataFrame({s["machine"]: {k: v for k, v in s.items() if k != "machine"} for s in sums})
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "compare_machines.csv")
    cols = list(table.columns)
    lines = [r"\begin{table}[ht]", r"\centering", r"\small",
             r"\caption{Replicação: principais resultados por máquina (cada máquina analisada separadamente).}",
             r"\label{tab:maquinas}",
             r"\begin{tabular}{l" + "r" * len(cols) + "}", r"\toprule",
             "Indicador por máquina & " + " & ".join(cols) + r" \\", r"\midrule"]
    for key in table.index:
        lines.append(LABELS.get(key, key) + " & " + " & ".join(_fmt(table.loc[key, c]) for c in cols) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    (out / "compare_machines.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return table


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--out", default="results/compare")
    a = ap.parse_args(argv)
    print(compare_roots(a.roots, Path(a.out)).to_string())


if __name__ == "__main__":
    main()

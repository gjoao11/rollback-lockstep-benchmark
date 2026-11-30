"""booktabs tables for the paper, Portuguese decimal comma."""
from pathlib import Path

import pandas as pd


def _n(x, d=2) -> str:
    if pd.isna(x):
        return "--"
    return f"{x:.{d}f}".replace(".", ",")


def _p(p) -> str:
    if pd.isna(p):
        return "--"
    return "$<$0,001" if p < 0.001 else _n(p, 3)


def _wide(stats: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    return stats.pivot_table(index=by, columns="metric",
                             values=["med_lockstep", "med_rollback", "cliffs_delta", "p_holm"])


def table_exp1(stats: pd.DataFrame) -> str:
    w = _wide(stats, ["delay", "jitter", "loss"])
    lines = [r"\begin{table}[ht]", r"\centering", r"\scriptsize",
             r"\caption{Experimento 1: mediana entre repetições por condição de rede "
             r"(L = Lockstep, R = Rollback). $\delta$ de Cliff (R em relação a L) e $p$ (Mann-Whitney com correção de Holm) "
             r"referem-se ao p99 do tempo por quadro.}",
             r"\label{tab:exp1}",
             r"\begin{tabular}{rrr rr rr rr rr}", r"\toprule",
             r"Atraso & Jitter & Perda & \multicolumn{2}{c}{Resposta p50 (ms)} & "
             r"\multicolumn{2}{c}{Quadro p99 (ms)} & \multicolumn{2}{c}{CPU (\%)} & $\delta$ & $p$ \\",
             r"(ms) & (ms) & (\%) & L & R & L & R & L & R & & \\", r"\midrule"]
    for (d, j, l), r in w.iterrows():
        lines.append(" & ".join([
            _n(d, 0), _n(j, 0), _n(l * 100, 0),
            _n(r[("med_lockstep", "resp_p50_ms")], 1), _n(r[("med_rollback", "resp_p50_ms")], 2),
            _n(r[("med_lockstep", "work_p99_ms")]), _n(r[("med_rollback", "work_p99_ms")]),
            _n(r[("med_lockstep", "cpu_pct")], 1), _n(r[("med_rollback", "cpu_pct")], 1),
            _n(r[("cliffs_delta", "work_p99_ms")]), _p(r[("p_holm", "work_p99_ms")])]) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


def table_exp2(stats: pd.DataFrame) -> str:
    w = _wide(stats, ["load_ms"])
    lines = [r"\begin{table}[ht]", r"\centering", r"\small",
             r"\caption{Experimento 2 (atraso 50 ms, jitter 10 ms, perda 2\%): efeito da carga "
             r"artificial por quadro. $\delta$ de Cliff e $p$ (Mann-Whitney com correção de Holm) "
             r"referem-se ao p99 do tempo por quadro.}",
             r"\label{tab:exp2}",
             r"\begin{tabular}{r rr rr rr rr}", r"\toprule",
             r"Carga & \multicolumn{2}{c}{Quadro p99 (ms)} & "
             r"\multicolumn{2}{c}{Acima de 16,67 ms (\%)} & "
             r"\multicolumn{2}{c}{CPU (\%)} & $\delta$ & $p$ \\",
             r"(ms) & L & R & L & R & L & R & & \\", r"\midrule"]
    for c, r in w.iterrows():
        lines.append(" & ".join([
            _n(c, 0),
            _n(r[("med_lockstep", "work_p99_ms")]), _n(r[("med_rollback", "work_p99_ms")]),
            _n(r[("med_lockstep", "over_budget_pct")], 1), _n(r[("med_rollback", "over_budget_pct")], 1),
            _n(r[("med_lockstep", "cpu_pct")], 1), _n(r[("med_rollback", "cpu_pct")], 1),
            _n(r[("cliffs_delta", "work_p99_ms")]), _p(r[("p_holm", "work_p99_ms")])]) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines)


def write_all(stats: dict, root: Path) -> None:
    parts = []
    if "exp1" in stats:
        parts.append(table_exp1(stats["exp1"]))
    if "exp2" in stats:
        parts.append(table_exp2(stats["exp2"]))
    (Path(root) / "tables.tex").write_text("\n\n".join(parts) + "\n", encoding="utf-8")

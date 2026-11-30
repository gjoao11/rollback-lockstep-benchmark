"""Static figures for the paper (PDF, Portuguese labels, decimal comma)."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

FRAME_MS = 1000.0 / 60.0
# categorical slots 1-2 of the validated palette; mode identity also carried by marker + dash
STYLE = {
    "lockstep": dict(color="#257de0", marker="o", linestyle="-", label="Lockstep"),
    "rollback": dict(color="#f47230", marker="s", linestyle="--", label="Rollback"),
}
INK, INK2, GRID = "#1f1f1f", "#5c5c5c", "#e6e6e6"
JITTER_RAMP = ["#84b9f3", "#257de0", "#0f4a96"]   # ordinal blue steps for an ordered variable
JITTER_MARKERS = ["o", "^", "D"]


def _comma(x, _pos=None) -> str:
    return f"{x:g}".replace(".", ",")


def _style_ax(ax, log_y: bool = False) -> None:
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=7)
    ax.xaxis.set_major_formatter(FuncFormatter(_comma))
    if not log_y:
        ax.yaxis.set_major_formatter(FuncFormatter(_comma))


def _agg(df: pd.DataFrame, by: list[str], metric: str) -> pd.DataFrame:
    return df.groupby(by)[metric].agg(["median", "min", "max"]).reset_index()


def _line(ax, g: pd.DataFrame, x: str, mode: str) -> None:
    st = STYLE[mode]
    ax.errorbar(g[x], g["median"], yerr=[g["median"] - g["min"], g["max"] - g["median"]],
                color=st["color"], marker=st["marker"], linestyle=st["linestyle"], linewidth=1.5,
                markersize=4, capsize=2, elinewidth=0.8, label=st["label"])


def resp_exp1(df: pd.DataFrame, out: Path) -> None:
    jit = sorted(df.jitter.unique())
    loss = sorted(df.loss.unique())
    fig, axes = plt.subplots(len(loss), len(jit), figsize=(6.3, 1.9 * len(loss) + 0.4),
                             sharex=True, sharey=True, squeeze=False)
    for i, l in enumerate(loss):
        for j, jt in enumerate(jit):
            ax = axes[i][j]
            sub = df[(df.loss == l) & (df.jitter == jt)]
            for mode in ("lockstep", "rollback"):
                g = _agg(sub[sub["mode"] == mode], ["delay"], "resp_p50_ms")
                _line(ax, g, "delay", mode)
            ax.set_yscale("log")
            _style_ax(ax, log_y=True)
            ax.set_title(f"jitter {_comma(jt)} ms · perda {_comma(l * 100)} %", fontsize=7.5, color=INK)
            if i == len(loss) - 1:
                ax.set_xlabel("atraso unidirecional (ms)", fontsize=7.5, color=INK)
            if j == 0:
                ax.set_ylabel("resposta, mediana\n(ms, escala log)", fontsize=7.5, color=INK)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=2, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out)
    plt.close(fig)


def work_exp2(df: pd.DataFrame, out: Path) -> None:
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.3, 2.6))
    for mode in ("lockstep", "rollback"):
        sub = df[df["mode"] == mode]
        _line(a, _agg(sub, ["load_ms"], "work_p99_ms"), "load_ms", mode)
        _line(b, _agg(sub, ["load_ms"], "over_budget_pct"), "load_ms", mode)
    a.axhline(FRAME_MS, color=INK, linewidth=0.9, linestyle="-.")
    a.annotate("orçamento 16,67 ms", (df.load_ms.max(), FRAME_MS), xytext=(0, -9),
               textcoords="offset points", ha="right", fontsize=6.5, color=INK)
    a.set_ylabel("tempo por quadro, p99 (ms)", fontsize=7.5, color=INK)
    b.set_ylabel("quadros acima do orçamento (%)", fontsize=7.5, color=INK)
    for ax, t in ((a, "(a)"), (b, "(b)")):
        _style_ax(ax)
        ax.set_xlabel("carga artificial por quadro (ms)", fontsize=7.5, color=INK)
        ax.set_title(t, fontsize=8, color=INK, loc="left")
    a.legend(frameon=False, fontsize=6.5)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def depth_exp1(df: pd.DataFrame, out: Path) -> None:
    rb = df[df["mode"] == "rollback"]
    loss = sorted(rb.loss.unique())
    fig, axes = plt.subplots(1, len(loss), figsize=(6.3, 2.3), sharey=True, squeeze=False)
    for k, l in enumerate(loss):
        ax = axes[0][k]
        for c, mk, jt in zip(JITTER_RAMP, JITTER_MARKERS, sorted(rb.jitter.unique())):
            g = _agg(rb[(rb.loss == l) & (rb.jitter == jt)], ["delay"], "mean_depth")
            ax.errorbar(g.delay, g["median"], yerr=[g["median"] - g["min"], g["max"] - g["median"]],
                        color=c, marker=mk, markersize=4, linewidth=1.5, capsize=2, elinewidth=0.8,
                        label=f"jitter {_comma(jt)} ms")
        _style_ax(ax)
        ax.set_title(f"perda {_comma(l * 100)} %", fontsize=7.5, color=INK)
        ax.set_xlabel("atraso unidirecional (ms)", fontsize=7.5, color=INK)
    axes[0][0].set_ylabel("profundidade média\ndo rollback (quadros)", fontsize=7.5, color=INK)
    axes[0][-1].legend(frameon=False, fontsize=6.5)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def write_all(df: pd.DataFrame, root: Path) -> None:
    out = Path(root) / "figures"
    out.mkdir(parents=True, exist_ok=True)
    e1, e2 = df[df.exp == "exp1"], df[df.exp == "exp2"]
    if not e1.empty:
        resp_exp1(e1, out / "resp_exp1.pdf")
        depth_exp1(e1, out / "depth_exp1.pdf")
    if not e2.empty:
        work_exp2(e2, out / "work_exp2.pdf")

"""Draw the Part III bootstrap figure from the saved results of part3_bootstrap_var.py."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results/part3/bootstrap_var"
FIGURE = ROOT / "figures/part3/bootstrap_var_interval"
BLUE, LIGHT_BLUE, RED, GRAY = "#245d92", "#9dbbd8", "#ba401c", ".84"
WIDTH = 0.025  # bin width, in percentage points
PANELS = {0.01: 4.2, 0.05: 2.15}  # level: left end of the axis
SPAN = 1.75  # same axis length in both panels


def main():
    draws = pd.read_csv(RESULTS / "draws.csv")
    table = pd.read_csv(RESULTS / "intervals.csv")
    summary = json.loads((RESULTS / "summary.json").read_text())
    table = table[(table.confidence == 0.95) & (table.interval == "reversed_tails")].set_index("p")
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.spines.left": False, "pdf.fonttype": 42, "savefig.dpi": 220})
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.7), sharey=True)
    for ax, (p, left) in zip(axes, PANELS.items()):
        low, high, estimate = table.loc[p, ["lower_pct", "upper_pct", "var_pct"]]
        values = draws[f"var_{p:g}"] - summary["subtracted_mean"]
        edges = left + WIDTH * np.arange(round(SPAN / WIDTH) + 1)
        if values.min() < edges[0] or values.max() > edges[-1]:
            raise ValueError(f"Bootstrap values outside the {p:g} panel")
        share = 100 * np.histogram(values, edges)[0] / len(values)
        style = {"width": WIDTH, "align": "edge", "edgecolor": "white", "linewidth": 0.3}
        ax.bar(edges[:-1], share, color=GRAY, **style)
        inside = plt.Rectangle((low, 0), high - low, 100, transform=ax.transData)
        for bar in ax.bar(edges[:-1], share, color=LIGHT_BLUE, **style):
            bar.set_clip_path(inside)  # shade exactly between the interval limits
        ax.plot([estimate] * 2, [0, 13.2], color=BLUE, linewidth=1.8)
        ax.text(estimate, 13.4, f"Estimate {estimate:.2f}", ha="center", va="bottom", weight="bold")
        gaussian = -summary["sigma_next"] * norm.ppf(p) - summary["subtracted_mean"]
        side = -1 if gaussian < estimate else 1
        ax.plot([gaussian] * 2, [0, 7.5], color=RED, linewidth=1.5, linestyle=(0, (4, 2)))
        ax.text(gaussian + 0.03 * side, 7.5, f"Gaussian\n{gaussian:.2f}",
                ha="right" if side < 0 else "left", va="top")
        ax.plot([low, high], [-1.3] * 2, color=BLUE, linewidth=2, marker="|", markersize=8, markeredgewidth=1.6)
        ax.text(low - 0.03, -1.3, f"{low:.2f}", ha="right", va="center")
        ax.text(high + 0.03, -1.3, f"{high:.2f}", ha="left", va="center")
        ax.set(xlim=(left, left + SPAN), ylim=(-2.6, 15.5), yticks=[], xlabel="VaR (% log-return)")
        ax.set_title(f"{100 * p:g}% VaR", loc="left", fontsize=10)
    axes[0].set_ylabel("Share of bootstrap values")
    fig.tight_layout(pad=0.6, w_pad=2)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE.with_suffix(".pdf"), metadata={"CreationDate": None, "ModDate": None})
    fig.savefig(FIGURE.with_suffix(".png"))


if __name__ == "__main__":
    main()

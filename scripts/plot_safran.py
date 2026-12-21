"""Create the price, return-path and standardized-distribution figures for Part I.

Dependencies: numpy, matplotlib, scipy. Run with Python 3.10+.
Outputs: vector PDFs and 300-dpi PNG previews in figures/.
"""

import csv
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import MaxNLocator
from scipy.stats import gaussian_kde, norm


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed"
FIGURES = ROOT / "figures"
DAILY = "#234E70"
WEEKLY = "#147D76"
GAUSSIAN = "#B15B22"
NEUTRAL = "#66717D"


def read_csv(filename):
    with (DATA / filename).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def get_series(rows, date_field, value_field):
    observations = [(date.fromisoformat(r[date_field]), float(r[value_field]))
                    for r in rows if r[value_field] != ""]
    dates, values = zip(*observations)
    values = np.asarray(values, dtype=float)
    if not np.all(np.isfinite(values)):
        raise ValueError(f"Non-finite values in {value_field}")
    return np.asarray(dates, dtype="datetime64[D]"), values


def save_figure(fig, stem):
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / f"{stem}.pdf", bbox_inches="tight")
    fig.savefig(FIGURES / f"{stem}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def style_time_axis(ax, start, end):
    ax.set_xlim(start, end)
    ax.xaxis.set_major_locator(mdates.YearLocator(4))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.xaxis.set_minor_locator(mdates.YearLocator(1))
    ax.grid(axis="y", color="#DCE2E7", linewidth=0.55)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))


def price_figure(daily):
    dates, prices = get_series(daily, "date", "P_t")
    _, log_prices = get_series(daily, "date", "p_t")

    fig, axes = plt.subplots(2, 1, figsize=(7.4, 4.9), sharex=True,
                             layout="constrained")
    panels = [
        (prices, r"(a) Adjusted closing price, $P_t$", r"$P_t$ (EUR)"),
        (log_prices, r"(b) Log-price, $p_t=\log(P_t)$", r"$p_t$"),
    ]
    for ax, (values, title, ylabel) in zip(axes, panels):
        ax.plot(dates, values, color=DAILY, linewidth=1.0)
        ax.set_title(title, loc="left")
        ax.set_ylabel(ylabel)
        style_time_axis(ax, dates[0], dates[-1])
    axes[0].set_ylim(bottom=0)
    axes[-1].set_xlabel("Year")
    save_figure(fig, "figure_1_prices")


def return_figure(daily_dates, daily_returns, weekly_dates, weekly_returns):
    fig, axes = plt.subplots(2, 1, figsize=(7.4, 4.9), sharex=True, sharey=True,
                             layout="constrained")
    panels = [
        (daily_dates, daily_returns, DAILY, r"(a) Daily log-returns, $r_t$", r"$r_t$"),
        (weekly_dates, weekly_returns, WEEKLY, r"(b) Weekly log-returns, $r(t,t+k)$", r"$r(t,t+k)$"),
    ]
    # A common return scale makes volatility at the two frequencies comparable.
    limit = 1.05 * max(np.max(np.abs(daily_returns)), np.max(np.abs(weekly_returns)))
    for ax, (dates, returns, color, title, ylabel) in zip(axes, panels):
        ax.axhline(0, color=NEUTRAL, linewidth=0.65, zorder=1)
        ax.plot(dates, returns, color=color, linewidth=0.65, alpha=0.90, zorder=2)
        ax.set_ylim(-limit, limit)
        ax.set_title(f"{title}  ($n={len(returns):,}$)", loc="left")
        ax.set_ylabel(ylabel)
        style_time_axis(ax, daily_dates[0], daily_dates[-1])
    axes[-1].set_xlabel("Year")
    save_figure(fig, "figure_2_returns")


def density_panel(ax, standardized, color, title, xlabel, limits):
    # The histogram is density-normalized, and the KDE uses Scott's bandwidth.
    bins = np.histogram_bin_edges(standardized, bins="fd")
    x = np.linspace(*limits, 1600)
    ax.hist(standardized, bins=bins, density=True, color=color, alpha=0.24,
            edgecolor="none", label="Histogram")
    ax.plot(x, gaussian_kde(standardized, bw_method="scott")(x), color=color,
            linewidth=1.5, label="Kernel density")
    ax.plot(x, norm.pdf(x), color=GAUSSIAN,
            linewidth=1.45, linestyle="--", label=r"$N(0,1)$")
    ax.set_xlim(x[0], x[-1])
    ax.set_ylim(bottom=0)
    ax.set_title(title, loc="left")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Density")
    ax.grid(axis="y", color="#DCE2E7", linewidth=0.5)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))


def qq_panel(ax, returns, color, title, xlim, ylim):
    # Standardize by the sample mean and sample SD to compare with N(0,1).
    standardized = np.sort((returns - np.mean(returns)) / np.std(returns, ddof=1))
    n = len(standardized)
    theoretical = norm.ppf((np.arange(1, n + 1) - 0.5) / n)
    ax.scatter(theoretical, standardized, s=5.0, color=color, alpha=0.66,
               edgecolors="none", label="Sample quantiles", zorder=3)
    ax.plot([-xlim, xlim], [-xlim, xlim], color=GAUSSIAN, linestyle="--",
            linewidth=1.2, label=r"Gaussian reference ($y=x$)", zorder=2)
    ax.set_xlim(-xlim, xlim)
    ax.set_ylim(*ylim)
    ax.set_title(title, loc="left")
    ax.set_xlabel("Theoretical normal quantiles")
    ax.set_ylabel("Standardized sample quantiles")
    ax.grid(color="#DCE2E7", linewidth=0.5, zorder=0)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))


def distribution_figure(daily_returns, weekly_returns):
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 6.25), layout="constrained")
    z_daily, z_weekly = [(r - np.mean(r)) / np.std(r, ddof=1)
                         for r in (daily_returns, weekly_returns)]
    z = np.concatenate([z_daily, z_weekly])
    limits = (z.min() - 0.25, z.max() + 0.25)
    density_panel(axes[0, 0], z_daily, DAILY, "(a) Daily distribution", r"$\widetilde r_t$", limits)
    density_panel(axes[0, 1], z_weekly, WEEKLY, "(b) Weekly distribution", r"$\widetilde r_t$", limits)
    ymax = max(ax.get_ylim()[1] for ax in axes[0])
    for ax in axes[0]:
        ax.set_ylim(0, ymax)
    # Use common axes for the standardized Q-Q plots to make departures
    # from the Gaussian benchmark visually comparable across frequencies.
    sizes = [len(daily_returns), len(weekly_returns)]
    xlim = 1.06 * norm.ppf(1 - 0.5 / max(sizes))
    ylim = (min(z.min(), -xlim) - 0.5, max(z.max(), xlim) + 0.5)
    qq_panel(axes[1, 0], daily_returns, DAILY, "(c) Daily Normal Q–Q plot", xlim, ylim)
    qq_panel(axes[1, 1], weekly_returns, WEEKLY, "(d) Weekly Normal Q–Q plot", xlim, ylim)
    axes[0, 0].legend(loc="upper left", fontsize=8, frameon=False)
    axes[1, 0].legend(loc="upper left", fontsize=8, frameon=False)
    save_figure(fig, "figure_6_distributions")


def set_style():
    plt.rcParams.update({
        "font.family": "DejaVu Serif",
        "mathtext.fontset": "stix",
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#737C84",
        "axes.linewidth": 0.65,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "pdf.fonttype": 42,
        "axes.axisbelow": True,
    })

def main():
    set_style()
    daily = read_csv("safran_daily.csv")
    weekly = read_csv("safran_weekly.csv")
    daily_dates, daily_returns = get_series(daily, "date", "r_t")
    weekly_dates, weekly_returns = get_series(weekly, "week_ending", "r_t_t_plus_k")
    if len(daily_returns) != 5528 or len(weekly_returns) != 1127:
        raise ValueError("Unexpected sample size; verify the data preparation first")

    price_figure(daily)
    return_figure(daily_dates, daily_returns, weekly_dates, weekly_returns)
    distribution_figure(daily_returns, weekly_returns)
    print(f"Created figures 1, 2 and 6 in PDF and PNG in {FIGURES}")


if __name__ == "__main__":
    main()

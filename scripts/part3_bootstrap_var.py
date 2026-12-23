"""Part III: fixed-design residual bootstrap interval for the one-step GARCH VaR.

Model: x_t = sigma_t z_t, sigma_t^2 = omega + alpha x_{t-1}^2 + beta sigma_{t-1}^2.
VaR_{n+1|n}(p) = -sigma_{n+1} F^{-1}(p), a positive number for a loss.

1. Fit by Gaussian QML; keep sigma_t, z_t = x_t/sigma_t and the VaR estimate.
2. Draw z*_t iid from the residuals; x*_t = sigma_t z*_t (volatility path fixed).
3. Re-estimate theta*, where sigma_t(theta) is a function of the OBSERVED returns
   and only the likelihood numerator uses x*_t; recompute the residual p-quantile.
4. VaR* = -sigma_{n+1}(theta*) xi*_p, again filtered from the observed returns.
5. Repeat B times; basic and reversed-tails intervals from the VaR* draws.

This is Algorithm 1-2 of Beutner, Heinemann and Smeekes (2024, J. Econometrics,
arXiv:1808.09125). Residuals are neither recentred nor rescaled (their Remark 3).
"""

import argparse
import importlib.metadata
import os
import tempfile
from pathlib import Path

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part3-matplotlib")
)
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.signal import lfilter

try:
    from .compare_part2_models import ROOT, sha256, write_json
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json

DATA = ROOT / "data" / "processed" / "safran_daily.csv"
OUTPUT = ROOT / "results" / "part3" / "bootstrap_var"
FIGURES = ROOT / "figures" / "part3"
LEVELS = (0.01, 0.05)  # VaR probabilities p
CONFIDENCE = (0.90, 0.95)  # nominal coverage of the intervals
PARAMETERS = ("omega", "alpha", "beta")
MAX_PERSISTENCE = 1 - 1e-6  # the model assumes alpha + beta < 1
BOUNDS = [(1e-8, None), (0.0, 1.0), (0.0, 1.0)]


def initial_variance(x):
    """Pre-sample x_0^2 = sigma_0^2: the same backcast as in Part II."""
    weights = 0.94 ** np.arange(min(75, len(x)))
    return float(weights @ x[: len(weights)] ** 2 / weights.sum())


def variance_path(theta, x2, start, gradient=False):
    """sigma_1^2, ..., sigma_{n+1}^2 as a function of theta, given observed x^2."""
    omega, alpha, beta = theta
    lagged = np.concatenate(([start], x2))
    drive = omega + alpha * lagged
    drive[0] += beta * start
    h = lfilter([1.0], [1.0, -beta], drive)
    if not gradient:
        return h
    h_lagged = np.concatenate(([start], h[:-1]))
    inputs = np.vstack((np.ones_like(lagged), lagged, h_lagged))
    return h, lfilter([1.0], [1.0, -beta], inputs, axis=1)


def objective(theta, y2, x2, start):
    """Mean of (log sigma_t^2(theta) + y_t^2/sigma_t^2(theta))/2, with gradient.

    y2 enters the numerator and x2 the variance recursion. They coincide for the
    original fit; in the bootstrap y2 = x*^2 while x2 stays at the observed data.
    """
    h, dh = variance_path(theta, x2, start, gradient=True)
    h, dh = h[:-1], dh[:, :-1]
    ratio = y2 / h
    return 0.5 * np.mean(np.log(h) + ratio), 0.5 * (dh @ ((1 - ratio) / h)) / len(h)


def fit_qml(y2, x2, start, starts):
    """Best converged Gaussian QML fit over the starting values, or None."""
    constraint = {
        "type": "ineq",
        "fun": lambda t: MAX_PERSISTENCE - t[1] - t[2],
        "jac": lambda t: np.array([0.0, -1.0, -1.0]),
    }
    best = None
    for guess in starts:
        fit = minimize(
            objective,
            guess,
            args=(y2, x2, start),
            jac=True,
            method="SLSQP",
            bounds=BOUNDS,
            constraints=constraint,
            options={"maxiter": 500, "ftol": 1e-12},
        )
        if (
            fit.success
            and np.isfinite(fit.x).all()
            and (best is None or fit.fun < best.fun)
        ):
            best = fit
    return None if best is None else best.x


def default_starts(x2):
    return [
        np.array([x2.mean() * (1 - a - b), a, b])
        for a, b in ((0.05, 0.90), (0.10, 0.80), (0.03, 0.96), (0.20, 0.50))
    ]


def empirical_quantile(z, levels=LEVELS):
    """inf{u: F_n(u) >= p}, an order statistic: the minimizer of the check loss."""
    return np.quantile(z, levels, method="inverted_cdf")


def estimate(x):
    """Two-step estimator: QML parameters, then residual quantiles and VaR."""
    x2, start = x**2, initial_variance(x)
    theta = fit_qml(x2, x2, start, default_starts(x2))
    if theta is None:
        raise RuntimeError("The original QML fit did not converge")
    sigma = np.sqrt(variance_path(theta, x2, start))
    z = x / sigma[:-1]
    xi = empirical_quantile(z)
    return {
        "theta": theta,
        "start": start,
        "sigma": sigma[:-1],
        "sigma_next": float(sigma[-1]),
        "z": z,
        "xi": xi,
        "var": -sigma[-1] * xi,
    }


def bootstrap_draw(rng, x2, est):
    """One replication of steps 2-4. Returns None if the re-estimation fails."""
    x_star = est["sigma"] * rng.choice(est["z"], size=len(x2), replace=True)
    y2 = x_star**2
    theta = fit_qml(y2, x2, est["start"], [est["theta"]])
    if theta is None:
        theta = fit_qml(y2, x2, est["start"], default_starts(x2))
    if theta is None:
        return None
    sigma = np.sqrt(variance_path(theta, x2, est["start"]))
    xi = empirical_quantile(x_star / sigma[:-1])
    return np.concatenate((theta, [sigma[-1]], xi, -sigma[-1] * xi))


def bootstrap(x, est, reps, seed):
    """Step 5. Failed replications are counted and left out, never replaced."""
    rng, x2 = np.random.default_rng(seed), x**2
    draws = [bootstrap_draw(rng, x2, est) for _ in range(reps)]
    columns = [
        *PARAMETERS,
        "sigma_next",
        *(f"xi_{p:g}" for p in LEVELS),
        *(f"var_{p:g}" for p in LEVELS),
    ]
    valid = [d for d in draws if d is not None]
    return pd.DataFrame(valid, columns=columns), reps - len(valid)


def intervals(estimate_, draws, confidence):
    """Basic: 2*estimate minus the opposite quantile. Reversed tails: the quantiles."""
    low, high = np.quantile(draws, [(1 - confidence) / 2, (1 + confidence) / 2])
    return {
        "basic": (2 * estimate_ - high, 2 * estimate_ - low),
        "reversed_tails": (low, high),
    }


def interval_table(est, draws, mean=0.0):
    """One row per VaR level, confidence level and interval type, in percent."""
    rows = []
    for j, p in enumerate(LEVELS):
        point, sample = est["var"][j] - mean, draws[f"var_{p:g}"] - mean
        for confidence in CONFIDENCE:
            for kind, (low, high) in intervals(point, sample, confidence).items():
                rows.append(
                    {
                        "p": p,
                        "confidence": confidence,
                        "interval": kind,
                        "var_pct": point,
                        "lower_pct": low,
                        "upper_pct": high,
                        "length_pct": high - low,
                        "bootstrap_mean_pct": sample.mean(),
                        "bootstrap_se_pct": sample.std(ddof=1),
                    }
                )
    return pd.DataFrame(rows)


def load_returns(sample="full", demean=False, path=DATA):
    """Daily log returns in percent. 'train' is the first floor(2n/3), as in Part II."""
    frame = pd.read_csv(path, float_precision="round_trip")[["date", "r_t"]]
    if not np.isnan(frame.r_t.iloc[0]) or frame.r_t.iloc[1:].isna().any():
        raise ValueError(
            "Only the initial price-baseline row may have a missing return"
        )
    if not frame.date.is_monotonic_increasing or not frame.date.is_unique:
        raise ValueError("Dates must be strictly increasing")
    frame = frame.iloc[1:].reset_index(drop=True)
    if sample == "train":
        frame = frame.iloc[: 2 * len(frame) // 3]
    x = 100 * frame.r_t.to_numpy()
    mean = float(x.mean()) if demean else 0.0
    return frame.date.iloc[0], frame.date.iloc[-1], x - mean, mean


def plot(table, draws, mean, path):
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
            "savefig.dpi": 220,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.9))
    for ax, p in zip(axes, LEVELS):
        ax.hist(
            draws[f"var_{p:g}"] - mean,
            bins=45,
            density=True,
            color=".82",
            edgecolor="white",
            linewidth=0.3,
        )
        rows = table[(table.p == p) & (table.confidence == 0.95)].set_index("interval")
        top = ax.get_ylim()[1]
        ax.axvline(
            rows.var_pct.iloc[0], color="black", linewidth=1, label="VaR estimate"
        )
        for kind, label, color, height in (
            ("reversed_tails", "95% reversed tails", "#245d92", 1.05),
            ("basic", "95% basic", "#ba401c", 1.13),
        ):
            ax.plot(
                rows.loc[kind, ["lower_pct", "upper_pct"]].astype(float),
                [height * top] * 2,
                color=color,
                linewidth=2,
                marker="|",
                markersize=8,
                label=label,
            )
        ax.set_ylim(0, 1.2 * top)
        ax.set_title(f"{100 * p:g}% VaR", loc="left", fontsize=9)
        ax.set_xlabel("One-step VaR (% log return)")
    axes[0].set_ylabel("Bootstrap density")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.tight_layout(pad=0.7, rect=(0, 0.08, 1, 1))
    for ext in ("pdf", "png"):
        kwargs = (
            {"metadata": {"CreationDate": None, "ModDate": None}}
            if ext == "pdf"
            else {}
        )
        fig.savefig(path.with_suffix(f".{ext}"), **kwargs)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reps", type=int, default=9999)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--sample", choices=("full", "train"), default="full")
    parser.add_argument(
        "--demean",
        action="store_true",
        help="subtract the sample mean first (held fixed)",
    )
    parser.add_argument("--results-dir", type=Path, default=OUTPUT)
    parser.add_argument("--figures-dir", type=Path, default=FIGURES)
    args = parser.parse_args()
    if args.reps < 2:
        parser.error("--reps must be at least 2")

    first, last, x, mean = load_returns(args.sample, args.demean)
    est = estimate(x)
    draws, failed = bootstrap(x, est, args.reps, args.seed)
    table = interval_table(est, draws, mean)

    args.results_dir.mkdir(parents=True, exist_ok=True)
    args.figures_dir.mkdir(parents=True, exist_ok=True)
    draws.to_csv(args.results_dir / "draws.csv", index=False, float_format="%.10g")
    table.to_csv(args.results_dir / "intervals.csv", index=False, float_format="%.10g")
    plot(table, draws, mean, args.figures_dir / "bootstrap_var")
    summary = {
        "assignment_part": "III",
        "design": "fixed-design residual bootstrap",
        "sample": args.sample,
        "first_return": first,
        "last_return": last,
        "n": len(x),
        "return_units": "percent log return",
        "subtracted_mean": mean,
        "parameters": dict(zip(PARAMETERS, est["theta"].tolist())),
        "persistence": float(est["theta"][1:].sum()),
        "initial_variance": est["start"],
        "sigma_next": est["sigma_next"],
        "residual_quantiles": {f"{p:g}": float(q) for p, q in zip(LEVELS, est["xi"])},
        "residual_mean": float(est["z"].mean()),
        "residual_second_moment": float(np.mean(est["z"] ** 2)),
        "residual_fourth_moment": float(np.mean(est["z"] ** 4)),
        "replications": args.reps,
        "failed_replications": failed,
        "seed": args.seed,
        "replications_at_persistence_bound": int(
            (draws.alpha + draws.beta > MAX_PERSISTENCE - 1e-5).sum()
        ),
        "replications_with_alpha_at_zero": int((draws.alpha < 1e-6).sum()),
        "input_sha256": sha256(DATA),
        "code_sha256": sha256(Path(__file__)),
        "packages": {
            name: importlib.metadata.version(name)
            for name in ("numpy", "pandas", "scipy", "matplotlib")
        },
        "reference": "Beutner, Heinemann and Smeekes (2024), Algorithms 1-2, https://arxiv.org/abs/1808.09125",
    }
    write_json(args.results_dir / "summary.json", summary)
    for key in (
        "first_return",
        "last_return",
        "n",
        "parameters",
        "persistence",
        "sigma_next",
        "residual_quantiles",
        "residual_second_moment",
        "failed_replications",
        "replications_at_persistence_bound",
    ):
        print(f"{key}: {summary[key]}")
    print(table.round(4).to_string(index=False))


if __name__ == "__main__":
    main()

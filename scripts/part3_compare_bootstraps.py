"""Part III: residual bootstraps for the VaR interval, on Safran and simulated data.

fixed      iid residuals, observed volatility path (the main method).
subsample  Spierdijk (2016, CSDA 100, Appendix C): l < n residuals drawn without
           replacement, returns rebuilt recursively, GARCH re-estimated on l returns.
tail       fixed design; residuals beyond the 2.5% order statistics in each tail
           are replaced by draws from a fitted Pareto tail, then rescaled to E z^2=1.
block      fixed design; circular blocks of about n^(1/3) consecutive residuals
           (Safran only: a check on dependence left in the residuals).

VaR* always filters the OBSERVED returns. Each method's VaR* is compared with the
true VaR of its own bootstrap world, which differs from the estimate only for 'tail'.
The subsample interval is centred on its first draw and needs no convergence rate.

  python scripts/part3_compare_bootstraps.py apply      Safran, 9,999 draws
  python scripts/part3_compare_bootstraps.py simulate   coverage experiment
"""

import argparse
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

try:
    from . import part3_bootstrap_var as core
except ImportError:
    import part3_bootstrap_var as core

OUTPUT = core.ROOT / "results" / "part3" / "comparison"
METHODS = ("fixed", "subsample", "tail")
SAFRAN_METHODS = (*METHODS, "block")
LEVELS = core.LEVELS
TAIL_FRACTION = 0.025
MIN_TAIL_INDEX = 2.1  # the model needs E z^2 < infinity
BATCH = 500
THETA0 = (0.048, 0.069, 0.921)  # rounded Safran estimates
# (degrees of freedom, Fernandez-Steel skewness); xi < 1 puts the heavier tail on losses.
INNOVATIONS = {"normal": (np.inf, 1.0), "t6": (6, 1.0), "t3": (3, 1.0),
               "loss_skew_t3": (3, 1 / 1.5), "strong_loss_skew_t3": (3, 1 / 5),
               "strong_gain_skew_t3": (3, 5.0)}  # the last is Spierdijk's Case 6


def pareto_tail_law(z, fraction=TAIL_FRACTION):
    """Empirical body with a Hill-estimated Pareto tail on each side."""
    s, n = np.sort(z), len(z)
    k = int(fraction * n)
    low, high = s[k], s[-k - 1]
    if not low < 0 < high:
        raise ValueError("Tail thresholds must have opposite signs")
    index = [max(MIN_TAIL_INDEX, 1 / np.mean(np.log(tail / u)))
             for tail, u in ((s[:k], low), (s[-k:], high))]
    body = s[k:n - k]
    second = (np.sum(body**2) + k * sum(u**2 * a / (a - 2) for u, a in zip((low, high), index))) / n
    return {"k": k, "n": n, "sorted": s, "body": body, "low": low, "high": high,
            "index": index, "scale": 1 / np.sqrt(second)}


def tail_quantile(law, p):
    """Lower-tail quantile of the fitted law."""
    share = law["k"] / law["n"]
    if p < share:
        value = law["low"] * (share / p) ** (1 / law["index"][0])
    else:
        value = core.empirical_quantile(law["sorted"], [p])[0]
    return float(law["scale"] * value)


def draw_tail(law, rng, shape):
    share, u = law["k"] / law["n"], rng.random(shape)
    z = rng.choice(law["body"], size=shape)
    for mask, threshold, a in ((u < share, law["low"], law["index"][0]),
                               (u >= 1 - share, law["high"], law["index"][1])):
        z[mask] = threshold * (1 - rng.random(mask.sum())) ** (-1 / a)
    return law["scale"] * z


def draw_blocks(z, rng, reps, length=None):
    n = len(z)
    length = length or round(n ** (1 / 3))
    starts = rng.integers(n, size=(-(-n // length), reps))
    rows = (starts[:, None, :] + np.arange(length)[None, :, None]).reshape(-1, reps)[:n]
    return z[rows % n]


def subsample_length(n):
    """Spierdijk's l_3 = (3.5 n^(1/2) + 2 n^(2/3))/2, used in the paper's application."""
    return round((3.5 * n ** (1 / 2) + 2 * n ** (2 / 3)) / 2)


def innovation_law(name):
    """Sampler and lower quantiles of a mean-zero, unit-variance innovation."""
    df, xi = INNOVATIONS[name]
    if np.isinf(df):
        return lambda rng, n: rng.standard_normal(n), stats.norm.ppf(LEVELS)
    unit = np.sqrt((df - 2) / df)
    m1 = 2 * unit * stats.t.pdf(0, df) * df / (df - 1)  # E|t| for the unit-variance t
    mean = m1 * (xi - 1 / xi)
    sd = np.sqrt(xi**2 + 1 / xi**2 - 1 - mean**2)
    mass = np.array(LEVELS) * (1 + xi**2)  # below 1: the quantile is on the negative branch
    raw = np.where(mass < 1, stats.t.ppf(np.minimum(mass, 1) / 2, df) / xi,
                   xi * stats.t.ppf((1 + np.maximum(mass - 1, 0) / xi**2) / 2, df))
    quantile = (unit * raw - mean) / sd

    def sample(rng, n):
        size = unit * np.abs(rng.standard_t(df, n))
        positive = rng.random(n) < xi**2 / (1 + xi**2)
        return (np.where(positive, xi * size, -size / xi) - mean) / sd

    return sample, quantile


def recursive_returns(z_star, theta, start):
    omega, alpha, beta = theta
    x, h = np.empty_like(z_star), np.full(z_star.shape[1], omega + (alpha + beta) * start)
    for t, z in enumerate(z_star):
        x[t] = np.sqrt(h) * z
        h = omega + alpha * x[t] ** 2 + beta * h
    return x


def bootstrap_var(method, x, est, reps, rng):
    """(valid reps x levels) VaR* draws, the bootstrap-world VaR and failures."""
    x2, z, theta, start = x**2, est["z"], est["theta"], est["start"]
    truth, law = est["var"], None
    if method == "tail":
        law = pareto_tail_law(z)
        truth = -est["sigma_next"] * np.array([tail_quantile(law, p) for p in LEVELS])
    draws, done = [], 0
    while done < reps:
        size = min(BATCH, reps - done)
        done += size
        shape = (len(x), size)
        starts = [theta]
        if method == "tail":
            z_star = draw_tail(law, rng, shape)
        elif method == "block":
            z_star = draw_blocks(z, rng, size)
        elif method == "subsample":
            length = subsample_length(len(z))
            z_star = np.column_stack([rng.choice(z, length, replace=False) for _ in range(size)])
            starts = [theta, *core.default_starts(x2)]
        else:
            z_star = rng.choice(z, size=shape)
        if method == "subsample":
            returns = recursive_returns(z_star, theta, start)
        else:
            returns = est["sigma"][:, None] * z_star
        for y in returns.T:
            y2 = y**2
            filter_x2 = y2 if method == "subsample" else x2
            fit = core.fit_qml(y2, filter_x2, start, starts)
            if fit is None:
                fit = core.fit_qml(y2, filter_x2, start, core.default_starts(filter_x2))
            if fit is None:
                continue
            h = core.variance_path(fit, filter_x2, start)
            sigma_next = np.sqrt(core.variance_path(fit, x2, start)[-1]) if method == "subsample" else np.sqrt(h[-1])
            draws.append(-sigma_next * core.empirical_quantile(y / np.sqrt(h[:-1])))
    return np.array(draws), truth, reps - len(draws)


def method_intervals(method, est, draws, truth, confidence=0.95):
    """Basic and reversed-tails intervals from VaR* - truth, around the estimate.

    Subsample: first draw minus the quantiles of VaR* - estimate (Spierdijk, C.1).
    """
    if method == "subsample":
        low, high = np.quantile(draws - est["var"], [(1 - confidence) / 2, (1 + confidence) / 2], axis=0)
        return [{"subsample": (draws[0, j] - high[j], draws[0, j] - low[j])} for j in range(len(LEVELS))]
    return [core.intervals(est["var"][j], est["var"][j] + draws[:, j] - truth[j], confidence)
            for j in range(len(LEVELS))]


def interval_score(low, high, truth, confidence=0.95):
    """Length plus a penalty for missing the truth; lower is better."""
    return high - low + 2 / (1 - confidence) * (max(low - truth, 0) + max(truth - high, 0))


def apply(reps, seed):
    _, _, x, _ = core.load_returns()
    est, rows = core.estimate(x), []
    for i, method in enumerate(SAFRAN_METHODS):
        draws, truth, failed = bootstrap_var(method, x, est, reps, np.random.default_rng([seed, i]))
        for j, (p, result) in enumerate(zip(LEVELS, method_intervals(method, est, draws, truth))):
            for kind, (low, high) in result.items():
                rows.append({"method": method, "p": p, "interval": kind, "var_pct": est["var"][j],
                             "lower_pct": low, "upper_pct": high, "length_pct": high - low,
                             "bootstrap_world_var_pct": truth[j], "bootstrap_se_pct": draws[:, j].std(ddof=1),
                             "failed": failed})
    law = pareto_tail_law(est["z"])
    print("tail indices (loss, gain):", np.round(law["index"], 3), "scale:", round(law["scale"], 4))
    return pd.DataFrame(rows)


def one_sample(task):
    """One simulated history: does each interval contain the true conditional VaR?"""
    name, n, reps, seed, i = task
    rng = np.random.default_rng([seed, list(INNOVATIONS).index(name), i])
    burn = 500
    sample, quantile = innovation_law(name)
    z = sample(rng, n + burn)
    omega, alpha, beta = THETA0
    x, h = np.empty(n + burn), omega / (1 - alpha - beta)
    for t in range(n + burn):
        x[t] = np.sqrt(h) * z[t]
        h = omega + alpha * x[t] ** 2 + beta * h
    true_var, x = -np.sqrt(h) * quantile, x[burn:]
    est, rows = core.estimate(x), []
    for method in METHODS:
        draws, truth, failed = bootstrap_var(method, x, est, reps, rng)
        for j, (p, result) in enumerate(zip(LEVELS, method_intervals(method, est, draws, truth))):
            for kind, (low, high) in result.items():
                rows.append({"innovation": name, "sample": i, "method": method, "p": p, "interval": kind,
                             "covered": low <= true_var[j] <= high, "true_below": true_var[j] < low,
                             "true_above": true_var[j] > high, "relative_length": (high - low) / true_var[j],
                             "relative_score": interval_score(low, high, true_var[j]) / true_var[j],
                             "failed": failed})
    return rows


def simulate(samples, reps, n, seed, workers):
    tasks = [(name, n, reps, seed, i) for i in range(samples) for name in INNOVATIONS]
    with ProcessPoolExecutor(workers) as pool:
        rows = [row for result in pool.map(one_sample, tasks) for row in result]
    return pd.DataFrame(rows)


def coverage_table(raw):
    keys = ["innovation", "p", "method", "interval"]
    table = raw.groupby(keys, sort=False).agg(
        samples=("covered", "size"), coverage=("covered", "mean"), true_below=("true_below", "mean"),
        true_above=("true_above", "mean"), mean_relative_length=("relative_length", "mean"),
        median_relative_length=("relative_length", "median"), mean_relative_score=("relative_score", "mean"),
        failed=("failed", "sum")).reset_index()
    table["coverage_mc_se"] = np.sqrt(table.coverage * (1 - table.coverage) / table.samples)
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("apply", "simulate"))
    parser.add_argument("--reps", type=int)
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--n", type=int, default=5528)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--results-dir", type=core.Path, default=OUTPUT)
    args = parser.parse_args()
    args.results_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "apply":
        table = apply(args.reps or 9999, args.seed)
        table.to_csv(args.results_dir / "safran_intervals.csv", index=False, float_format="%.10g")
    else:
        raw = simulate(args.samples, args.reps or 399, args.n, args.seed, args.workers)
        table = coverage_table(raw)
        raw.to_csv(args.results_dir / "coverage_samples.csv.gz", index=False, float_format="%.6g")
        table.to_csv(args.results_dir / "coverage.csv", index=False, float_format="%.10g")
    core.write_json(args.results_dir / f"{args.mode}_settings.json", {
        "mode": args.mode, "reps": args.reps or (9999 if args.mode == "apply" else 399), "seed": args.seed,
        **({} if args.mode == "apply" else {"samples": args.samples, "n": args.n, "theta0": THETA0}),
        "tail_fraction": TAIL_FRACTION, "block_length": "round(n^(1/3))",
        "subsample_length": subsample_length(args.n), "innovations": {k: [str(v[0]), v[1]] for k, v in INNOVATIONS.items()}, "confidence": 0.95,
        "code_sha256": core.sha256(core.Path(__file__)), "core_sha256": core.sha256(core.Path(core.__file__))})
    print(table.round(4).to_string(index=False))


if __name__ == "__main__":
    main()

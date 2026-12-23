"""Part III: numbers quoted in the text that the other two scripts do not save.

residuals  leverage correlation with its robust t-statistic, and Hill estimates
           at the 1%, 2.5% and 5% tail fractions.
bias       why reversed tails fail when gains have a much heavier tail: the error
           of the VaR estimate and the extra shift added by the bootstrap. Uses the
           seeds of part3_compare_bootstraps.py simulate, so the fixed-design
           coverage must equal the one in coverage.csv.

  python scripts/part3_text_checks.py      writes results/part3/text_checks.json
"""

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

try:
    from . import part3_bootstrap_var as core
    from . import part3_compare_bootstraps as compare
except ImportError:
    import part3_bootstrap_var as core
    import part3_compare_bootstraps as compare

OUTPUT = core.ROOT / "results" / "part3" / "text_checks.json"
LAW, SAMPLES, REPS, N, BURN, SEED = "strong_gain_skew_t3", 400, 199, 5528, 500, 20261222


def hill(values, fraction):
    """Hill index of the upper tail, with an approximate 95% interval."""
    s = np.sort(values)[::-1]
    k = int(fraction * len(s))
    index = 1 / np.mean(np.log(s[:k] / s[k]))
    half = 1.96 * index / np.sqrt(k)
    return {"k": k, "index": index, "lower": index - half, "upper": index + half}


def residual_checks():
    _, _, x, _ = core.load_returns()
    z = core.estimate(x)["z"]
    a, b = z[:-1], z[1:] ** 2
    score = (a - a.mean()) * (b - b.mean())
    return {
        "leverage_correlation": np.corrcoef(a, b)[0, 1],
        "leverage_robust_t": np.sqrt(len(score)) * score.mean() / score.std(),
        "hill": {side: {str(f): hill(sign * z, f) for f in (0.01, 0.025, 0.05)}
                 for side, sign in (("losses", -1), ("gains", 1))},
    }


def one_sample(i):
    """Same history and draws as compare.one_sample, whose first method is 'fixed'."""
    rng = np.random.default_rng([SEED, list(compare.INNOVATIONS).index(LAW), i])
    sample, quantile = compare.innovation_law(LAW)
    z = sample(rng, N + BURN)
    omega, alpha, beta = compare.THETA0
    x, h = np.empty(N + BURN), omega / (1 - alpha - beta)
    for t in range(N + BURN):
        x[t] = np.sqrt(h) * z[t]
        h = omega + alpha * x[t] ** 2 + beta * h
    true_var = -np.sqrt(h) * quantile[0]
    x = x[BURN:]
    est = core.estimate(x)
    draws = compare.bootstrap_var("fixed", x, est, REPS, rng)[0][:, 0]
    result = core.intervals(est["var"][0], draws, 0.95)
    return [est["var"][0] / true_var - 1, draws.mean() / est["var"][0] - 1,
            *(low <= true_var <= high for low, high in result.values())]


def main():
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        rows = np.array(list(pool.map(one_sample, range(SAMPLES), chunksize=5)))
    result = {
        "residuals": residual_checks(),
        "bias_1pct_var": {
            "innovation": LAW, "samples": SAMPLES, "reps": REPS, "seed": SEED,
            "median_estimation_error": np.median(rows[:, 0]),
            "median_bootstrap_shift": np.median(rows[:, 1]),
            "coverage_basic": rows[:, 2].mean(),
            "coverage_reversed_tails": rows[:, 3].mean(),
        },
    }
    core.write_json(OUTPUT, result)
    print(OUTPUT.read_text())


if __name__ == "__main__":
    main()

"""One-step VaR from saved forecasts and fixed, training-only quantiles.

No refitting, rolling quantiles, random resampling or original-data access.
Loss VaR = -lower-tail return quantile; violations use strict r < quantile.
"""

import importlib.metadata
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from arch.univariate.base import ARCHModel
from scipy import special, stats

try:
    from .compare_part2_models import ROOT, sha256, write_json
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json

OUTPUT = ROOT / "results" / "part2" / "var"
FIGURES = ROOT / "figures" / "part2" / "var"
FORECASTS = ROOT / "results" / "part2" / "forecasts"
LEVELS = (.01, .05)
METHODS = ("Student-t", "FHS")
INPUTS = [
    "results/part2/weekly_ar_comparison/selection.json",
    "results/part2/final_comparison/daily/student_fitted_paths.csv",
    "results/part2/weekly_ar_comparison/ar_fitted_paths.csv",
    "results/part2/forecasts/manifest.json",
    *[f"results/part2/forecasts/{f}_{suffix}.csv" for f in ("daily", "weekly")
      for suffix in ("forecasts", "updated_filter")],
]
REFERENCES = {
    "arch parametric and filtered historical VaR": "https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_forecasting.html#value-at-risk-forecasting",
    "Kupiec (1995), FEDS 95-24": "https://fraser.stlouisfed.org/files/docs/publications/bog_feds/feds_1995-024.pdf",
    "Christoffersen (1998), sections 3.1-3.3": "https://users.ssc.wisc.edu/~behansen/718/Christoffersen1998.pdf",
}


def fixed_quantiles(training_z, nu, levels=LEVELS):
    """The FHS sample is the saved training z, without recentring/rescaling."""
    z = np.asarray(training_z, dtype=float)
    if z.ndim != 1 or len(z) < 2 or not np.isfinite(z).all() or nu <= 2:
        raise ValueError("Finite training residuals and Student nu>2 required")
    rows = []
    for alpha in levels:
        if not 0 < alpha < .5:
            raise ValueError("Expected a lower-tail probability in (0,.5)")
        quantiles = {"Student-t": float(stats.t.ppf(alpha, nu)*np.sqrt((nu-2)/nu)),
                     "FHS": float(np.quantile(z, alpha, method="linear"))}
        for method, q in quantiles.items():
            rows.append({"method": method, "alpha": alpha, "innovation_quantile": q,
                         "n_training_residuals": len(z), "fitted_nu": nu,
                         "training_residuals_below_quantile": int((z < q).sum()),
                         "quantile_method": "linear order-statistic interpolation" if method == "FHS" else "unit-variance Student-t inverse CDF"})
    return pd.DataFrame(rows)


def make_var_forecasts(saved, quantiles):
    """Apply fixed quantiles to target-aligned one-step mean/variance forecasts."""
    if not (np.isfinite(saved[["return", "conditional_mean", "h_t"]]).all().all() and (saved.h_t > 0).all()):
        raise ValueError("Finite returns/means and positive forecast variances required")
    if not (saved.origin < saved.target).all():
        raise ValueError("Every forecast must precede its target")
    tables = []
    for q in quantiles.itertuples(index=False):
        table = saved.copy()
        table["method"], table["alpha"] = q.method, q.alpha
        table["innovation_quantile"] = q.innovation_quantile
        table["return_quantile"] = table.conditional_mean + np.sqrt(table.h_t)*q.innovation_quantile
        table["VaR_loss_decimal"] = -table.return_quantile
        table["exceedance"] = table["return"] < table.return_quantile
        tables.append(table)
    return pd.concat(tables, ignore_index=True)


def bernoulli_loglik(successes, trials, probability):
    """Continuous 0*log(0)=0 convention, including boundary MLEs."""
    return float(special.xlogy(successes, probability) + special.xlog1py(trials-successes, -probability))


def likelihood_ratio(log_alternative, log_null):
    lr = 2*(log_alternative-log_null)
    if not np.isfinite(lr) or lr < -1e-10:
        raise ValueError("Invalid likelihood ratio")
    return float(max(0., lr))


def coverage_backtests(exceedances, alpha):
    """Full-N Kupiec; IND/CC use transitions conditional on the first hit.

    Thus LR_CC = LR_UC_transition + LR_IND, not full-N LR_UC + LR_IND.
    Missing predecessor states or degenerate destinations make IND/CC NC.
    Zero individual transition cells remain computable, but are flagged.
    """
    raw = np.asarray(exceedances)
    if raw.ndim != 1 or len(raw) == 0 or not np.isin(raw, [0, 1]).all() or not 0 < alpha < 1:
        raise ValueError("Nonempty ordered binary hits and alpha in (0,1) required")
    hits = raw.astype(int)
    n, x = len(hits), int(hits.sum())
    ll_null = bernoulli_loglik(x, n, alpha)
    ll_iid = bernoulli_loglik(x, n, x/n)
    lr_uc = likelihood_ratio(ll_iid, ll_null)
    counts = np.bincount(2*hits[:-1]+hits[1:], minlength=4).reshape(2, 2)
    n00, n01, n10, n11 = map(int, counts.ravel())
    row_n = counts.sum(axis=1)
    t = n-1
    result = {"n_forecasts": n, "expected_exceedances": n*alpha, "observed_exceedances": x,
        "exceedance_rate": x/n, "LR_UC": lr_uc, "p_UC": float(stats.chi2.sf(lr_uc, 1)), "UC_status": "ok",
        "loglik_null_full": ll_null, "loglik_iid_full": ll_iid,
        "n00": n00, "n01": n01, "n10": n10, "n11": n11, "n_transitions": t,
        "LR_UC_transition": np.nan, "LR_IND": np.nan, "p_IND": np.nan,
        "LR_CC": np.nan, "p_CC": np.nan, "pi01": np.nan, "pi11": np.nan, "pi_iid_transition": np.nan,
        "loglik_null_transition": np.nan, "loglik_iid_transition": np.nan, "loglik_markov": np.nan,
        "IND_status": "not_computable", "CC_status": "not_computable", "noncomputable_reason": "",
        "sparse_exceedances": bool(min(n*alpha, n*(1-alpha), x, n-x) < 5),
        "sparse_observed_transitions": bool((counts < 5).any()), "sparse_expected_transitions": True,
        "boundary_transition_MLE": False}
    if t == 0:
        reason = "Fewer than two forecasts: no transitions"
    elif (row_n == 0).any():
        reason = "A predecessor state is absent: its transition probability is unidentified"
    elif len(np.unique(hits[1:])) < 2:
        reason = "No variation in transition destinations: degenerate independence reference"
    else:
        reason = ""
    if reason:
        result["noncomputable_reason"] = reason
    else:
        pi01, pi11 = n01/row_n[0], n11/row_n[1]
        pi = (n01+n11)/t
        ll_markov = bernoulli_loglik(n01, row_n[0], pi01)+bernoulli_loglik(n11, row_n[1], pi11)
        ll_trans_iid = bernoulli_loglik(n01+n11, t, pi)
        ll_trans_null = bernoulli_loglik(n01+n11, t, alpha)
        lr_ind = likelihood_ratio(ll_markov, ll_trans_iid)
        lr_cc = likelihood_ratio(ll_markov, ll_trans_null)
        expected = row_n[:, None]*np.array([1-pi, pi])
        result.update(LR_UC_transition=likelihood_ratio(ll_trans_iid, ll_trans_null),
            LR_IND=lr_ind, p_IND=float(stats.chi2.sf(lr_ind, 1)), LR_CC=lr_cc, p_CC=float(stats.chi2.sf(lr_cc, 2)),
            pi01=float(pi01), pi11=float(pi11), pi_iid_transition=float(pi),
            loglik_null_transition=ll_trans_null, loglik_iid_transition=ll_trans_iid, loglik_markov=ll_markov,
            IND_status="ok", CC_status="ok", sparse_expected_transitions=bool((expected < 5).any()),
            boundary_transition_MLE=bool(pi01 in (0, 1) or pi11 in (0, 1)))
        np.testing.assert_allclose(lr_cc, result["LR_UC_transition"]+lr_ind, rtol=0, atol=1e-10)
    for test in ("UC", "IND", "CC"):
        p = result[f"p_{test}"]
        result[f"reject_{test}_5pct"] = bool(p < .05) if np.isfinite(p) else None
    return result


def load_saved_inputs():
    selection = json.loads((ROOT/INPUTS[0]).read_text())
    manifest = json.loads((FORECASTS/"manifest.json").read_text())
    training = {"daily": pd.read_csv(ROOT/INPUTS[1], float_precision="round_trip", parse_dates=["date"]),
                "weekly": pd.read_csv(ROOT/INPUTS[2], float_precision="round_trip", parse_dates=["date"])}
    training["daily"] = training["daily"][training["daily"].model == "GJR-t"].reset_index(drop=True)
    saved = {}
    for f in ("daily", "weekly"):
        p = selection[f]["parameters_decimal"]
        assert p == manifest["parameters_decimal_fixed"][f]
        check = manifest["sample_checks"][f]
        train = training[f]
        assert len(train) == check["n_train"]
        assert str(train.date.max().date()) == check["training_cutoff"]
        np.testing.assert_allclose(train.z_t, train.epsilon_t/np.sqrt(train.h_t), rtol=1e-12, atol=1e-14)
        np.testing.assert_allclose(train.epsilon_t, train["return"]-train.conditional_mean, rtol=0, atol=1e-15)
        filt = pd.read_csv(FORECASTS/f"{f}_updated_filter.csv", float_precision="round_trip", parse_dates=["date"])
        if f == "daily":
            frame = pd.read_csv(FORECASTS/"daily_forecasts.csv", float_precision="round_trip", parse_dates=["origin", "target_1"])
            frame = frame.rename(columns={"target_1": "target", "realized_return_1": "return", "mean_forecast": "conditional_mean", "h_1": "h_t"})
            frame = frame[["origin", "target", "return", "conditional_mean", "h_t"]]
        else:
            frame = pd.read_csv(FORECASTS/"weekly_forecasts.csv", float_precision="round_trip", parse_dates=["origin", "actual_end", "week_ending"])
            frame = frame.rename(columns={"actual_end": "target", "weekly_return": "return", "weekly_mean_forecast": "conditional_mean", "weekly_h_1": "h_t"})
            # ALL 376 weekly one-step targets; the cross-frequency flag is irrelevant to VaR.
            frame = frame[["origin", "target", "week_ending", "return", "conditional_mean", "h_t"]]
        assert len(frame) == len(filt) == check["n_oos"]
        np.testing.assert_array_equal(frame.target, filt.date)
        np.testing.assert_allclose(frame[["return", "conditional_mean", "h_t"]], filt[["return", "conditional_mean", "h_t"]], rtol=0, atol=1e-16)
        assert frame.target.is_unique and frame.target.is_monotonic_increasing
        assert frame.origin.min() >= train.date.max()
        frame["frequency"], frame["model"] = f, selection[f]["model"]
        saved[f] = frame
    return selection, training, saved


def plot_var(frequency, forecasts):
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "savefig.dpi": 220})
    fig, axes = plt.subplots(2, 1, figsize=(7.1, 5.8), sharex=True, sharey=True)
    for ax, alpha in zip(axes, LEVELS):
        sample = forecasts[(forecasts.alpha == alpha) & (forecasts.method == "Student-t")]
        ax.plot(sample.target, sample["return"], color=".65", linewidth=.5, label="Realized return")
        for method, color, style, marker in [("Student-t", "#ba401c", "-", "o"), ("FHS", "#245d92", "--", "x")]:
            v = forecasts[(forecasts.alpha == alpha) & (forecasts.method == method)]
            ax.plot(v.target, v.return_quantile, color=color, linestyle=style, linewidth=1.0, label=method)
            hit = v[v.exceedance]
            marker_style = {"facecolors": "none", "edgecolors": color} if marker == "o" else {"color": color}
            ax.scatter(hit.target, hit["return"], s=(18 if marker == "o" else 12) * 1.4**2, marker=marker,
                       linewidths=.7, label=f"{method} breach", zorder=4, **marker_style)
        ax.axhline(0, color=".6", linewidth=.4)
        ax.set_title(f"{frequency.capitalize()}: {100*alpha:g}% lower-tail threshold", loc="left", fontsize=9)
        ax.set_ylabel("Decimal return")
        ax.grid(alpha=.12)
    axes[0].legend(loc="upper right", ncol=3, fontsize=6.9 * 1.25, frameon=False)
    axes[-1].set_xlabel("Target trading date")
    fig.tight_layout(pad=.7)
    for ext in ("pdf", "png"):
        kwargs = {"metadata": {"CreationDate": None, "ModDate": None}} if ext == "pdf" else {}
        fig.savefig(FIGURES/f"{frequency}_var.{ext}", bbox_inches="tight", **kwargs)
    plt.close(fig)


def output_guard():
    state = {"active": True}
    def audit(event, args):
        if event != "open" or not state["active"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if ROOT/"data" in p.parents:
            raise RuntimeError("Original-data access prohibited: reuse saved forecasts")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ROOT in p.parents and not (OUTPUT in p.parents or FIGURES in p.parents):
            raise RuntimeError("Only dedicated Part II VaR outputs may be written")
    sys.addaudithook(audit)
    return state


def main():
    state = output_guard()
    try:
        with patch.object(ARCHModel, "fit", side_effect=RuntimeError("No estimation")) as fit, \
             patch("scipy.optimize.minimize", side_effect=RuntimeError("No optimization")) as opt, \
             patch.object(ARCHModel, "simulate", side_effect=RuntimeError("No simulation")) as sim:
            fingerprints = {p: sha256(ROOT/p) for p in INPUTS}
            selection, training, saved = load_saved_inputs()
            OUTPUT.mkdir(parents=True, exist_ok=True)
            FIGURES.mkdir(parents=True, exist_ok=True)
            quantile_tables, results = [], []
            for f in ("daily", "weekly"):
                quantiles = fixed_quantiles(training[f].z_t, selection[f]["parameters_decimal"]["nu"])
                quantiles["frequency"] = f
                quantiles["train_start"] = training[f].date.min()
                quantiles["train_end"] = training[f].date.max()
                forecasts = make_var_forecasts(saved[f], quantiles)
                for (method, alpha), v in forecasts.groupby(["method", "alpha"], sort=False):
                    result = {"frequency": f, "model": selection[f]["model"], "method": method, "alpha": alpha,
                              **coverage_backtests(v.exceedance.to_numpy(), alpha)}
                    results.append(result)
                out = OUTPUT/f
                out.mkdir(parents=True, exist_ok=True)
                forecasts.to_csv(out/"forecasts.csv", index=False, float_format="%.17g", date_format="%Y-%m-%d")
                quantile_tables.append(quantiles)
                plot_var(f, forecasts)
            table = pd.DataFrame(results)
            table.to_csv(OUTPUT/"backtests.csv", index=False, float_format="%.17g")
            pd.concat(quantile_tables, ignore_index=True).to_csv(OUTPUT/"fixed_quantiles.csv", index=False,
                float_format="%.17g", date_format="%Y-%m-%d")
            assert fit.call_count == opt.call_count == sim.call_count == 0
            for path, digest in fingerprints.items():
                assert sha256(ROOT/path) == digest, path
            write_json(OUTPUT/"manifest.json", {"assignment_part": "II", "forecast_horizon": 1,
                "models": {f: selection[f]["model"] for f in saved},
                "parameters_decimal_fixed": {f: selection[f]["parameters_decimal"] for f in saved},
                "input_sha256": fingerprints, "code_sha256": sha256(Path(__file__)),
                "packages": {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "scipy", "arch", "matplotlib")},
                "n_oos": {f: len(saved[f]) for f in saved}, "levels": LEVELS,
                "quantile_update": "none; fixed at each frequency's training cutoff",
                "FHS": "Linear empirical quantiles of saved selected training z; no recentering, rescaling or resampling",
                "VaR_convention": "loss VaR=-(forecast_mean+sqrt(forecast_variance)*innovation_quantile); no clipping",
                "exceedance": "strict realized return < forecast lower-tail return quantile",
                "Kupiec_UC": "all N binary hits, chi-square(1) asymptotic reference",
                "Christoffersen_IND_CC": "conditional on first hit; N-1 transitions; chi-square(1)/chi-square(2)",
                "CC_decomposition": "LR_CC=LR_UC_transition+LR_IND; full-N Kupiec statistic is reported separately",
                "noncomputable_policy": "IND/CC are NC if no transitions, a predecessor state is absent or transition destinations have no variation; zero individual cells otherwise allowed and flagged",
                "sparse_policy": "expected/observed hit or non-hit count<5; observed or fitted-iid expected transition cell<5. These are reporting heuristics, not calibration guarantees",
                "optimization_calls": fit.call_count+opt.call_count, "simulation_calls": sim.call_count,
                "model_selection_changed": False, "original_data_opened": False,
                "references": REFERENCES})
            print(table[["frequency", "method", "alpha", "n_forecasts", "expected_exceedances", "observed_exceedances",
                         "exceedance_rate", "p_UC", "p_IND", "p_CC", "sparse_exceedances", "boundary_transition_MLE"]].to_string(index=False), flush=True)
    finally:
        state["active"] = False


if __name__ == "__main__":
    main()

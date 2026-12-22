"""Fixed-parameter, genuinely out-of-sample forecasts for the selected models.

No estimation, simulation or model selection. All variances use decimal returns.
Daily h.5 forecasts one session five trading observations ahead, not a five-day
sum. Weekly comparisons sum h.1,...,h.k from ONE preceding-close origin.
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

try:
    from .compare_part2_models import ROOT, sha256, write_json
    from .part2_volatility_models import recursive_path
    from .part2_weekly_ar_gjr import ar_path
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json
    from part2_volatility_models import recursive_path
    from part2_weekly_ar_gjr import ar_path

OUTPUT = ROOT / "results" / "part2" / "forecasts"
FIGURES = ROOT / "figures" / "part2" / "forecasts"
SOURCE_PATHS = [
    "data/processed/safran_daily.csv", "data/processed/safran_weekly.csv",
    "results/part2/sample_split.csv", "results/part2/weekly_ar_comparison/selection.json",
    "results/part2/final_comparison/selection.json",
    "results/part2/final_comparison/daily/student_fitted_paths.csv",
    "results/part2/weekly_ar_comparison/ar_fitted_paths.csv",
    "results/part2/daily/model_summary.json", "results/part2/weekly/model_summary.json",
    "scripts/part2_volatility_models.py", "scripts/part2_weekly_ar_gjr.py",
    "scripts/compare_part2_models.py",
]
REFERENCES = {
    "arch analytic forecasting, origin alignment and variance versus residual variance":
        "https://arch.readthedocs.io/en/stable/univariate/forecasting.html",
    "Patton (2011), proxy-dependent volatility forecast evaluation":
        "https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf",
}


def one_step_variance(parameters, epsilon, variance):
    p = parameters
    return p["omega"] + (p["alpha[1]"] + p["gamma[1]"]*(epsilon < 0))*epsilon**2 + p["beta[1]"]*variance


def variance_horizons(parameters, epsilon, variance, horizon=5):
    """E_origin h_(origin+j); future Student shocks are symmetric/unit variance."""
    p = parameters
    rho = p["alpha[1]"] + p["gamma[1]"]/2 + p["beta[1]"]
    forecasts = np.empty(horizon)
    forecasts[0] = one_step_variance(p, epsilon, variance)
    for j in range(1, horizon):
        forecasts[j] = p["omega"] + rho*forecasts[j-1]
    if not (np.isfinite(forecasts).all() and (forecasts > 0).all()):
        raise RuntimeError("Invalid conditional variance forecast")
    return forecasts


def extend_filter(training, returns, dates, parameters):
    """Forecast before observing each target, then update its innovation/state."""
    p = parameters
    previous_return = float(training.iloc[-1]["return"])
    epsilon, variance = (float(training.iloc[-1][v]) for v in ("epsilon_t", "h_t"))
    rows = []
    for date, realized in zip(dates, returns):
        h = one_step_variance(p, epsilon, variance)
        mean = p["c"] + p["phi"]*previous_return if "phi" in p else p["mu"]
        epsilon = realized - mean
        rows.append({"date": date, "return": realized, "conditional_mean": mean,
                     "epsilon_t": epsilon, "h_t": h})
        previous_return, variance = realized, h
    result = pd.DataFrame(rows)
    if not (np.isfinite(result.h_t).all() and (result.h_t > 0).all()):
        raise RuntimeError("Invalid updated conditional variance")
    return pd.concat([training.tail(1)[list(result)], result], ignore_index=True)


def losses(realized, forecast):
    """MSE and QLIKE without target-only constants; no floors or zero deletion."""
    y, f = np.asarray(realized), np.asarray(forecast)
    if not (np.isfinite(y).all() and np.isfinite(f).all() and (y >= 0).all() and (f > 0).all()):
        raise ValueError("Losses require finite nonnegative proxies and positive forecasts")
    return (y-f)**2, np.log(f)+y/f


def interval_positions(daily, origin, end, expected_k):
    """Actual observed sessions, excluding origin and including final close."""
    dates = daily.date
    left, right = dates.searchsorted(origin, side="right"), dates.searchsorted(end, side="right")
    if origin not in set(dates) or right-left != expected_k or right == 0 or dates.iloc[right-1] != end:
        raise ValueError("Weekly interval does not match the observed trading sessions")
    return left, right


def daily_forecasts(states, parameters):
    rows = []
    for i in range(len(states)-1):
        origin, target = states.iloc[i], states.iloc[i+1]
        forecast = variance_horizons(parameters, origin.epsilon_t, origin.h_t)
        row = {"origin": origin.date, "target_1": target.date,
               "realized_return_1": target["return"], "proxy_1": target["return"]**2,
               "mean_forecast": parameters["mu"]}
        row.update({f"h_{j+1}": value for j, value in enumerate(forecast)})
        complete = i+5 < len(states)
        row.update(target_5=states.iloc[i+5].date if complete else pd.NaT,
                   realized_return_5=states.iloc[i+5]["return"] if complete else np.nan,
                   proxy_5=states.iloc[i+5]["return"]**2 if complete else np.nan,
                   target_5_observed=complete)
        rows.append(row)
    result = pd.DataFrame(rows)
    for j in (1, 5):
        mask = result[f"proxy_{j}"].notna()
        mse, qlike = losses(result.loc[mask, f"proxy_{j}"], result.loc[mask, f"h_{j}"])
        result.loc[mask, f"squared_error_{j}"] = mse
        result.loc[mask, f"qlike_{j}"] = qlike
    return result


def weekly_forecasts(daily, weekly, states, daily_states, daily_parameters, n_train):
    """Retain all weekly holdouts, explicitly flagging the unmatched first week."""
    indexed = daily_states.set_index("date")
    cutoff = daily_states.iloc[0].date
    rows = []
    for i, week in enumerate(weekly.iloc[n_train:].itertuples(index=False)):
        start, end = interval_positions(daily, week.date_t, week.date_t_plus_k, week.k)
        r = daily.iloc[start:end].r_t.to_numpy()
        if not np.isclose(r.sum(), week.r_t_t_plus_k, rtol=0, atol=1e-13):
            raise RuntimeError("Daily returns do not reproduce the weekly return")
        target = states.iloc[i+1]
        common = week.date_t >= cutoff
        row = {"week_ending": week.week_ending, "origin": week.date_t,
               "actual_end": week.date_t_plus_k, "k": week.k, "observed_daily_count": len(r),
               "weekly_return": week.r_t_t_plus_k, "sum_daily_returns": r.sum(),
               "realized_variance": float(r@r), "weekly_mean_forecast": target.conditional_mean,
               "weekly_h_1": target.h_t, "weekly_epsilon": target.epsilon_t,
               "common_evaluation": common,
               "exclusion_reason": "" if common else "origin precedes daily training cutoff",
               "daily_aggregated_variance": np.nan}
        row.update({f"daily_h_{j}": np.nan for j in range(1, 6)})
        if common:
            state = indexed.loc[week.date_t]
            path = variance_horizons(daily_parameters, state.epsilon_t, state.h_t, week.k)
            row["daily_aggregated_variance"] = path.sum()
            row.update({f"daily_h_{j+1}": value for j, value in enumerate(path)})
        rows.append(row)
    result = pd.DataFrame(rows)
    common = result.common_evaluation
    for model, column in [("daily", "daily_aggregated_variance"), ("weekly", "weekly_h_1")]:
        mse, qlike = losses(result.loc[common, "realized_variance"], result.loc[common, column])
        result.loc[common, f"{model}_squared_error"] = mse
        result.loc[common, f"{model}_qlike"] = qlike
    return result


def comparison_table(daily, weekly):
    rows = []
    for j in (1, 5):
        v = daily[daily[f"proxy_{j}"].notna()]
        rows.append({"forecast": f"Daily GJR-t, h.{j}", "target": "daily squared return",
                     "n": len(v), "first_target": v[f"target_{j}"].min(),
                     "last_target": v[f"target_{j}"].max(),
                     "MSE": v[f"squared_error_{j}"].mean(), "QLIKE": v[f"qlike_{j}"].mean()})
    v = weekly[weekly.common_evaluation]
    for model, name in [("daily", "Daily GJR-t, sum h.1:h.k"), ("weekly", "Weekly AR(1)-GJR-t, h.1")]:
        rows.append({"forecast": name, "target": "weekly sum of daily squared returns",
                     "n": len(v), "first_target": v.week_ending.min(), "last_target": v.week_ending.max(),
                     "MSE": v[f"{model}_squared_error"].mean(), "QLIKE": v[f"{model}_qlike"].mean()})
    return pd.DataFrame(rows)


def plot_forecasts(daily, weekly):
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "savefig.dpi": 220})
    fig, axes = plt.subplots(2, 1, figsize=(7.1, 4.1), sharex=True, sharey=True)
    for ax, horizon in zip(axes, (1, 5)):
        v = daily[daily[f"proxy_{horizon}"].notna()]
        ax.plot(v[f"target_{horizon}"], v[f"proxy_{horizon}"], color=".65", linewidth=.55, label=r"Realized $r_t^2$")
        ax.plot(v[f"target_{horizon}"], v[f"h_{horizon}"], color="#ba401c", linewidth=.85,
                label=rf"$\widehat h_{{t\mid t-{horizon}}}$")
        ax.set_title(f"Daily GJR-t: {horizon}-step ahead", loc="left", fontsize=9)
        ax.set_ylabel("Variance")
        ax.ticklabel_format(axis="y", style="sci", scilimits=(0, 0), useMathText=True)
        ax.legend(loc="upper right", frameon=False, ncol=2, fontsize=8)
        ax.grid(alpha=.12)
    axes[-1].set_xlabel("Target trading date")
    fig.tight_layout(pad=.7)
    save_figure(fig, "daily_forecasts")
    v = weekly[weekly.common_evaluation]
    fig, ax = plt.subplots(figsize=(7.1, 2.9))
    ax.plot(v.week_ending, v.realized_variance, color=".6", linewidth=.7, label=r"$RV_w=\sum r_t^2$")
    ax.plot(v.week_ending, v.daily_aggregated_variance, color="#ba401c", linewidth=.85, label="Daily GJR-t, aggregated")
    ax.plot(v.week_ending, v.weekly_h_1, color="#245d92", linewidth=.85, label="Weekly AR(1)-GJR-t")
    ax.set(xlabel="Target week ending", ylabel="Weekly variance")
    ax.ticklabel_format(axis="y", style="sci", scilimits=(0, 0), useMathText=True)
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    ax.grid(alpha=.12)
    fig.tight_layout(pad=.7)
    save_figure(fig, "weekly_comparison")


def save_figure(fig, name):
    fig.savefig(FIGURES/(name+".pdf"), bbox_inches="tight", metadata={"CreationDate": None, "ModDate": None})
    fig.savefig(FIGURES/(name+".png"), bbox_inches="tight")
    plt.close(fig)


def output_guard():
    state = {"active": True}
    def audit(event, args):
        if event != "open" or not state["active"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if ROOT/"data"/"raw" in p.parents:
            raise RuntimeError("Raw-data access is unnecessary")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ROOT in p.parents and not (OUTPUT in p.parents or FIGURES in p.parents):
            raise RuntimeError("Only dedicated Part II forecasting outputs may be written")
    sys.addaudithook(audit)
    return state


def main():
    state = output_guard()
    try:
        with patch.object(ARCHModel, "fit", side_effect=RuntimeError("No estimation")) as fit, \
             patch("scipy.optimize.minimize", side_effect=RuntimeError("No optimization")) as opt, \
             patch.object(ARCHModel, "simulate", side_effect=RuntimeError("No simulations")) as sim:
            run(fit, opt, sim)
    finally:
        state["active"] = False


def run(fit, opt, sim):
    fingerprints = {p: sha256(ROOT/p) for p in SOURCE_PATHS}
    selection = json.loads((ROOT/SOURCE_PATHS[3]).read_text())
    p = {f: selection[f]["parameters_decimal"] for f in ("daily", "weekly")}
    previous = json.loads((ROOT/SOURCE_PATHS[4]).read_text())
    assert p["daily"] == previous["recommendations"]["daily"]["parameters_decimal"]
    assert selection["daily"]["model"] == "GJR-t" and selection["weekly"]["model"] == "AR1-GJR-t"
    raw = pd.read_csv(ROOT/SOURCE_PATHS[0], float_precision="round_trip", parse_dates=["date"])
    assert raw.r_t.isna().tolist() == [True]+[False]*(len(raw)-1)
    daily = raw.iloc[1:].reset_index(drop=True)
    weekly = pd.read_csv(ROOT/SOURCE_PATHS[1], float_precision="round_trip", parse_dates=["week_ending", "date_t", "date_t_plus_k"])
    for dates in [daily.date, weekly.week_ending]:
        assert dates.is_monotonic_increasing and dates.is_unique
    split = pd.read_csv(ROOT/SOURCE_PATHS[2]).set_index("frequency")
    saved_daily = pd.read_csv(ROOT/SOURCE_PATHS[5], float_precision="round_trip", parse_dates=["date"])
    training = {"daily": saved_daily[saved_daily.model == "GJR-t"].reset_index(drop=True),
                "weekly": pd.read_csv(ROOT/SOURCE_PATHS[6], float_precision="round_trip", parse_dates=["date"])}
    states, checks = {}, {}
    for frequency, frame, column in [("daily", daily, "r_t"), ("weekly", weekly, "r_t_t_plus_k")]:
        n = len(frame)*2//3
        assert n == split.loc[frequency, "n_train"] == len(training[frequency])
        date_column = "date" if frequency == "daily" else "week_ending"
        np.testing.assert_array_equal(frame.iloc[:n][date_column], training[frequency].date)
        np.testing.assert_allclose(frame.iloc[:n][column], training[frequency]["return"], rtol=0, atol=1e-15)
        backcast = json.loads((ROOT/f"results/part2/{frequency}/model_summary.json").read_text())["backcast_variance_decimal"]
        r = frame[column].to_numpy()
        if frequency == "daily":
            epsilon, h = recursive_path("GJR", r, p[frequency], backcast)
        else:
            _, epsilon, h = ar_path(r, p[frequency], backcast)
        np.testing.assert_allclose(h[:n], training[frequency].h_t, rtol=1e-12, atol=1e-16)
        np.testing.assert_allclose(epsilon[:n], training[frequency].epsilon_t, rtol=0, atol=1e-15)
        actual_dates = frame.date if frequency == "daily" else frame.date_t_plus_k
        train = training[frequency].copy()
        train.loc[train.index[-1], "date"] = actual_dates.iloc[n-1]
        states[frequency] = extend_filter(train, r[n:], actual_dates.iloc[n:], p[frequency])
        np.testing.assert_allclose(states[frequency].h_t.iloc[1:], h[n:], rtol=1e-12, atol=1e-16)
        np.testing.assert_allclose(states[frequency].epsilon_t.iloc[1:], epsilon[n:], rtol=0, atol=1e-15)
        checks[frequency] = {"n_train": n, "n_oos": len(frame)-n,
            "training_cutoff": str(actual_dates.iloc[n-1].date()),
            "first_oos_target": str(actual_dates.iloc[n].date()), "last_oos_target": str(actual_dates.iloc[-1].date()),
            "recursive_filter_full_path_max_abs_error": float(np.max(np.abs(states[frequency].h_t.iloc[1:].to_numpy()-h[n:])))}
    forecasts = daily_forecasts(states["daily"], p["daily"])
    weeks = weekly_forecasts(daily, weekly, states["weekly"], states["daily"], p["daily"], len(training["weekly"]))
    table = comparison_table(forecasts, weeks)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    for name, value in [("daily_forecasts", forecasts), ("weekly_forecasts", weeks), ("forecast_comparison", table),
                        ("daily_updated_filter", states["daily"].iloc[1:]), ("weekly_updated_filter", states["weekly"].iloc[1:])]:
        value.to_csv(OUTPUT/(name+".csv"), index=False, float_format="%.17g", date_format="%Y-%m-%d")
    plot_forecasts(forecasts, weeks)
    if fit.call_count or opt.call_count or sim.call_count:
        raise RuntimeError("Estimation/simulation was attempted")
    for path, digest in fingerprints.items():
        assert sha256(ROOT/path) == digest, path
    common = weeks[weeks.common_evaluation]
    write_json(OUTPUT/"manifest.json", {"assignment_part": "II", "models": {f: selection[f]["model"] for f in p},
        "parameters_decimal_fixed": p, "input_sha256": fingerprints, "code_sha256": sha256(Path(__file__)),
        "packages": {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "arch", "matplotlib")},
        "sample_checks": checks, "horizon_5": "variance of the fifth future daily return, not cumulative five-day variance",
        "common_weekly_origins": "actual preceding week's last trading close; no target-week updating",
        "n_common_weeks": len(common), "first_common_week": str(common.week_ending.min().date()),
        "last_common_week": str(common.week_ending.max().date()),
        "common_week_session_counts": {str(k): int(n) for k,n in common.k.value_counts().sort_index().items()},
        "excluded_weeks": weeks.loc[~weeks.common_evaluation, ["week_ending", "exclusion_reason"]].astype(str).to_dict("records"),
        "unobserved_daily_h5_targets": int((~forecasts.target_5_observed).sum()),
        "daily_zero_proxy_count": int((forecasts.proxy_1 == 0).sum()),
        "MSE": "mean((realized_proxy-variance_forecast)^2), decimal-return fourth-power units",
        "QLIKE": "mean(log(variance_forecast)+realized_proxy/variance_forecast); target-only constants omitted; lower is better",
        "realized_weekly_variance": "sum of raw squared daily log returns in (origin, actual_end]; no demeaning or annualization",
        "optimization_calls": fit.call_count+opt.call_count, "simulation_calls": sim.call_count,
        "parameter_uncertainty_included": False, "model_selection_changed": False,
        "references": REFERENCES})
    print(table.to_string(index=False), flush=True)
    print(f"Common weeks: {len(common)}; no estimation or simulation; all source inputs unchanged.", flush=True)


if __name__ == "__main__":
    main()

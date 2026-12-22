"""Ten full-sample losses from saved fixed-parameter, lagged variance paths."""

import importlib.metadata
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))

import numpy as np
import pandas as pd
from arch.univariate.base import ARCHModel

try:
    from .compare_part2_models import ROOT, sha256, write_json
    from .part2_forecasts import one_step_variance
    from .part2_var import INPUTS as VAR_INPUTS, load_saved_inputs
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json
    from part2_forecasts import one_step_variance
    from part2_var import INPUTS as VAR_INPUTS, load_saved_inputs

OUTPUT = ROOT / "results" / "part2" / "extreme_losses"
INPUTS = list(dict.fromkeys([*VAR_INPUTS,
    "results/part2/weekly/training_fitted.csv", "results/part2/sample_split.csv",
    "results/part2/daily/model_summary.json", "results/part2/weekly/model_summary.json",
    "results/part1/distribution_statistics.csv", "results/part1/five_largest_daily_losses.csv",
    "scripts/part2_var.py", "scripts/part2_forecasts.py", "scripts/compare_part2_models.py"]))


def combine_paths(frequency, training, holdout, intervals, first_origin):
    """Use calendar week labels consistently, with actual close dates separately."""
    columns = ["date", "return", "conditional_mean", "epsilon_t", "h_t"]
    train = training[columns].copy()
    train["phase"] = "training"
    if frequency == "daily":
        train["return_end"] = train.date
        train["variance_information_end"] = [pd.Timestamp(first_origin), *train.date.iloc[:-1]]
    else:
        np.testing.assert_array_equal(train.date, intervals.week_ending)
        np.testing.assert_allclose(train["return"], intervals.r_t_t_plus_k, rtol=0, atol=1e-15)
        train["return_end"] = intervals.date_t_plus_k.to_numpy()
        train["variance_information_end"] = intervals.date_t.to_numpy()
    oos = holdout.rename(columns={"target": "return_end"}).copy()
    oos["date"] = oos.return_end if frequency == "daily" else oos.week_ending
    oos["variance_information_end"] = oos.origin
    oos["epsilon_t"] = oos["return"]-oos.conditional_mean
    oos["phase"] = "holdout"
    names = [*columns, "return_end", "variance_information_end", "phase"]
    frame = pd.concat([train[names], oos[names]], ignore_index=True)
    if not (frame.date.is_unique and frame.date.is_monotonic_increasing and
            frame.return_end.is_unique and frame.return_end.is_monotonic_increasing):
        raise ValueError("Duplicated or unordered full-sample dates")
    if not (frame.variance_information_end < frame.return_end).all():
        raise ValueError("Variance information must precede the target close")
    np.testing.assert_array_equal(frame.variance_information_end.iloc[1:], frame.return_end.iloc[:-1])
    frame["sample_index"] = np.arange(1, len(frame)+1)
    return frame


def verify_and_standardize(frame, parameters, backcast, marginal):
    """All saved h_t must use only lagged innovations/variance, with p fixed."""
    p = parameters
    r, h = frame["return"].to_numpy(), frame.h_t.to_numpy()
    if not (np.isfinite(r).all() and np.isfinite(h).all() and (h > 0).all()):
        raise ValueError("Finite returns and positive saved variances required")
    mean = p["c"]+p["phi"]*np.r_[0., r[:-1]] if "phi" in p else np.full(len(r), p["mu"])
    epsilon = r-mean
    np.testing.assert_allclose(frame.conditional_mean, mean, rtol=0, atol=1e-15)
    np.testing.assert_allclose(frame.epsilon_t, epsilon, rtol=0, atol=1e-15)
    expected = np.r_[p["omega"]+(p["alpha[1]"]+p["gamma[1]"]/2+p["beta[1]"])*backcast,
                     one_step_variance(p, epsilon[:-1], h[:-1])]
    np.testing.assert_allclose(h, expected, rtol=1e-12, atol=1e-16)
    assert len(frame) == int(marginal["n"])
    np.testing.assert_allclose([r.mean(), r.std(ddof=1), r.min(), r.max()],
        [marginal[k] for k in ["mean", "sample_sd", "min", "max"]], rtol=0, atol=1e-14)
    result = frame.copy()
    result["sigma_t"] = np.sqrt(h)  # Saved variance, never a post-return update.
    result["z_t"] = (r-frame.conditional_mean.to_numpy())/result.sigma_t
    result["z_unconditional"] = (r-marginal["mean"])/marginal["sample_sd"]
    return result, float(np.max(np.abs(h-expected)))


def largest_losses(frame, n=5):
    losses = frame[frame["return"] < 0].sort_values(["return", "date"], kind="mergesort").head(n).copy()
    if len(losses) != n:
        raise ValueError("Not enough negative returns")
    losses.insert(0, "rank", np.arange(1, n+1))
    return losses


def latex_table(losses):
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    def cells(row):
        d = row.date
        def decimal(x, k):
            s = f"{x:.{k}f}"
            return s.replace("-0.", "-.") if s.startswith("-0.") else s[1:] if s.startswith("0.") else s
        values = [f"{d.day} {months[d.month-1]} {d.year}",
                  *[f"${decimal(row[k], places)}$" for k, places in
                    [("return", 5), ("sigma_t", 5), ("z_t", 2), ("z_unconditional", 2)]]]
        return " & ".join(values)
    daily = losses[losses.frequency == "daily"].reset_index(drop=True)
    weekly = losses[losses.frequency == "weekly"].reset_index(drop=True)
    rows = [cells(daily.iloc[i])+" & "+cells(weekly.iloc[i])+r"\\" for i in range(5)]
    return r"""\par\begingroup\centering
\captionof{table}{Five largest full-sample losses: returns and conditional SDs in decimals.}\label{tab:part2-extreme-losses}
\small
\setlength{\tabcolsep}{3pt}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrlrrrr@{}}
\toprule
\multicolumn{5}{c}{Daily} & \multicolumn{5}{c}{Weekly}\\
\cmidrule(lr){1-5}\cmidrule(lr){6-10}
Date & $r_t$ & $\sigma_t$ & $z_t$ & $\tilde r_t$ & Date & $r_t$ & $\sigma_t$ & $z_t$ & $\tilde r_t$\\\midrule
"""+"\n".join(rows)+r"""
\bottomrule
\end{tabular*}
\par\endgroup\vspace{2pt}
"""


def output_guard():
    state = {"active": True}
    def audit(event, args):
        if event != "open" or not state["active"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if ROOT/"data" in p.parents:
            raise RuntimeError("Reuse saved paths; original-data access is unnecessary")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ROOT in p.parents and OUTPUT not in p.parents:
            raise RuntimeError("Only new extreme-loss outputs may be written")
    sys.addaudithook(audit)
    return state


def main():
    state = output_guard()
    try:
        with patch.object(ARCHModel, "fit", side_effect=RuntimeError("No estimation")) as fit, \
             patch("scipy.optimize.minimize", side_effect=RuntimeError("No optimization")) as opt, \
             patch.object(ARCHModel, "simulate", side_effect=RuntimeError("No simulation")) as sim:
            fingerprints = {p: sha256(ROOT/p) for p in INPUTS}
            selection, training, holdout = load_saved_inputs()
            splits = pd.read_csv(ROOT/"results/part2/sample_split.csv").set_index("frequency")
            stats = pd.read_csv(ROOT/"results/part1/distribution_statistics.csv", float_precision="round_trip").set_index("frequency")
            intervals = pd.read_csv(ROOT/"results/part2/weekly/training_fitted.csv", float_precision="round_trip",
                                    parse_dates=["week_ending", "date_t", "date_t_plus_k"])
            tables, checks = [], {}
            for f in ("daily", "weekly"):
                full = combine_paths(f, training[f], holdout[f], intervals, splits.loc[f, "train_first_interval_start"])
                assert len(full) == int(splits.loc[f, "n_total_returns"])
                p = selection[f]["parameters_decimal"]
                backcast = json.loads((ROOT/f"results/part2/{f}/model_summary.json").read_text())["backcast_variance_decimal"]
                full, error = verify_and_standardize(full, p, backcast, stats.loc[f.capitalize()])
                selected = largest_losses(full)
                selected.insert(0, "frequency", f)
                selected.insert(1, "model", selection[f]["model"])
                tables.append(selected)
                checks[f] = {"n_full": len(full), "n_training": len(training[f]), "n_holdout": len(holdout[f]),
                             "maximum_saved_variance_recursion_error": error,
                             "unconditional_mean": float(stats.loc[f.capitalize(), "mean"]),
                             "unconditional_sample_sd": float(stats.loc[f.capitalize(), "sample_sd"]),
                             "all_selected_information_dates_precede_return": bool((selected.variance_information_end < selected.return_end).all())}
            losses = pd.concat(tables, ignore_index=True)
            part1 = pd.read_csv(ROOT/"results/part1/five_largest_daily_losses.csv", float_precision="round_trip", parse_dates=["date"])
            d = losses[losses.frequency == "daily"]
            np.testing.assert_array_equal(d.date, part1.date)
            np.testing.assert_allclose(d["return"], part1.log_return, rtol=0, atol=1e-15)
            np.testing.assert_allclose(d.z_unconditional, part1.standardized_return, rtol=0, atol=1e-12)
            OUTPUT.mkdir(parents=True, exist_ok=True)
            losses.to_csv(OUTPUT/"extreme_losses.csv", index=False, float_format="%.17g", date_format="%Y-%m-%d")
            (OUTPUT/"table.tex").write_text(latex_table(losses))
            assert fit.call_count == opt.call_count == sim.call_count == 0
            for path, digest in fingerprints.items(): assert sha256(ROOT/path) == digest, path
            write_json(OUTPUT/"manifest.json", {"assignment_part": "II", "input_sha256": fingerprints,
                "code_sha256": sha256(Path(__file__)), "packages": {p: importlib.metadata.version(p) for p in ("numpy", "pandas", "arch")},
                "parameters_decimal_fixed": {f: selection[f]["parameters_decimal"] for f in ("daily", "weekly")},
                "checks": checks, "ranking": "Five most negative raw log returns per frequency over all saved training and holdout observations; chronological tie break",
                "dates": "Daily trading dates; weekly Friday labels with actual closing/information dates also retained",
                "conditional_standardization": "z_t=(r_t-m_t)/sqrt(saved_h_t)",
                "unconditional_standardization": "Part I full-sample mean and sample SD (ddof=1), used for description only",
                "timing": "h_t verified from epsilon_(t-1) and h_(t-1) at fixed parameters; never updated using r_t before standardization",
                "limitation": "Training paths condition on parameters/backcast fitted to the training sample; they are fitted filters, not genuine historical out-of-sample forecasts. Descriptive full-sample loss ranking is not model selection.",
                "optimization_calls": fit.call_count+opt.call_count, "simulation_calls": sim.call_count,
                "original_data_opened": False, "previous_outputs_unchanged": True})
            print(losses[["frequency", "date", "return", "sigma_t", "z_t", "z_unconditional", "phase"]].to_string(index=False), flush=True)
    finally:
        state["active"] = False


if __name__ == "__main__":
    main()

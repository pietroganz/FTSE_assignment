"""Training-only empirical and baseline-GARCH news impact curves; no estimation.

Run after fit_part2_garch.py, using the same requirements-part2.txt environment.
Only saved training paths, parameters and baseline metadata are read. The
processed CSVs (and hence their holdout return values) are never opened.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import tempfile
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
WIDTHS = {"daily": (0.005, 0.01, 0.015), "weekly": (0.01, 0.02, 0.03)}
PRIMARY_WIDTH = {"daily": 0.01, "weekly": 0.02}
MIN_BIN_COUNT = 20
SLIDES = "https://drive.google.com/file/d/1ZZ1spmeoI7KWznHfz5flwD4Q1lMjnuBM/view"
METHOD = (
    "For each training pair (epsilon_(t-1), epsilon_t^2), use symmetric, "
    "equally spaced bins with a bin centered at zero. Bins are left-closed, "
    "right-open, except the final bin includes its right endpoint. All pairs "
    "are assigned, including extremes; empty bins remain in CSVs. The empirical "
    "point is the mean of epsilon_t^2, displayed at the bin midpoint without "
    "interpolation or smoothing. SE=sample_SD(epsilon_t^2,ddof=1)/sqrt(n_bin) "
    "when n_bin>=2, with bars mean+/-2*SE. A singleton has a mean but no SE; "
    "empty bins have neither. Bins with n_bin<20 are flagged; 20 is a display "
    "heuristic, not a validity threshold. Black filled points have n>=20 and "
    "black open points have 1<=n<20. Lower error-bar endpoints are not clipped "
    "at zero: these are descriptive bars, not constrained variance estimates."
)
LIMITATIONS = (
    "Conventional SEs ignore time dependence within and across bins, overlapping "
    "consecutive pairs, estimated-mean and GARCH-parameter uncertainty, and "
    "binning bias. The variance of squared innovations requires a finite "
    "fourth moment conditional on the bin; heavy tails can make it unstable "
    "or nonexistent. Time-series CLTs additionally need suitable dependence "
    "conditions. Bars are descriptive approximations, not calibrated 95% or "
    "simultaneous confidence intervals. Small counts are particularly unreliable, "
    "but n>=20 does not ensure valid inference. No bootstrap, HAC adjustment, "
    "formal asymmetry test or multiplicity correction is performed."
)
COMPARISON = (
    "Empirical bins estimate E[epsilon_t^2 | epsilon_(t-1) in B], a finite-bin "
    "approximation to E[epsilon_t^2 | epsilon_(t-1)=x]. The fixed-state NIC "
    "omega+alpha*x^2+beta*h_star instead fixes h_(t-1). They need not agree. "
    "Under the maintained conditional mean/variance model, iterated expectations "
    "give E[epsilon_t^2 | epsilon_(t-1)=x] = omega+alpha*x^2 "
    "+beta*E[h_(t-1) | epsilon_(t-1)=x]. For a comparable fitted bin average, "
    "average omega+alpha*epsilon_(t-1)^2+beta*h_(t-1) over that bin's actual "
    "training pairs. This also accounts for within-bin variation in squared "
    "news; evaluating only at the midpoint would not. These fitted averages "
    "can differ between negative and positive bins even for symmetric GARCH, "
    "because lagged variance states and news magnitudes within bins differ. "
    "The paths use in-sample fitted parameters and initialization, so these "
    "are descriptive fitted comparisons, not out-of-sample validation."
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_baseline(directory, frequency):
    """Validate the existing training path and recover r_t-mu_hat afresh."""
    summary = json.loads((directory / "model_summary.json").read_text())
    parameters = pd.read_csv(directory / "parameters.csv", float_precision="round_trip").set_index("parameter")
    params = {name: float(parameters.loc[name, "estimate"])
              for name in ("mu", "omega", "alpha[1]", "beta[1]")}
    fitted = pd.read_csv(directory / "training_fitted.csv", float_precision="round_trip")
    n = summary["n_train"]
    if (summary["frequency"] != frequency or len(fitted) != n
            or n != 2 * summary["n_total_returns"] // 3
            or summary["return_units"] != "decimal"
            or not summary["optimizer"]["success"]
            or summary["optimizer"]["convergence_flag"] != 0):
        raise ValueError("Baseline frequency, training sample, units or convergence is inconsistent")
    dates = pd.to_datetime(fitted[summary["date_column"]], errors="raise")
    if (dates.duplicated().any() or not dates.is_monotonic_increasing
            or dates.iloc[0].date().isoformat() != summary["train_start"]
            or dates.iloc[-1].date().isoformat() != summary["train_end"]):
        raise ValueError("Fitted date boundaries differ from the training summary")
    returns = fitted[summary["return_column"]].to_numpy(dtype=float)
    epsilon = returns - params["mu"]
    h = fitted["h_t"].to_numpy(dtype=float)
    if not (np.isfinite(returns).all() and np.isfinite(h).all() and np.all(h > 0)
            and all(np.isfinite(value) for value in params.values())):
        raise ValueError("Non-finite baseline inputs or non-positive conditional variance")
    np.testing.assert_allclose(fitted["conditional_mean_mu"], params["mu"], rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(epsilon, fitted["epsilon_t"], rtol=1e-12, atol=1e-14)
    model_h = params["omega"] + params["alpha[1]"] * epsilon[:-1]**2 + params["beta[1]"] * h[:-1]
    np.testing.assert_allclose(model_h, h[1:], rtol=1e-10, atol=1e-15)
    pair_dates = fitted["date" if frequency == "daily" else "date_t_plus_k"].to_numpy()
    pairs = pd.DataFrame({
        "lag_date": pair_dates[:-1], "date": pair_dates[1:],
        "epsilon_lag": epsilon[:-1], "epsilon_t": epsilon[1:],
        "epsilon_t_squared": epsilon[1:]**2, "h_lag": h[:-1], "h_t": h[1:],
        "model_conditional_variance": model_h,
    })
    if len(pairs) != n - 1:
        raise RuntimeError("Invalid consecutive training-pair count")
    return pairs, params, float(np.median(h)), summary


def symmetric_edges(x, width):
    if not np.isfinite(width) or width <= 0 or len(x) == 0 or not np.isfinite(x).all():
        raise ValueError("Finite news and a positive finite bin width are required")
    outer_bin = max(1, int(np.ceil(np.max(np.abs(x)) / width - 0.5)))
    edges = np.arange(-outer_bin - 0.5, outer_bin + 1.5) * width
    np.testing.assert_allclose(edges, -edges[::-1], atol=0, rtol=1e-15)
    return edges


def bin_pairs(pairs, params, reference_h, width, minimum_count=MIN_BIN_COUNT):
    x = pairs["epsilon_lag"].to_numpy()
    edges = symmetric_edges(x, width)
    indices = np.searchsorted(edges, x, side="right") - 1
    indices[x == edges[-1]] = len(edges) - 2
    if np.any(indices < 0) or np.any(indices >= len(edges) - 1):
        raise RuntimeError("At least one training pair was not assigned to a bin")
    outer_bin = (len(edges) - 2) // 2
    rows = []
    for i, (left, right) in enumerate(zip(edges[:-1], edges[1:])):
        selected = pairs.loc[indices == i]
        count = len(selected)
        midpoint = (left + right) / 2
        empirical = selected["epsilon_t_squared"].mean()
        se = selected["epsilon_t_squared"].std(ddof=1) / np.sqrt(count) if count >= 2 else np.nan
        mean_x2 = np.mean(selected["epsilon_lag"].to_numpy()**2) if count else np.nan
        mean_h_lag = selected["h_lag"].mean()
        fixed_midpoint = params["omega"] + params["alpha[1]"] * midpoint**2 + params["beta[1]"] * reference_h
        fixed_bin_mean = params["omega"] + params["alpha[1]"] * mean_x2 + params["beta[1]"] * reference_h
        varying_bin_mean = selected["model_conditional_variance"].mean()
        rows.append({
            "bin_width": width, "bin_id": i - outer_bin,
            "bin_left": left, "bin_right": right, "right_endpoint_inclusive": i == len(edges) - 2,
            "bin_midpoint": midpoint, "n_obs": count,
            "flag": "empty" if not count else "singleton_no_se" if count == 1 else "sparse" if count < minimum_count else "ok",
            "too_few_observations": count < minimum_count,
            "empirical_mean_epsilon_t_squared": empirical, "conventional_se": se,
            "error_bar_lower": empirical - 2 * se, "error_bar_upper": empirical + 2 * se,
            "mean_epsilon_lag": selected["epsilon_lag"].mean(),
            "mean_epsilon_lag_squared": mean_x2, "mean_h_lag": mean_h_lag,
            "reference_h_median": reference_h, "fixed_h_nic_at_midpoint": fixed_midpoint,
            "fixed_h_nic_bin_average": fixed_bin_mean, "model_bin_average": varying_bin_mean,
            "empirical_minus_model_bin_average": empirical - varying_bin_mean,
            "within_bin_curvature_effect": params["alpha[1]"] * (mean_x2 - midpoint**2),
            "lag_variance_state_effect": params["beta[1]"] * (mean_h_lag - reference_h),
        })
    bins = pd.DataFrame(rows)
    if int(bins["n_obs"].sum()) != len(pairs):
        raise RuntimeError("Binned counts do not account for every training pair")
    occupied = bins["n_obs"] > 0
    np.testing.assert_allclose(
        bins.loc[occupied, "model_bin_average"],
        params["omega"] + params["alpha[1]"] * bins.loc[occupied, "mean_epsilon_lag_squared"]
        + params["beta[1]"] * bins.loc[occupied, "mean_h_lag"], rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(
        bins.loc[occupied, "model_bin_average"] - bins.loc[occupied, "fixed_h_nic_at_midpoint"],
        bins.loc[occupied, "within_bin_curvature_effect"] + bins.loc[occupied, "lag_variance_state_effect"],
        rtol=1e-10, atol=1e-15)
    return bins


def mirrored_bins(bins):
    indexed = bins.set_index("bin_id")
    rows = []
    for bin_id in indexed.index[indexed.index > 0]:
        negative, positive = indexed.loc[-bin_id], indexed.loc[bin_id]
        negative_mean, positive_mean = (row["empirical_mean_epsilon_t_squared"] for row in (negative, positive))
        negative_model, positive_model = (row["model_bin_average"] for row in (negative, positive))
        rows.append({
            "bin_width": positive["bin_width"], "absolute_midpoint": positive["bin_midpoint"],
            "negative_n": int(negative["n_obs"]), "positive_n": int(positive["n_obs"]),
            "both_at_least_minimum_count": not (negative["too_few_observations"] or positive["too_few_observations"]),
            "negative_empirical_mean": negative_mean, "positive_empirical_mean": positive_mean,
            "empirical_negative_minus_positive": negative_mean - positive_mean,
            "difference_se_ignoring_dependence": np.sqrt(negative["conventional_se"]**2 + positive["conventional_se"]**2),
            "negative_model_bin_average": negative_model, "positive_model_bin_average": positive_model,
            "model_negative_minus_positive": negative_model - positive_model,
            "difference_after_model_bin_average": (negative_mean - negative_model) - (positive_mean - positive_model),
        })
    return pd.DataFrame(rows)


def summarize_width(bins, mirrors, n_pairs):
    eligible = bins["n_obs"] >= MIN_BIN_COUNT
    comparisons = mirrors[mirrors["both_at_least_minimum_count"]]
    within = ((bins["model_bin_average"] >= bins["error_bar_lower"])
              & (bins["model_bin_average"] <= bins["error_bar_upper"]))
    return {
        "bin_width": float(bins["bin_width"].iloc[0]), "n_pairs": n_pairs,
        "total_bins": len(bins), "nonempty_bins": int((bins.n_obs > 0).sum()),
        "empty_bins": int((bins.n_obs == 0).sum()), "singleton_bins": int((bins.n_obs == 1).sum()),
        "nonempty_sparse_bins": int(((bins.n_obs > 0) & ~eligible).sum()),
        "pairs_in_sparse_bins": int(bins.loc[~eligible, "n_obs"].sum()),
        "well_populated_bins": int(eligible.sum()),
        "well_populated_model_means_within_two_se": int((within & eligible).sum()),
        "mirrored_comparisons_both_well_populated": len(comparisons),
        "mirrored_negative_empirical_mean_higher": int((comparisons.empirical_negative_minus_positive > 0).sum()),
    }


def draw_panel(ax, bins, params, reference_h, limit, title):
    selected = bins[(bins.n_obs > 0) & (bins.bin_midpoint.abs() <= limit + 1e-12)]
    grid = np.linspace(-limit, limit, 601)
    curve = params["omega"] + params["alpha[1]"] * grid**2 + params["beta[1]"] * reference_h
    ax.plot(grid, curve, color="#2b5b95", linestyle="--", linewidth=1.5,
            label=r"GARCH NIC: $h_{t-1}=h^*$")
    ax.plot(selected.bin_midpoint, selected.model_bin_average, linestyle="none", marker="^",
            color="#ca6b20", markersize=5, label=r"Bin mean of fitted $h_t$")
    for sparse, face, label in [(False, "black", "Empirical mean +/-2 SE (n>=20)"),
                                (True, "white", "Sparse mean +/-2 SE (n<20)")]:
        group = selected[selected.too_few_observations == sparse]
        with_se = group[group.conventional_se.notna()]
        ax.errorbar(with_se.bin_midpoint, with_se.empirical_mean_epsilon_t_squared,
                    yerr=2 * with_se.conventional_se, fmt="o", color="black", mfc=face,
                    mec="black", markersize=4, capsize=2.5, elinewidth=0.8,
                    linestyle="none", label=label, zorder=4)
        singletons = group[group.conventional_se.isna()]
        ax.plot(singletons.bin_midpoint, singletons.empirical_mean_epsilon_t_squared,
                linestyle="none", marker="o", color="black", mfc=face, markersize=4, zorder=4)
    ax.axvline(0, color="0.6", linewidth=0.6)
    ax.set(title=title, xlim=(-1.05 * limit, 1.05 * limit), xlabel=r"Lagged innovation $\epsilon_{t-1}$ (decimal return)",
           ylabel=r"$\epsilon_t^2$ or $h_t$ (decimal return squared)")
    ax.ticklabel_format(axis="y", style="sci", scilimits=(-3, 3), useMathText=True)
    ax.grid(alpha=0.2)


def save_figures(frequency, all_bins, params, reference_h, central_limit, directory):
    directory.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "savefig.dpi": 180, "pdf.fonttype": 42})
    primary = all_bins[np.isclose(all_bins.bin_width, PRIMARY_WIDTH[frequency])]
    full_limit = float(all_bins.bin_right.max())

    def finish(fig, axes, name, subtitle):
        # Reserve title/legend space before adding them, avoiding double
        # reservation by tight_layout and keeping the data panels legible.
        fig.tight_layout(rect=(0, 0.035, 1, 0.83 if name == "empirical_nic" else 0.87))
        handles, labels = axes.flat[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 0.935),
                   frameon=False, fontsize=9)
        fig.suptitle(f"Safran {frequency}: news impact - training sample\n{subtitle}", fontsize=12, y=0.995)
        fig.text(0.5, 0.007, "All tail pairs retained. Open points: n<20; singletons have no SE. Bars are descriptive.",
                 ha="center", fontsize=9)
        for extension in ("pdf", "png"):
            metadata = {"CreationDate": None, "ModDate": None} if extension == "pdf" else None
            fig.savefig(directory / f"{name}.{extension}", bbox_inches="tight", metadata=metadata)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.2), squeeze=False)
    draw_panel(axes[0, 0], primary, params, reference_h, full_limit, "Full lagged-innovation range")
    draw_panel(axes[0, 1], primary, params, reference_h, central_limit, "Central view (tails shown at left)")
    finish(fig, axes, "empirical_nic",
           f"{int(primary.n_obs.sum()):,} pairs; bin width={PRIMARY_WIDTH[frequency]:g}; h*=median(fitted h)={reference_h:.6g}")

    fig, axes = plt.subplots(len(WIDTHS[frequency]), 2, figsize=(12, 11.5))
    for row, width in enumerate(WIDTHS[frequency]):
        bins = all_bins[np.isclose(all_bins.bin_width, width)]
        draw_panel(axes[row, 0], bins, params, reference_h, full_limit, f"Width={width:g}: full range")
        draw_panel(axes[row, 1], bins, params, reference_h, central_limit, f"Width={width:g}: central view")
    # Equal axes across widths make sensitivity visually comparable.
    for column in range(2):
        limits = np.array([axes[row, column].get_ylim() for row in range(len(axes))])
        for ax in axes[:, column]:
            ax.set_ylim(limits[:, 0].min(), limits[:, 1].max())
    finish(fig, axes, "nic_bin_width_sensitivity", "Same pairs, parameters and median variance for every bin width")


def write_report(outputs, path):
    lines = ["# Part II: empirical news impact curves", "", "No model is re-estimated. All quantities use decimal returns or decimal returns squared.", "",
             "## Construction and graphical reference", "", METHOD, "",
             f"Graphical source: Cavaliere, *Financial and Time Series Econometrics, Part I*, "
             f"[FTSE-p1-beamer.pdf]({SLIDES}), slides 30 and 41 (of 66). Both source slides were "
             "read and visually inspected. Their black binned points and two-SE bars are followed; "
             "the slides use percent news, whereas this assignment retains decimal units. "
             "The source illustrates ARCH and GJR; only the previously fitted symmetric GARCH "
             "benchmark is evaluated here. Exact source data and binning code are not reproduced.", "",
             "Bin widths: daily 0.005/0.01/0.015, weekly 0.01/0.02/0.03, with primary widths "
             "0.01 and 0.02. Larger weekly bins balance its larger innovation scale and smaller "
             "sample. The two surrounding grids assess the resolution/count trade-off without "
             "choosing a volatility model. Fixed widths and the sparse threshold were set before "
             "interpreting bin averages. Bins are centered at zero and paired symmetrically. "
             "No trimming, winsorization, smoothing or empirical interpolation is applied.", "",
             "## What is compared", "", COMPARISON, "",
             "h_star is the median of all fitted training variances, rather than the sensitive "
             "near-unit-persistence unconditional variance. The median is a descriptive common "
             "state, not an estimate of E[h_(t-1)|epsilon_(t-1)=x]. The fixed curve is evaluated "
             "on a dense symmetric grid; its bin-midpoint value and its within-bin average "
             "are both saved. The difference between the varying-state bin mean and the fixed "
             "midpoint curve is exactly alpha*(mean(x^2)-midpoint^2)+beta*(mean(h_lag)-h_star).", ""]
    for frequency, summary, widths, mirrors in outputs:
        lines += [f"## {frequency.title()}", "",
                  f"Training return endpoints: {summary['train_start']} to {summary['train_end']}; "
                  f"{summary['n_train']:,} returns give {summary['n_pairs']:,} consecutive pairs. "
                  f"The last target innovation is dated {summary['last_pair_target_date']}; "
                  "no training/holdout boundary pair is formed.", "",
                  f"Median fitted variance h_star={summary['reference_h_median']:.10g}. "
                  f"Primary bin width={summary['primary_bin_width']:g}. "
                  f"The central panels include bin midpoints with |midpoint|<={summary['central_plot_limit']:g}; "
                  "full-range panels and CSVs retain every tail pair.", "",
                  "| Width | Nonempty bins | Bins n>=20 | Sparse occupied bins | Pairs in sparse bins | Model within two-SE bars, n>=20 | Negative higher / matched bins n>=20 |",
                  "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for row in widths.itertuples():
            lines.append(f"| {row.bin_width:g} | {row.nonempty_bins} | {row.well_populated_bins} | "
                         f"{row.nonempty_sparse_bins} | {row.pairs_in_sparse_bins} | "
                         f"{row.well_populated_model_means_within_two_se}/{row.well_populated_bins} | "
                         f"{row.mirrored_negative_empirical_mean_higher}/{row.mirrored_comparisons_both_well_populated} |")
        lines += ["", "These are descriptive counts, not a joint specification or asymmetry test.", "",
                  "Primary-width mirrored bins with at least 20 pairs on both sides:", "",
                  "| Absolute news midpoint | n negative / positive | Empirical negative | Empirical positive | Negative minus positive | Model negative minus positive |",
                  "| ---: | ---: | ---: | ---: | ---: | ---: |"]
        selected = mirrors[np.isclose(mirrors.bin_width, summary['primary_bin_width']) & mirrors.both_at_least_minimum_count]
        for row in selected.itertuples():
            lines.append(f"| {row.absolute_midpoint:g} | {row.negative_n}/{row.positive_n} | "
                         f"{row.negative_empirical_mean:.8g} | {row.positive_empirical_mean:.8g} | "
                         f"{row.empirical_negative_minus_positive:.8g} | {row.model_negative_minus_positive:.8g} |")
        primary = widths[np.isclose(widths.bin_width, summary['primary_bin_width'])].iloc[0]
        higher = selected[selected.empirical_negative_minus_positive > 0]
        smaller_model_gap = int((higher.empirical_negative_minus_positive > higher.model_negative_minus_positive).sum())
        lines += ["", f"At the primary width, negative news precedes higher average squared innovations "
                  f"in {len(higher)} of {len(selected)} well-populated mirrored comparisons. "
                  f"For {smaller_model_gap} of these {len(higher)} positive empirical gaps, the "
                  "varying-state GARCH bin averages predict a smaller negative-minus-positive gap."]
        if len(higher) > len(selected) / 2:
            lines.append("This is suggestive of leverage-type predictive asymmetry. "
                         + ("The ordering is not uniform across shock magnitudes."
                            if len(higher) < len(selected) else
                            "The ordering is consistent across the populated primary-width comparisons."))
        else:
            lines.append("These bin comparisons do not give a uniform leverage-type pattern.")
        lines += [f"The fitted bin means lie inside the empirical two-SE bars in "
                  f"{int(primary.well_populated_model_means_within_two_se)} of "
                  f"{int(primary.well_populated_bins)} well-populated bins. "
                  "Thus the varying-state benchmark approximates many bin levels, while "
                  "some directional differences remain. The sensitivity table shows how "
                  "the sign comparisons and sparse-bin counts change with width. These "
                  "results neither establish full adequacy nor constitute a rejection of "
                  "symmetric GARCH: the bars are uncalibrated, and fixed-state structural "
                  "asymmetry cannot be identified from these bins that average over lagged variance states alone.", ""]
    lines += ["## Reading asymmetry and model adequacy", "",
              "A negative-minus-positive empirical difference compares shocks of similar "
              "magnitude and is suggestive of a leverage-type predictive pattern when positive. "
              "Mirror bins do not exactly match the news magnitudes or lagged variance states "
              "within them. Volatility clustering and differing regimes can therefore affect "
              "these differences. They do not identify a causal financial leverage mechanism. "
              "Compare each row with its model difference and examine sensitivity to width; "
              "the model's fixed-state curve is necessarily symmetric, while its varying-state "
              "bin averages need not be. No alternate GARCH is fitted or selected.", "",
              "If the constant-mean equation is misspecified, the conditional second "
              "moment also includes a squared conditional mean error. An empirical "
              "sign pattern need not originate solely in the variance dynamics.", "",
              "The fixed-state curve alone cannot assess the GARCH conditional variance "
              "specification against the empirical points: its conditioning set differs. "
              "The varying-state bin averages supply the more comparable fitted check, but "
              "a good fit of a few bins is not evidence of full adequacy, and a point outside "
              "two conventional SEs is not a calibrated rejection. Both empirical averages "
              "and apparent departures in the tails can be driven by very few observations.", "",
              "## Error-bar limitations", "", LIMITATIONS, "",
              "## Files", "",
              "Each frequency's results/part2/<frequency>/nic directory contains pairs.csv, "
              "bins.csv (all three widths, including empty bins), mirrored_bins.csv, "
              "bin_width_summary.csv, fixed_nic_grid.csv and summary.json. "
              "figures/part2/<frequency>/nic contains empirical_nic and nic_bin_width_sensitivity "
              "in PDF and PNG format. nic_manifest.json records script/input hashes and "
              "package versions. The existing baseline artifacts and original data are unchanged."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path, default=ROOT / "results" / "part2")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results" / "part2")
    parser.add_argument("--figures-dir", type=Path, default=ROOT / "figures" / "part2")
    args = parser.parse_args()
    baseline_dir, results_dir, figures_dir = (p.resolve() for p in (args.baseline_dir, args.results_dir, args.figures_dir))
    # Protect the original data and code even when alternate output roots are supplied.
    for output_dir in (results_dir, figures_dir):
        for protected in (ROOT / "data", ROOT / "scripts", ROOT / "tests"):
            if output_dir == protected or protected in output_dir.parents or output_dir in protected.parents:
                parser.error("Outputs must be separate from data, scripts and tests")
    sources = [baseline_dir / "run_manifest.json"] + [
        baseline_dir / frequency / filename for frequency in ("daily", "weekly")
        for filename in ("parameters.csv", "model_summary.json", "training_fitted.csv")]
    input_hashes = {str(path.relative_to(baseline_dir)): sha256(path) for path in sources}
    outputs = []
    for frequency in ("daily", "weekly"):
        pairs, params, reference_h, baseline = read_baseline(baseline_dir / frequency, frequency)
        bin_tables, mirror_tables, width_stats = [], [], []
        for width in WIDTHS[frequency]:
            bins = bin_pairs(pairs, params, reference_h, width)
            mirrors = mirrored_bins(bins)
            bin_tables.append(bins)
            mirror_tables.append(mirrors)
            width_stats.append(summarize_width(bins, mirrors, len(pairs)))
        all_bins, all_mirrors = pd.concat(bin_tables, ignore_index=True), pd.concat(mirror_tables, ignore_index=True)
        width_table = pd.DataFrame(width_stats)
        primary_populated = all_bins[np.isclose(all_bins.bin_width, PRIMARY_WIDTH[frequency])
                                    & (all_bins.n_obs >= MIN_BIN_COUNT)]
        central_limit = float(primary_populated.bin_midpoint.abs().max())
        if not np.isfinite(central_limit) or central_limit <= 0:
            central_limit = float(PRIMARY_WIDTH[frequency] * np.ceil(
                np.quantile(np.abs(pairs.epsilon_lag), 0.95) / PRIMARY_WIDTH[frequency]))
        summary = {
            "frequency": frequency, "n_train": baseline["n_train"], "n_pairs": len(pairs),
            "train_start": baseline["train_start"], "train_end": baseline["train_end"],
            "first_pair_lag_date": str(pairs.lag_date.iloc[0]),
            "first_pair_target_date": str(pairs.date.iloc[0]), "last_pair_target_date": str(pairs.date.iloc[-1]),
            "reference_h_median": reference_h, "reference_h_observations": baseline["n_train"],
            "parameters_reused_decimal_units": params, "primary_bin_width": PRIMARY_WIDTH[frequency],
            "bin_widths": WIDTHS[frequency], "sparse_bin_count_threshold": MIN_BIN_COUNT,
            "central_plot_limit": central_limit,
            "central_plot_rule": "symmetric span of primary-width bin midpoints with n>=20; fallback to rounded 95% absolute-news quantile",
            "excluded_pairs": 0,
            "baseline_recursion_max_abs_error": float(np.max(np.abs(pairs.h_t - pairs.model_conditional_variance))),
            "method": METHOD, "comparison": COMPARISON, "limitations": LIMITATIONS,
        }
        directory = results_dir / frequency / "nic"
        directory.mkdir(parents=True, exist_ok=True)
        for filename, frame in [("pairs", pairs), ("bins", all_bins), ("mirrored_bins", all_mirrors),
                                ("bin_width_summary", width_table)]:
            frame.to_csv(directory / f"{filename}.csv", index=False, float_format="%.17g")
        grid = np.linspace(-all_bins.bin_right.max(), all_bins.bin_right.max(), 1001)
        pd.DataFrame({"epsilon_lag": grid, "reference_h_median": reference_h,
                      "fixed_h_garch_nic": params["omega"] + params["alpha[1]"] * grid**2 + params["beta[1]"] * reference_h}).to_csv(
                          directory / "fixed_nic_grid.csv", index=False, float_format="%.17g")
        (directory / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
        save_figures(frequency, all_bins, params, reference_h, central_limit, figures_dir / frequency / "nic")
        outputs.append((frequency, summary, width_table, all_mirrors))
        print(f"{frequency}: {baseline['n_train']} training returns, {len(pairs)} pairs; median h={reference_h:.10g}")
        print(width_table.to_string(index=False))
    if input_hashes != {str(path.relative_to(baseline_dir)): sha256(path) for path in sources}:
        raise RuntimeError("A saved baseline artifact changed during the NIC analysis")
    manifest = {
        "python": platform.python_version(),
        "packages": {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "matplotlib")},
        "script_sha256": sha256(Path(__file__)), "baseline_input_sha256": input_hashes,
        "holdout_read_or_used": False, "model_reestimated": False, "alternative_model_fitted": False,
        "bin_widths": WIDTHS, "primary_bin_widths": PRIMARY_WIDTH, "minimum_bin_count_flag": MIN_BIN_COUNT,
        "reference_h": "median of all fitted training conditional variances",
        "lecture_reference": {"title": "FTSE-p1-beamer.pdf", "url": SLIDES, "slides": [30, 41]},
    }
    (results_dir / "nic_manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    write_report(outputs, results_dir / "nic_summary.md")
    print(f"Report: {results_dir / 'nic_summary.md'}")


if __name__ == "__main__":
    main()

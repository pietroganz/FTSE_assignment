"""Final, bounded Part II comparison: reuse eight Gaussian fits and add six t fits.

Reads saved training artifacts only; never opens original data or the holdout.
Previous results/figures are preserved. No AR, other model search or Part III.
"""

import argparse
import importlib.metadata
import json
import os
import platform
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.stattools import acf

try:
    from .compare_part2_models import (ROOT, COLORS, LAGS, ACF_LAGS, PRIMARY_WIDTH, SEED,
                                      compare_nic, engle_ng, path_statistics, preliminary_tests,
                                      read_baseline, residual_distribution, sha256, simulate_paths, write_json)
    from .part2_volatility_models import MODELS, OPTIONS, SCALE, recursive_path, fixed_nic
    from .part2_student_models import (STUDENT_MODELS, fit_student_candidates,
                                      innovation_distribution, student_parameters, student_properties)
except ImportError:
    from compare_part2_models import (ROOT, COLORS, LAGS, ACF_LAGS, PRIMARY_WIDTH, SEED,
                                     compare_nic, engle_ng, path_statistics, preliminary_tests,
                                     read_baseline, residual_distribution, sha256, simulate_paths, write_json)
    from part2_volatility_models import MODELS, OPTIONS, SCALE, recursive_path, fixed_nic
    from part2_student_models import (STUDENT_MODELS, fit_student_candidates,
                                     innovation_distribution, student_parameters, student_properties)


OUTPUT = ROOT / "results" / "part2" / "final_comparison"
FIGURES = ROOT / "figures" / "part2" / "final_comparison"
REFERENCES = {
    "arch standardized Student distribution and likelihood": "https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.StudentsT.html",
    "arch distribution source and bounds": "https://arch.readthedocs.io/en/stable/_modules/arch/univariate/distribution.html",
    "Malmsten (2004), chapter 1, moment structure of EGARCH": "https://ex.hhs.se/dissertations/221229-FULLTEXT01.pdf",
    "statsmodels Bartlett HAC convention": "https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html",
}
ALL_COLORS = {**COLORS, "GARCH-t": "#355fb6", "IGARCH-t": "#7b608b",
              "GJR-t": "#ba401c", "EGARCH-t": "#00745d"}


def robust_lag_one(values, label):
    """H0: lag-one covariance is zero, using HAC of centered adjacent products.

    This is a moment test, not an estimated AR mean model. Estimating the
    unconditional mean has zero first-order derivative in the covariance.
    For fitted z, filter estimation is not calibrated; interpret as a screen.
    """
    y = np.asarray(values) - np.mean(values)
    n = len(y)
    product = y[1:] * y[:-1]
    m = len(product)
    centered = product - product.mean()
    variance = float(np.mean(y*y))
    rho = float(product.sum() / np.dot(y, y))
    automatic = int(np.floor(4 * (m / 100)**(2 / 9)))
    records = []
    for bandwidth in sorted(set((0, 4, automatic, 8, 12))):
        long_run = np.dot(centered, centered) / m + 2 * sum(
            (1 - lag / (bandwidth + 1)) * np.dot(centered[lag:], centered[:-lag]) / m
            for lag in range(1, bandwidth + 1))
        if long_run <= 0:
            raise RuntimeError("Non-positive HAC long-run variance")
        se = (m / n) * np.sqrt(long_run / m) / variance
        statistic = rho / se
        records.append({"series": label, "nobs": n, "n_pairs": m, "sample_acf_1": rho,
                        "hac_bandwidth": bandwidth, "primary_automatic_bandwidth": bandwidth == automatic,
                        "long_run_variance_adjacent_products": float(long_run),
                        "robust_se_under_null": float(se), "normal_z": float(statistic),
                        "p_value_approx": float(2 * stats.norm.sf(abs(statistic))),
                        "reference": "two-sided asymptotic normal; Bartlett HAC, no finite-sample multiplier",
                        "fitted_filter_uncertainty_ignored": label != "weekly_return"})
    return pd.DataFrame(records)


def distribution_fit(z, nu):
    law = innovation_distribution(nu)
    pit = law.cdf(z)
    ordered = np.sort(pit)
    n = len(z)
    positions = (np.arange(1, n + 1) - .5) / n
    # Statistics only: ordinary KS/CvM p-values do not allow fitted parameters.
    ks = max(np.max(np.arange(1, n+1) / n - ordered),
             np.max(ordered - np.arange(n) / n))
    cvm = 1 / (12*n) + np.sum((ordered - positions)**2)
    summary = {"target_distribution": "N(0,1)" if nu is None else "unit-variance Student-t",
               "nu": nu, "pit_ks_distance_descriptive": float(ks),
               "pit_cramer_von_mises_descriptive": float(cvm),
               "left_1pct_count": int(np.sum(pit < .01)), "right_1pct_count": int(np.sum(pit > .99)),
               "expected_each_1pct_count_if_correct": .01*n}
    quantiles = [{"probability": q, "empirical_quantile": float(np.quantile(z, q)),
                  "fitted_distribution_quantile": float(law.ppf(q))}
                 for q in (.001, .01, .05, .5, .95, .99, .999)]
    return summary, pd.DataFrame(quantiles)


def load_gaussian(frequency):
    directory = ROOT / "results" / "part2" / "comparison" / frequency
    models = json.loads((directory / "models.json").read_text())
    paths = pd.read_csv(directory / "fitted_paths.csv", float_precision="round_trip")
    tables = {name: pd.read_csv(directory / f"{name}.csv", float_precision="round_trip") for name in
              ("parameters", "residual_tests", "engle_ng_tests", "acf", "nic_bins", "nic_distances")}
    results = {}
    for name in MODELS:
        s = models[name]
        old = s["properties"]
        properties = {"innovation_law": old["innovation_law_for_properties"],
                      "nu": None, "innovation_fourth_moment_exists": True,
                      "innovation_pearson_kurtosis": 3.,
                      "strict_stationarity": old["strict_stationarity_gaussian"],
                      "covariance_stationarity": old["covariance_stationarity_gaussian"],
                      "fourth_moment_exists": old["fourth_moment_gaussian"],
                      "unconditional_variance": old["unconditional_variance_gaussian"],
                      "unconditional_pearson_kurtosis": old["unconditional_pearson_kurtosis_gaussian"],
                      "variance_status": "finite" if old["covariance_stationarity_gaussian"] else "infinite",
                      "kurtosis_status": "finite" if old["fourth_moment_gaussian"] else "undefined_infinite_variance",
                      "persistence_measure": old["persistence_measure"],
                      "persistence_definition": old["persistence_definition"],
                      "asymmetric_leverage_response": old["asymmetric_leverage_response"],
                      "original_Gaussian_properties": old}
        path = paths[paths.model == name].reset_index(drop=True)
        summary = {**s, "properties": properties, "estimation": "previously saved Gaussian QML fit; not re-estimated"}
        result = {"parameters": s["parameters_decimal"], "summary": summary,
                  "h": path.h_t.to_numpy(), "z": path.z_t.to_numpy(),
                  "epsilon": path.epsilon_t.to_numpy(), "base": name}
        for label, table in tables.items():
            result["parameter_table" if label == "parameters" else label] = table[table.model == name].copy()
        independent_ll = float(np.sum(stats.norm.logpdf(result["z"]) - .5*np.log(result["h"])))
        np.testing.assert_allclose(independent_ll, s["log_likelihood_decimal"], atol=1e-8, rtol=0)
        results[name] = result
    return results


def evaluate_student(name, fit, returns, backcast, frequency):
    base = name.removesuffix("-t")
    p, table, covariance = student_parameters(name, fit)
    epsilon, h = recursive_path(base, returns, p, backcast)
    library_h = np.asarray(fit.conditional_volatility)**2 / SCALE**2
    if not (np.isfinite(h).all() and (h > 0).all()):
        raise RuntimeError("Non-finite/unbounded independent fitted variance")
    np.testing.assert_allclose(h, library_h, atol=1e-14, rtol=1e-9)
    z = epsilon / np.sqrt(h)
    np.testing.assert_allclose(z, fit.std_resid, atol=1e-12, rtol=1e-9)
    law = innovation_distribution(p["nu"])
    independent_ll = float(np.sum(law.logpdf(z) - .5*np.log(h)))
    log_likelihood = float(fit.loglikelihood + len(returns)*np.log(SCALE))
    np.testing.assert_allclose(independent_ll, log_likelihood, atol=1e-8, rtol=0)
    properties = student_properties(name, p)
    diagnostics = preliminary_tests(z, frequency)
    engle_tests, engle_coefficients = engle_ng(epsilon, z)
    acfs = pd.DataFrame([{"model": name, "series": label, "lag": lag, "acf": value}
                         for label, v in (("z_t", z), ("z_t_squared", z*z), ("abs_z_t", abs(z)))
                         for lag, value in enumerate(acf(v, nlags=ACF_LAGS[frequency], fft=True))])
    cautions = covariance["covariance_warnings"].copy()
    if covariance["covariance_min_eigenvalue_scaled"] <= 0 or covariance["covariance_condition_scaled"] > 1e10:
        cautions.append("Free robust covariance conditioning/eigenvalue concern")
    if p["nu"] <= 2.051 or p["nu"] >= 499.9:
        cautions.append("Student nu is near an imposed library bound")
    if not properties["covariance_stationarity"]:
        cautions.append("Strict stationarity does not provide finite unconditional return variance")
    if not properties["fourth_moment_exists"]:
        cautions.append("No finite fourth unconditional return moment; relevant population statistics need care")
    if abs(properties["persistence_measure"]) > .99:
        cautions.append("Near-unit persistence; finite-sample initialization and moments are sensitive")
    opt = fit.optimization_result
    summary = {"model": name, "nobs": len(returns), "n_free_parameters": fit.num_params,
               "parameters_decimal": p, "estimation": "Student-t conditional ML under the maintained law; otherwise pseudo-ML",
               "log_likelihood_decimal": log_likelihood, "aic": -2*log_likelihood+2*fit.num_params,
               "bic": -2*log_likelihood+np.log(len(returns))*fit.num_params,
               "optimizer": {"success": bool(opt.success), "status": int(opt.status),
                             "message": str(opt.message), "iterations": int(opt.nit), "options": OPTIONS},
               "covariance": covariance, "properties": properties, "distribution": residual_distribution(z),
               "backcast_variance_decimal": backcast,
               "recursive_variance_max_abs_error": float(np.max(abs(h-library_h))),
               "independent_log_likelihood_abs_error": abs(independent_ll-log_likelihood),
               "numerical_cautions": cautions}
    return {"parameters": p, "parameter_table": table, "summary": summary,
            "h": h, "epsilon": epsilon, "z": z, "base": base, "residual_tests": diagnostics,
            "engle_ng_tests": engle_tests, "engle_ng_coefficients": engle_coefficients, "acf": acfs}


def student_simulations(results, returns, frequency, h_star, simulations, burn):
    horizon = max(LAGS[frequency])
    empirical = {key: float(v[0]) for key, v in path_statistics(returns, horizon).items()}
    # The same Gaussian draws as the previous run become common uniform draws.
    rng = np.random.default_rng(SEED + (frequency == "weekly"))
    uniforms = stats.norm.cdf(rng.standard_normal((len(returns)+burn, simulations)))
    if not ((uniforms > 0).all() and (uniforms < 1).all()):
        raise RuntimeError("Inverse-CDF endpoints encountered; do not silently truncate innovations")
    detail, summaries = [], []
    for name in STUDENT_MODELS[frequency]:
        result = results[name]
        law = innovation_distribution(result["parameters"]["nu"])
        shocks = law.ppf(uniforms)
        paths = simulate_paths(result["base"], result["parameters"], shocks, h_star, burn)
        metrics = path_statistics(paths + result["parameters"]["mu"], horizon)
        if not all(np.isfinite(v).all() for v in metrics.values()):
            raise RuntimeError("Non-finite simulation statistic: retain/report failure, never delete paths")
        properties = result["summary"]["properties"]
        interpretation = ("finite_start_infinite_population_variance" if not properties["covariance_stationarity"]
                          else "finite_variance_after_warmup_infinite_fourth_moment" if not properties["fourth_moment_exists"]
                          else "fitted_Student_stationary_approximation_after_warmup")
        table = pd.DataFrame(metrics)
        table.insert(0, "replicate", np.arange(1, simulations+1))
        table.insert(0, "model", name)
        table["simulation_interpretation"] = interpretation
        detail.append(table)
        for metric, sample in metrics.items():
            needs_fourth = metric.startswith("squared_") or metric in ("sample_pearson_kurtosis", "leverage_correlation_1")
            defined = properties["fourth_moment_exists"] if needs_fourth else properties["covariance_stationarity"]
            q = np.quantile(sample, [.025, .5, .975])
            summaries.append({"model": name, "metric": metric, "empirical_training_statistic": empirical[metric],
                              "simulation_q025": q[0], "simulation_median": q[1], "simulation_q975": q[2],
                              "empirical_inside_reference_range": bool(q[0] <= empirical[metric] <= q[2]),
                              "population_target_defined_fitted_law": bool(defined), "simulation_interpretation": interpretation})
    return pd.concat(detail, ignore_index=True), pd.DataFrame(summaries)


def comprehensive_table(results, frequency, simulated):
    records = []
    horizon = max(LAGS[frequency])
    for name, result in results.items():
        s, p = result["summary"], result["summary"]["properties"]
        tests = result["residual_tests"]
        def pv(test, series):
            return float(tests[(tests.test == test) & (tests.series == series) & (tests.lag == horizon)].p_value_approx.iloc[0])
        nic = result["nic_distances"]
        primary = nic[np.isclose(nic.bin_width, PRIMARY_WIDTH[frequency])].iloc[0]
        row = {"model": name, "innovation_law": "Student-t" if "-t" in name else "Gaussian",
               "nobs": s["nobs"], "n_free_parameters": s["n_free_parameters"],
               "log_likelihood": s["log_likelihood_decimal"], "aic": s["aic"], "bic": s["bic"],
               "persistence": p["persistence_measure"], "persistence_definition": p["persistence_definition"],
               "strict_stationarity": p["strict_stationarity"], "covariance_stationarity": p["covariance_stationarity"],
               "fourth_moment_exists": p["fourth_moment_exists"],
               "unconditional_variance": p["unconditional_variance"], "variance_status": p["variance_status"],
               "unconditional_pearson_kurtosis": p["unconditional_pearson_kurtosis"], "kurtosis_status": p["kurtosis_status"],
               "lb_z_p": pv("Ljung-Box", "z_t"), "lb_squared_z_p": pv("Ljung-Box", "z_t_squared"),
               "lb_abs_z_p": pv("Ljung-Box", "abs_z_t"), "arch_lm_p": pv("ARCH-LM", "z_t"),
               "engle_ng_joint_p": float(result["engle_ng_tests"].loc[result["engle_ng_tests"].test == "joint_sign_size_bias", "p_value_approx"].iloc[0]),
               "nic_weighted_mse": primary.weighted_mse, "nic_unweighted_mse": primary.unweighted_mse,
               "nic_common_center_weighted_mse": primary.common_center_weighted_mse,
               "asymmetric_leverage_response": p["asymmetric_leverage_response"],
               "residual_pearson_kurtosis": s["distribution"]["pearson_kurtosis"],
               "distribution_pit_ks_distance": result["distribution_fit"]["pit_ks_distance_descriptive"],
               "converged": s["optimizer"]["success"]}
        for parameter in ("mu", "omega", "alpha[1]", "gamma[1]", "beta[1]", "nu"):
            pt = result["parameter_table"].set_index("parameter")
            for column, suffix in (("estimate", "estimate"), ("robust_std_error", "robust_se"), ("p_value_two_sided_normal", "p_value")):
                row[f"{parameter}_{suffix}"] = float(pt.loc[parameter, column]) if parameter in pt.index else None
        for metric in ("max_abs_return_acf", "abs_return_acf_1", "sample_pearson_kurtosis", "leverage_correlation_1", "abs_return_acf_horizon"):
            cell = simulated[(simulated.model == name) & (simulated.metric == metric)].iloc[0]
            for quantile in ("q025", "median", "q975"):
                row[f"simulation_{metric}_{quantile}"] = float(cell[f"simulation_{quantile}"])
            row[f"population_{metric}_defined"] = bool(cell.population_target_defined_fitted_law)
        records.append(row)
    table = pd.DataFrame(records)
    table["delta_aic"] = table.aic - table.aic.min()
    table["delta_bic"] = table.bic - table.bic.min()
    return table


def save_figures(frequency, dates, results, original_bins, nic_summary):
    directory = FIGURES / frequency
    directory.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                         "savefig.dpi": 180, "pdf.fonttype": 42})
    def save(fig, name):
        for extension in ("pdf", "png"):
            fig.savefig(directory / f"{name}.{extension}", bbox_inches="tight",
                        metadata={"CreationDate": None, "ModDate": None} if extension == "pdf" else None)
        plt.close(fig)
    fig, ax = plt.subplots(figsize=(12, 4), layout="constrained")
    for name, result in results.items():
        ax.plot(dates, np.sqrt(result["h"]), color=ALL_COLORS[name], linewidth=.75,
                linestyle="-" if "-t" in name else "--", alpha=1 if "-t" in name else .6, label=name)
    ax.set(title=f"Safran {frequency}: final conditional volatility comparison",
           xlabel="Return end date", ylabel="Conditional standard deviation (decimal return)")
    ax.xaxis.set_major_locator(mdates.YearLocator(2)); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(ncol=4, frameon=False); ax.grid(alpha=.2)
    save(fig, "conditional_volatility_comparison")

    fig, axes = plt.subplots(3, len(results), figsize=(2.25*len(results), 7.5), sharex=True)
    band = 1.96 / np.sqrt(len(dates))
    for row, (series, label) in enumerate((("z_t", r"$z_t$"), ("z_t_squared", r"$z_t^2$"), ("abs_z_t", r"$|z_t|$"))):
        limit = max(1.6*band, max(abs(r["acf"].loc[(r["acf"].series == series) & (r["acf"].lag > 0), "acf"]).max() for r in results.values())*1.2)
        for col, (name, result) in enumerate(results.items()):
            values = result["acf"][(result["acf"].series == series) & (result["acf"].lag > 0)]
            ax = axes[row, col]; ax.vlines(values.lag, 0, values.acf, color=ALL_COLORS[name], linewidth=.85)
            ax.axhline(0, color=".4", linewidth=.5); ax.axhspan(-band, band, color=".5", alpha=.13)
            ax.set(ylim=(-limit, limit), title=f"{name}: {label}", xlabel="Lag" if row == 2 else "")
    fig.suptitle(f"Safran {frequency}: standardized residual ACFs\nShading: pointwise iid reference, ignoring fitted-filter uncertainty")
    fig.tight_layout(); save(fig, "residual_acf_comparison")

    columns = 3 if frequency == "daily" else 4
    fig, axes = plt.subplots(2, columns, figsize=(3.6*columns, 7.2))
    for ax, (name, result) in zip(axes.flat, results.items()):
        law = innovation_distribution(result["parameters"].get("nu"))
        n = len(dates); q = law.ppf((np.arange(1, n+1)-.375)/(n+.25))
        ax.scatter(q, np.sort(result["z"]), s=4, alpha=.55, color=ALL_COLORS[name])
        limits = [min(q.min(), result["z"].min()), max(q.max(), result["z"].max())]
        ax.plot(limits, limits, color=".4", linewidth=.7)
        law_label = "normal" if "-t" not in name else f"standardized t, nu={result['parameters']['nu']:.2f}"
        ax.set(title=f"{name}\n{law_label}", xlabel="Fitted-distribution quantile", ylabel="Standardized residual")
        ax.grid(alpha=.2)
    fig.suptitle(f"Safran {frequency}: distribution-specific Q-Q plots (fitted parameters)")
    fig.tight_layout(); save(fig, "distribution_qq_comparison")

    primary = original_bins[np.isclose(original_bins.bin_width, PRIMARY_WIDTH[frequency]) & (original_bins.n_obs > 0)]
    full = float(max(abs(original_bins.bin_left.min()), abs(original_bins.bin_right.max())))
    fig, axes = plt.subplots(2, 2, figsize=(12, 9.5))
    for row in range(2):
        for col, extent in enumerate((full, nic_summary["central_plot_limit"])):
            ax = axes[row, col]; x = np.linspace(-extent, extent, 601)
            for name, result in results.items():
                if row == 0:
                    ax.plot(x, fixed_nic(result["base"], result["parameters"], x, nic_summary["reference_h_median"]),
                            color=ALL_COLORS[name], linewidth=1.1, linestyle="-" if "-t" in name else "--", label=name)
                else:
                    bins = result["nic_bins"]
                    bins = bins[np.isclose(bins.bin_width, PRIMARY_WIDTH[frequency]) & (bins.n_obs > 0) & (abs(bins.bin_midpoint) <= extent+1e-12)]
                    ax.plot(bins.bin_midpoint, bins.model_bin_average, linestyle="none", marker="^" if "-t" in name else "x",
                            color=ALL_COLORS[name], markersize=4, label=name)
            for sparse, face in ((False, "black"), (True, "white")):
                bins = primary[(abs(primary.bin_midpoint) <= extent+1e-12) & ((primary.n_obs < 20) == sparse)]
                bars = bins[bins.conventional_se.notna()]
                ax.errorbar(bars.bin_midpoint, bars.empirical_mean_epsilon_t_squared, yerr=2*bars.conventional_se,
                            fmt="o", color="black", mfc=face, markersize=3.5, capsize=2, elinewidth=.7, zorder=6,
                            label="Empirical +/-2 SE" if not sparse else "Sparse empirical (n<20)")
                single = bins[bins.conventional_se.isna()]
                ax.plot(single.bin_midpoint, single.empirical_mean_epsilon_t_squared, "o", color="black", mfc=face, markersize=3.5)
            ax.axvline(0, color=".6", linewidth=.5); ax.grid(alpha=.2)
            ax.set(title=("Fixed common variance" if row == 0 else "Varying-state bin averages") + (": full range" if col == 0 else ": central view"),
                   xlabel=r"Common reference innovation $\epsilon_{t-1}$ (decimal)",
                   ylabel="Squared return / variance (decimal squared)", xlim=(-extent*1.04, extent*1.04))
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=5, bbox_to_anchor=(.5, .95), frameon=False)
    fig.suptitle(f"Safran {frequency}: final comparative news impact\nCommon h*={nic_summary['reference_h_median']:.6g}; bin width={PRIMARY_WIDTH[frequency]:g}", y=.995)
    fig.tight_layout(rect=(0, .035, 1, .87))
    fig.text(.5, .008, "Original empirical points/bins unchanged. All tails retained. Fixed curves and bin averages condition differently.", ha="center")
    save(fig, "news_impact_comparison")


def write_report(outputs, path):
    lines = ["# Part II: final Gaussian and Student-t comparison", "",
             "The final candidate set contains six daily and eight weekly models. Only six new Student-t specifications are estimated; all eight Gaussian fits and their simulation results are reused unchanged. No AR extension, broader search, holdout analysis or Part III calculation is performed.", "",
             "## Estimation and comparable likelihoods", "",
             "All models use the same saved training observations, constant mean, fixed training backcast, decimal-return likelihood convention and previously specified diagnostic horizons. Internally y=100*r; log L_r=log L_y+n*log(100). Means divide by 100, linear variance intercepts by 10000. EGARCH omega_r=omega_y-2*(1-beta)*log(100), with the full cross-beta covariance Jacobian. Student nu is estimated jointly and uses arch's numerical bounds [2.05,500], which enforce nu>2; proximity to a bound is reported. Student-t is standardized to unit variance, with scale sqrt((nu-2)/nu) relative to an ordinary t random variable. All criteria count nu as a free parameter. Exact IGARCH-t uses beta=1-alpha, four free parameters including mean and nu, and the same GARCH engine/backcast as its unrestricted parent. Its covariance is estimated in the restricted free parameterization; reported beta is derived. Weekly likelihood nesting is explicitly verified. Multiple deterministic starts concern numerical reliability within the prescribed models, not additional specification search.", "",
             "Gaussian fits are Gaussian QML with their previously reported sandwich covariance. Student fits are conditional maximum likelihood under the maintained standardized-t density, otherwise pseudo-ML. The reported robust sandwich uses Student likelihood scores and curvature. It does not import Gaussian QML's conditional-variance consistency: under density misspecification, Student pseudo-ML can estimate a different scale/dynamics, and sandwich covariance does not repair inconsistency, filter invertibility, nonstandard integrated/boundary inference or failed regularity. Normal Wald p-values are conventional approximations. No zero-null Wald p-value is reported for nu, since zero is inadmissible; Gaussianity is the nu=infinity limit. AIC/BIC are conventional likelihood comparisons, not calibrated proof of model truth or boundary-aware selection.", "",
             "EGARCH deliberately retains arch's Gaussian centering constant c_N=sqrt(2/pi) in estimation, initialization, NICs and simulations. This is a documented alternative parameterization, not an assumption that E_t|Z| equals c_N. For standardized t, c_t=sqrt(nu-2)*Gamma((nu-1)/2)/(sqrt(pi)*Gamma(nu/2)). The equivalent t-centered intercept is omega_tcenter=omega_arch+alpha*(c_t-c_N). Its estimate and robust delta-method SE include alpha/nu cross-covariances and are saved in models.json. The identical likelihood/paths are obtained with a centered recursion and the corresponding presample centering correction; blindly changing c_N without the intercept/presample adjustment would change the fit.", "",
             "## Strict stationarity and distribution-specific moments", "",
             "For GARCH/GJR under symmetric unit-variance t innovations, positivity requires omega>0, beta>=0, alpha>=0, alpha+gamma>=0. A(Z)=beta+(alpha+gamma*I(Z<0))*Z^2. Strict causal stationarity uses E log A<0 (quadrature under the fitted t law). Finite variance uses p=alpha+beta+gamma/2<1 and equals omega/(1-p). If nu>4, kappa_Z=3*(nu-2)/(nu-4); a finite fourth return moment further requires q=beta^2+2*beta*(alpha+gamma/2)+kappa_Z*(alpha^2+alpha*gamma+gamma^2/2)<1. Then return kurtosis is kappa_Z*(1-p^2)/(1-q). Nu<=4 precludes a finite fourth return moment even if variance exists. Exact IGARCH can be strictly stationary while its stationary unconditional variance is infinite; kurtosis is then undefined.", "",
             "EGARCH-t log variance can be strictly stationary when |beta|<1 since nu>2 ensures the relevant log-shock moment. Return moments additionally require exponential moments: E[h^s]=exp(s*omega/(1-beta))*product_j E exp(s*beta^j*g(Z)), g(Z)=alpha*(|Z|-c_N)+gamma*Z. Student polynomial tails make each exponential expectation divergent whenever s*beta^j*(alpha+gamma)>0 or s*beta^j*(alpha-gamma)>0. For nonnegative beta, alpha+|gamma|>0 therefore makes all positive h moments infinite, despite unit-variance Z and strict stationarity. Negative beta also requires checking alternating signs. The code checks these tail slopes explicitly, rather than substituting Gaussian moment formulas. With infinite E h, unconditional return variance is infinite, kurtosis/covariance ACFs are undefined, and finite simulation statistics cannot validate finite population moments. Exceptional bounded-shock/constant-log-variance cases are handled separately. All conditions concern fitted maintained-law point estimates, not proven Safran moments.", "",
             "## Comparable diagnostics, NICs and simulations", "",
             "Keep daily Ljung-Box/ARCH horizons 5/10/20 and weekly 4/8/12, ACF lags 40/26, and the previous conventional Engle-Ng regressions. All these fitted-residual p-values are preliminary: filter estimation, moment/dependence requirements, heavy tails and multiplicity are not calibrated by a sandwich parameter covariance. Distribution Q-Q plots compare Student standardized residuals with their own fitted standardized-t law. PIT KS/CvM distances, empirical/fitted quantiles and 1% tail counts are descriptive; no ordinary KS/CvM p-value is reported with estimated parameters. A good-looking t Q-Q plot does not establish iid innovations or validate the variance recursion.", "",
             "Reuse original empirical NIC points, baseline-centered innovations, bin boundaries/counts, all pairs and three widths, with the same baseline-median reference variance. Fixed-state curves and fitted varying-state bin averages are shown separately. Distance is sum(n_bin/N)*(empirical_bin-average_fitted_h_bin)^2, plus an unweighted occupied-bin mean. Empty bins have zero weight; sparse occupied bins remain. A mean-centering sensitivity adds (mu_model-mu_baseline)^2 to model bin means. No loss uses the fixed-state curve. Conventional empirical +/-2 SE bars ignore dependence, estimated parameters, bin bias and heavy-tail issues. Distances are descriptive in-sample losses, not uncertainty-calibrated rankings.", "",
             "Student simulations use 500 paths and 3000 warmup observations by default, sample-matched lengths, common finite initial baseline-median variance and common uniforms obtained from the earlier seeded Gaussian draws (20261221/20261222). Each fitted t inverse CDF supplies that model's innovations, without truncation. All paths are retained; any numerical non-finiteness raises an explicit failure, never a silently clipped/deleted path. All Gaussian simulation outputs are reused. Finite-start/warmup summaries are labeled separately from population targets whenever second/fourth moments fail. Quantile ranges describe fixed-parameter Monte Carlo behavior, not fit-test p-values or parameter-uncertainty intervals. Raw returns include each fitted mean; sample variance/kurtosis and linear ACF center internally, while absolute/squared-return ACF and leverage correlation use raw returns. Moment-target flags conservatively require finite fourth moments for squared-return ACF/kurtosis/leverage correlations.", "",
             "## Weekly lag-one conditional-mean investigation", "",
             "Test zero lag-one covariance using centered adjacent products g_t=(r_t-rbar)*(r_(t-1)-rbar). Estimate the long-run variance of g with Bartlett HAC, primary bandwidth floor(4*(m/100)^(2/9)) and sensitivities 0/4/8/12, m=n-1. Bandwidth zero is heteroskedasticity-only robust; positive bandwidths also allow dependence in the products. The sample ACF uses the same full-sample centered denominator as before. Under H0 the denominator's estimation has no first-order contribution, and mean estimation has zero population derivative. The normal statistic tests a covariance moment without estimating an AR(1) mean equation. Validity still requires a suitable CLT, finite adjacent-product variance and sufficiently weak dependence; heavy tails/structural changes can invalidate it. Apply the same screens to every weekly fitted z; those additionally ignore filter-parameter estimation, so they are preliminary. No multiplicity correction or automatic AR decision is claimed.", ""]
    for f, results, table, simulated, metadata, nesting in outputs:
        names = list(results)
        lines += [f"## {f.title()}: comprehensive comparative table", "",
                  f"Training: {metadata['n_train']} returns, {metadata['train_start']} through {metadata['train_end']}. Residual horizon shown: {max(LAGS[f])}. Parameter parentheses are robust SEs. nu='--' denotes Gaussian. Finite-law moment values are decimal return squared; statuses distinguish infinite from missing.", "",
                  "| Quantity / criterion | " + " | ".join(names) + " |",
                  "| --- | " + " | ".join(["---:"]*len(names)) + " |"]
        for parameter in ("mu", "omega", "alpha[1]", "gamma[1]", "beta[1]", "nu"):
            cells = []
            for name in names:
                pt = results[name]["parameter_table"].set_index("parameter")
                cells.append(f"{pt.loc[parameter,'estimate']:.5g} ({pt.loc[parameter,'robust_std_error']:.3g})" if parameter in pt.index else "--")
            lines.append("| "+parameter+" | "+" | ".join(cells)+" |")
        c = table.set_index("model")
        fields = [("Log likelihood", "log_likelihood", ".4f"), ("1. AIC", "aic", ".4f"), ("2. BIC", "bic", ".4f"),
                  ("Persistence (model-specific)", "persistence", ".6f"), ("Strict stationarity", "strict_stationarity", ""),
                  ("Covariance stationarity", "covariance_stationarity", ""), ("Finite fourth moment", "fourth_moment_exists", ""),
                  ("Unconditional variance", "unconditional_variance", ".6g"), ("Variance status", "variance_status", ""),
                  ("Unconditional Pearson kurtosis", "unconditional_pearson_kurtosis", ".5g"), ("Kurtosis status", "kurtosis_status", ""),
                  ("3. LB z p", "lb_z_p", ".4g"), ("3. LB squared z p", "lb_squared_z_p", ".4g"),
                  ("3. LB absolute z p", "lb_abs_z_p", ".4g"), ("3. ARCH-LM p", "arch_lm_p", ".4g"),
                  ("3. Engle-Ng joint p", "engle_ng_joint_p", ".4g"), ("3. Fitted-law PIT KS distance", "distribution_pit_ks_distance", ".4g"),
                  ("4. NIC weighted MSE", "nic_weighted_mse", ".5g"), ("4. NIC unweighted MSE", "nic_unweighted_mse", ".5g"),
                  ("5. Model leverage response", "asymmetric_leverage_response", ""), ("Converged", "converged", "")]
        for label, key, fmt in fields:
            cells = ["--" if pd.isna(c.loc[name,key]) else format(c.loc[name,key],fmt) for name in names]
            lines.append("| "+label+" | "+" | ".join(cells)+" |")
        for metric in ("max_abs_return_acf", "abs_return_acf_1", "sample_pearson_kurtosis", "leverage_correlation_1", "abs_return_acf_horizon"):
            sub = simulated[simulated.metric == metric].set_index("model")
            cells = [f"{sub.loc[name,'simulation_median']:.4g} [{sub.loc[name,'simulation_q025']:.3g},{sub.loc[name,'simulation_q975']:.3g}]" for name in names]
            lines.append(f"| 5. {metric}; observed {sub.empirical_training_statistic.iloc[0]:.4g} | "+" | ".join(cells)+" |")
        lines += ["", "Simulation cells are median [2.5%,97.5%]; undefined population targets remain finite-sample descriptions. Full quantiles, target flags, parameters/p-values/covariances and every diagnostic horizon are saved in CSV/JSON. EGARCH omega uses arch's Gaussian-centering convention; equivalent Student-centered intercepts and SEs are in models.json. Derived IGARCH beta does not add a free parameter.", ""]
        if nesting:
            lines += ["Weekly Student likelihood nesting: `"+json.dumps(nesting)+"`.", ""]
    lines += ["## References", ""]+[f"- [{name}]({url})" for name,url in REFERENCES.items()]
    path.write_text("\n".join(lines)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulations", type=int, default=500)
    parser.add_argument("--burn-in", type=int, default=3000)
    args = parser.parse_args()
    # Gaussian simulations are reused, so require their original configuration.
    if args.simulations != 500 or args.burn_in != 3000:
        parser.error("The final comparison reuses the saved 500-path/3000-warmup Gaussian simulations")
    base = ROOT / "results" / "part2"
    source_files = list((base / "comparison").rglob("*")) + [base / "run_manifest.json", base / "nic_manifest.json"]
    source_files += [base/f/file for f in ("daily", "weekly") for file in
                     ("parameters.csv", "model_summary.json", "training_fitted.csv", "nic/pairs.csv", "nic/bins.csv", "nic/summary.json")]
    source_files = sorted(p for p in source_files if p.is_file())
    before = {str(p.relative_to(ROOT)): sha256(p) for p in source_files}
    guard = {"active": True, "original_data_opens_blocked": True, "previous_result_figure_writes_blocked": True}
    def audit(event, arguments):
        if event != "open" or not guard["active"] or not isinstance(arguments[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(arguments[0])).resolve()
        mode, flags = arguments[1:3]
        if p == ROOT/"data" or ROOT/"data" in p.parents:
            raise RuntimeError("Final analysis must never open original data/holdout files")
        writing = (isinstance(mode,str) and any(c in mode for c in "wax+")) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        protected = ((base in p.parents and OUTPUT not in p.parents) or
                     (ROOT/"figures"/"part2" in p.parents and FIGURES not in p.parents))
        if writing and protected:
            raise RuntimeError("Final analysis cannot overwrite previous Part II artifacts")
    sys.addaudithook(audit)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    outputs = []
    try:
        for frequency in ("daily", "weekly"):
            pairs, baseline_parameters, h_star, metadata = read_baseline(base/frequency, frequency)
            saved = pd.read_csv(base/frequency/"training_fitted.csv", float_precision="round_trip")
            returns = saved[metadata["return_column"]].to_numpy()
            results = load_gaussian(frequency)
            fits, attempts, nesting = fit_student_candidates(returns, results, metadata["backcast_variance_decimal"], frequency)
            bins = pd.read_csv(base/frequency/"nic/bins.csv", float_precision="round_trip")
            nic_summary = json.loads((base/frequency/"nic/summary.json").read_text())
            for name, fit in fits.items():
                r = evaluate_student(name, fit, returns, metadata["backcast_variance_decimal"], frequency)
                r["nic_bins"], r["nic_distances"] = compare_nic(r["base"], r["parameters"], r["h"], baseline_parameters["mu"], pairs, bins, h_star)
                r["nic_bins"]["model"] = name; r["nic_distances"]["model"] = name
                results[name] = r
                print(frequency, name, "logL", r["summary"]["log_likelihood_decimal"], "AIC", r["summary"]["aic"],
                      "BIC", r["summary"]["bic"], "nu", r["parameters"]["nu"], flush=True)
            distributions, quantiles = [], []
            for name, result in results.items():
                result["distribution_fit"], quantile = distribution_fit(result["z"], result["parameters"].get("nu"))
                result["summary"]["fitted_distribution_diagnostics"] = result["distribution_fit"]
                distributions.append({"model": name, **result["distribution_fit"]})
                quantiles.append(quantile.assign(model=name))
            detailed, simulated_t = student_simulations(results, returns, frequency, h_star, args.simulations, args.burn_in)
            old_sim = pd.read_csv(base/"comparison"/frequency/"stylized_facts.csv", float_precision="round_trip")
            old_sim = old_sim.rename(columns={"population_target_defined_gaussian": "population_target_defined_fitted_law"})
            simulated = pd.concat([old_sim, simulated_t], ignore_index=True)
            comparison = comprehensive_table(results, frequency, simulated)
            directory = OUTPUT/frequency; directory.mkdir(parents=True, exist_ok=True)
            tables = {"model_comparison": comparison, "distribution_fit": pd.DataFrame(distributions),
                      "distribution_quantiles": pd.concat(quantiles, ignore_index=True), "stylized_facts": simulated,
                      "student_simulation_statistics": detailed,
                      "student_fitted_paths": pd.concat([pd.DataFrame({"model": name, "date": saved[metadata["date_column"]],
                           "return": returns, "conditional_mean": results[name]["parameters"]["mu"],
                           "epsilon_t": results[name]["epsilon"], "h_t": results[name]["h"],
                           "sigma_t": np.sqrt(results[name]["h"]), "z_t": results[name]["z"]}) for name in fits], ignore_index=True)}
            for label in ("parameter_table", "residual_tests", "engle_ng_tests", "acf", "nic_bins", "nic_distances"):
                tables["parameters" if label == "parameter_table" else label] = pd.concat([r[label].assign(model=name) for name,r in results.items()],ignore_index=True)
            tables["student_engle_ng_coefficients"] = pd.concat([results[name]["engle_ng_coefficients"].assign(model=name) for name in fits],ignore_index=True)
            if frequency == "weekly":
                tables["lag_one_robust_tests"] = pd.concat([robust_lag_one(returns,"weekly_return")]+[
                    robust_lag_one(r["z"],name) for name,r in results.items()],ignore_index=True)
            for name, table in tables.items():
                table.to_csv(directory/f"{name}.csv",index=False,float_format="%.17g")
            write_json(directory/"models.json",{name:r["summary"] for name,r in results.items()})
            write_json(directory/"student_optimizer_attempts.json",attempts)
            write_json(directory/"verification.json",{"n_train":len(returns),"train_start":metadata["train_start"],
                       "train_end":metadata["train_end"],"n_nic_pairs":len(pairs),"common_h_star":h_star,"student_nesting":nesting,
                       "new_student_models":list(fits),"Gaussian_results_reused_without_refitting":True})
            save_figures(frequency,pd.to_datetime(saved[metadata["date_column"]]),results,bins,nic_summary)
            outputs.append((frequency,results,comparison,simulated,metadata,nesting))
        after = {str(p.relative_to(ROOT)):sha256(p) for p in source_files}
        if before != after:
            raise RuntimeError("A saved input/Gaussian output changed")
        write_report(outputs, OUTPUT/"numerical_report.md")
        code = [Path(__file__), ROOT/"scripts/part2_student_models.py", ROOT/"scripts/part2_volatility_models.py",
                ROOT/"scripts/compare_part2_models.py", ROOT/"scripts/part2_news_impact.py", ROOT/"scripts/fit_part2_garch.py"]
        write_json(OUTPUT/"manifest.json",{"python":platform.python_version(),
                   "packages":{n:importlib.metadata.version(n) for n in ("arch","numpy","pandas","scipy","statsmodels","matplotlib")},
                   "source_sha256":before,"code_sha256":{str(p.relative_to(ROOT)):sha256(p) for p in code},
                   "models":{f:list(MODELS)+list(STUDENT_MODELS[f]) for f in ("daily","weekly")},
                   "new_models_estimated":6,"Gaussian_models_refitted":0,"diagnostic_horizons":LAGS,
                   "simulation_seed":SEED,"simulations":args.simulations,"warmup":args.burn_in,
                   "previous_inputs_unchanged":True,"holdout_read_or_used":False,"runtime_guard":{k:v for k,v in guard.items() if k != "active"},
                   "student_nu_library_bounds":[2.05,500.],"references":REFERENCES})
    finally:
        guard["active"] = False
    print("Final comparison complete:",OUTPUT/"numerical_report.md",flush=True)


if __name__ == "__main__":
    main()

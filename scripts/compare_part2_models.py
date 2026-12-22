"""Compare four prespecified Gaussian-QML models on saved Part II training data.

No original data/holdout files are read. Baseline/NIC artifacts are immutable.
Run with the existing requirements-part2.txt environment. The companion module
implements exact IGARCH and model-specific transformations/moment conditions.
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
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.tsa.stattools import acf

try:
    from .fit_part2_garch import ACF_LAGS, DIAGNOSTIC_LIMITATIONS, LAGS, preliminary_tests
    from .part2_news_impact import PRIMARY_WIDTH, read_baseline
    from .part2_volatility_models import (
        MODELS, OPTIONS, SCALE, NORMAL_ABS_MEAN, decimal_parameters, fit_candidates,
        fixed_nic, gaussian_properties, recursive_path,
    )
except ImportError:
    from fit_part2_garch import ACF_LAGS, DIAGNOSTIC_LIMITATIONS, LAGS, preliminary_tests
    from part2_news_impact import PRIMARY_WIDTH, read_baseline
    from part2_volatility_models import (
        MODELS, OPTIONS, SCALE, NORMAL_ABS_MEAN, decimal_parameters, fit_candidates,
        fixed_nic, gaussian_properties, recursive_path,
    )


ROOT = Path(__file__).resolve().parents[1]
COLORS = dict(zip(MODELS, ("#286090", "#858585", "#d07025", "#3b9468")))
SEED = 20261221
REFERENCES = {
    "arch EGARCH equation": "https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.EGARCH.html",
    "arch robust covariance": "https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html",
    "Engle and Ng (1993), section II": "https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x",
    "Bollerslev, Engle and Nelson (1994), sections 1.3 and 3": "https://public.econ.duke.edu/~boller/Published_Papers/ben_hand_94.pdf",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def engle_ng(epsilon, z):
    """Conventional auxiliary regressions, without score/filter corrections.

    Individual tests use separate regressions. The joint statistic is n*R^2
    for the three regressors together. All p-values are preliminary screens.
    Lagged raw innovations are used, matching the size-bias variables in
    Engle-Ng; standardizing these regressors would define a different screen.
    """
    lag = epsilon[:-1]
    negative = (lag < 0).astype(float)
    regressors = {"sign_bias": negative, "negative_size_bias": negative * lag,
                  "positive_size_bias": (1 - negative) * lag}
    target = z[1:]**2
    records, coefficients = [], []
    for name, x in regressors.items():
        fit = sm.OLS(target, sm.add_constant(x, has_constant="add")).fit()
        records.append({"test": name, "statistic": float(fit.tvalues[1]),
                        "p_value_approx": float(fit.pvalues[1]), "reference": "Student t, conventional OLS",
                        "reference_df": float(fit.df_resid), "n_effective": len(target)})
    joint = sm.OLS(target, sm.add_constant(np.column_stack(list(regressors.values())), has_constant="add")).fit()
    lm = len(target) * joint.rsquared
    records.append({"test": "joint_sign_size_bias", "statistic": float(lm),
                    "p_value_approx": float(stats.chi2.sf(lm, 3)), "reference": "chi-square, n*R^2",
                    "reference_df": 3., "n_effective": len(target)})
    for i, name in enumerate(("intercept", *regressors)):
        coefficients.append({"parameter": name, "estimate": joint.params[i], "conventional_se": joint.bse[i],
                             "t_statistic": joint.tvalues[i], "p_value_approx": joint.pvalues[i]})
    return pd.DataFrame(records), pd.DataFrame(coefficients)


def residual_distribution(z):
    jb = stats.jarque_bera(z)
    return {"mean": float(np.mean(z)), "second_moment": float(np.mean(z**2)),
            "skewness": float(stats.skew(z, bias=False)),
            "pearson_kurtosis": float(stats.kurtosis(z, fisher=False, bias=False)),
            "jarque_bera_statistic": float(jb.statistic), "jarque_bera_p_value_approx": float(jb.pvalue)}


def compare_nic(name, parameters, h, baseline_mu, pairs, bins, reference_h):
    """Keep every observed pair, empirical value and bin boundary fixed."""
    x = pairs.epsilon_lag.to_numpy()
    model_variance = h[1:]
    mean_shift_squared = (parameters["mu"] - baseline_mu)**2
    records, distances = [], []
    for width, table in bins.groupby("bin_width", sort=False):
        assigned = np.zeros(len(x), dtype=int)
        for row in table.itertuples():
            selected = ((x >= row.bin_left)
                        & ((x <= row.bin_right) if row.right_endpoint_inclusive else (x < row.bin_right)))
            if int(selected.sum()) != row.n_obs:
                raise RuntimeError("A saved NIC bin no longer matches the identical training observations")
            assigned += selected
            average = float(np.mean(model_variance[selected])) if row.n_obs else np.nan
            records.append({
                "model": name, "bin_width": width, "bin_id": row.bin_id,
                "bin_left": row.bin_left, "bin_right": row.bin_right, "bin_midpoint": row.bin_midpoint,
                "n_obs": row.n_obs, "empirical_mean": row.empirical_mean_epsilon_t_squared,
                "conventional_se": row.conventional_se, "model_bin_average": average,
                "mean_shift_squared": mean_shift_squared,
                "common_center_second_moment_bin_average": average + mean_shift_squared,
                "fixed_state_nic_at_midpoint": float(fixed_nic(name, parameters, row.bin_midpoint, reference_h)),
            })
        if not (assigned == 1).all():
            raise RuntimeError("NIC pairs were omitted or duplicated")
        current = pd.DataFrame(records)
        current = current[np.isclose(current.bin_width, width) & (current.n_obs > 0)]
        error = current.empirical_mean - current.model_bin_average
        centered_error = error - mean_shift_squared
        distances.append({
            "model": name, "bin_width": width, "n_pairs": len(x), "n_occupied_bins": len(current),
            "weighted_mse": float(np.average(error**2, weights=current.n_obs)),
            "unweighted_mse": float(np.mean(error**2)),
            "common_center_weighted_mse": float(np.average(centered_error**2, weights=current.n_obs)),
            "common_center_unweighted_mse": float(np.mean(centered_error**2)),
        })
    return pd.DataFrame(records), pd.DataFrame(distances)


def path_statistics(epsilon, horizon):
    """Same finite-sample statistics for observed returns and all simulated paths.

    Input is n_observations x n_paths. Finite path statistics are computable
    even when their corresponding population moments do not exist.
    """
    values = np.asarray(epsilon)
    if values.ndim == 1:
        values = values[:, None]
    n = len(values)
    def correlation(a, b):
        a = a - a.mean(axis=0)
        b = b - b.mean(axis=0)
        return np.sum(a * b, axis=0) / np.sqrt(np.sum(a**2, axis=0) * np.sum(b**2, axis=0))
    def lag_acf(v, lag):
        centered = v - v.mean(axis=0)
        return np.sum(centered[lag:] * centered[:-lag], axis=0) / np.sum(centered**2, axis=0)
    centered = values - values.mean(axis=0)
    second = np.mean(centered**2, axis=0)
    return {
        "sample_variance": second,
        "return_acf_1": lag_acf(values, 1),
        "max_abs_return_acf": np.max(np.array([np.abs(lag_acf(values, lag)) for lag in range(1, horizon + 1)]), axis=0),
        "abs_return_acf_1": lag_acf(np.abs(values), 1),
        "abs_return_acf_horizon": lag_acf(np.abs(values), horizon),
        "squared_return_acf_1": lag_acf(values**2, 1),
        "squared_return_acf_horizon": lag_acf(values**2, horizon),
        "sample_pearson_kurtosis": np.mean(centered**4, axis=0) / second**2,
        "leverage_correlation_1": correlation(values[:-1], values[1:]**2),
    }


def simulate_paths(name, parameters, gaussian_draws, initial_h, burn):
    """Finite initial h for every model, with shared Gaussian draws per frequency.

    For IGARCH, discarded warmup updates do NOT produce a finite-variance
    stationary draw; all retained statistics remain finite-start descriptions.
    """
    p = parameters
    n_total, n_paths = gaussian_draws.shape
    output = np.empty((n_total - burn, n_paths))
    h = np.full(n_paths, initial_h)
    log_h = np.log(h)
    previous_z = np.zeros(n_paths)
    for t, z in enumerate(gaussian_draws):
        if t:
            if name == "EGARCH":
                log_h = (p["omega"] + p["beta[1]"] * log_h
                         + p["alpha[1]"] * (np.abs(previous_z) - NORMAL_ABS_MEAN)
                         + p["gamma[1]"] * previous_z)
                h = np.exp(log_h)
            else:
                h = p["omega"] + (p["beta[1]"] + (p["alpha[1]"]
                     + p.get("gamma[1]", 0.) * (previous_z < 0)) * previous_z**2) * h
        epsilon = np.sqrt(h) * z
        if not (np.isfinite(h).all() and (h > 0).all() and np.isfinite(epsilon).all()):
            raise RuntimeError(f"Non-finite {name} simulation; do not silently clip or omit paths")
        if t >= burn:
            output[t - burn] = epsilon
        previous_z = z
    return output


def stylized_fact_comparison(results, empirical_returns, frequency, h_star, simulations, burn):
    horizon = max(LAGS[frequency])
    observed = {key: float(value[0]) for key, value in path_statistics(empirical_returns, horizon).items()}
    rng = np.random.default_rng(SEED + (0 if frequency == "daily" else 1))
    draws = rng.standard_normal((len(empirical_returns) + burn, simulations))
    detailed, summaries = [], []
    for name, result in results.items():
        paths = simulate_paths(name, result["parameters"], draws, h_star, burn)
        # Compare actual returns, including each fitted constant mean. Sample
        # variance, kurtosis and linear ACFs center internally; |r| and r^2 do not.
        values = path_statistics(paths + result["parameters"]["mu"], horizon)
        table = pd.DataFrame(values)
        table.insert(0, "replicate", np.arange(1, simulations + 1))
        table.insert(0, "model", name)
        table["simulation_interpretation"] = ("finite_start_no_stationary_variance" if name == "IGARCH"
                                               else "Gaussian_stationary_approximation_after_warmup")
        detailed.append(table)
        properties = result["summary"]["properties"]
        for metric, sample in values.items():
            needs_fourth = metric.startswith("squared_") or metric in ("sample_pearson_kurtosis", "leverage_correlation_1")
            population_defined = (properties["fourth_moment_gaussian"] if needs_fourth
                                  else properties["covariance_stationarity_gaussian"])
            q = np.quantile(sample, [.025, .5, .975])
            summaries.append({
                "model": name, "metric": metric, "empirical_training_statistic": observed[metric],
                "simulation_q025": q[0], "simulation_median": q[1], "simulation_q975": q[2],
                "empirical_inside_reference_range": bool(q[0] <= observed[metric] <= q[2]),
                "population_target_defined_gaussian": bool(population_defined),
                "simulation_interpretation": table.simulation_interpretation.iloc[0],
            })
    return pd.concat(detailed, ignore_index=True), pd.DataFrame(summaries), observed


def evaluate_fit(name, fit, returns, backcast, frequency):
    parameters, table, covariance = decimal_parameters(name, fit)
    epsilon, h = recursive_path(name, returns, parameters, backcast)
    fitted_h = np.asarray(fit.conditional_volatility)**2 / SCALE**2
    if not (np.isfinite(h).all() and np.all(h > 0)):
        raise RuntimeError("Invalid independent conditional variance")
    np.testing.assert_allclose(h, fitted_h, rtol=1e-9, atol=1e-14)
    z = epsilon / np.sqrt(h)
    np.testing.assert_allclose(z, np.asarray(fit.std_resid), rtol=1e-9, atol=1e-12)
    log_likelihood = float(fit.loglikelihood + len(returns) * np.log(SCALE))
    independent_ll = float(np.sum(stats.norm.logpdf(z) - .5 * np.log(h)))
    np.testing.assert_allclose(log_likelihood, independent_ll, atol=1e-8, rtol=1e-11)
    n_free = fit.num_params
    properties = gaussian_properties(name, parameters)
    joint_tests, joint_coefficients = engle_ng(epsilon, z)
    distribution = residual_distribution(z)
    residual_tests = preliminary_tests(z, frequency)
    acfs = pd.DataFrame([{"model": name, "series": label, "lag": lag, "acf": value}
                         for label, series in (("z_t", z), ("z_t_squared", z**2), ("abs_z_t", abs(z)))
                         for lag, value in enumerate(acf(series, nlags=ACF_LAGS[frequency], fft=True))])
    opt = fit.optimization_result
    warnings = covariance["covariance_warnings"].copy()
    if covariance["covariance_min_eigenvalue_scaled"] <= 0 or covariance["covariance_condition_scaled"] > 1e10:
        warnings.append("Robust covariance has a numerical conditioning/eigenvalue concern")
    if name != "EGARCH" and min(parameters["alpha[1]"], parameters["beta[1]"]) < 1e-6:
        warnings.append("A positivity boundary is close; usual Wald calibration is unreliable")
    if abs(properties["persistence_measure"]) > .99:
        warnings.append("High persistence; unconditional moments/initialization deserve caution")
    summary = {
        "model": name, "nobs": len(returns), "n_free_parameters": n_free,
        "parameters_decimal": parameters, "log_likelihood_decimal": log_likelihood,
        "aic": -2 * log_likelihood + 2 * n_free,
        "bic": -2 * log_likelihood + np.log(len(returns)) * n_free,
        "optimizer": {"method": "SLSQP", "options": OPTIONS, "success": bool(opt.success),
                      "status": int(opt.status), "message": str(opt.message), "iterations": int(opt.nit)},
        "backcast_variance_decimal": backcast,
        "recursive_variance_max_abs_error": float(np.max(np.abs(h - fitted_h))),
        "independent_log_likelihood_abs_error": abs(log_likelihood - independent_ll),
        "covariance": covariance, "properties": properties, "distribution": distribution,
        "numerical_cautions": warnings,
    }
    return {"parameters": parameters, "parameter_table": table, "epsilon": epsilon, "h": h, "z": z,
            "summary": summary, "residual_tests": residual_tests, "engle_ng_tests": joint_tests,
            "engle_ng_coefficients": joint_coefficients, "acf": acfs}


def save_figures(frequency, dates, results, original_bins, original_grid, nic_summary, directory):
    directory.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "savefig.dpi": 180, "pdf.fonttype": 42})
    def save(fig, filename):
        for extension in ("pdf", "png"):
            metadata = {"CreationDate": None, "ModDate": None} if extension == "pdf" else None
            fig.savefig(directory / f"{filename}.{extension}", bbox_inches="tight", metadata=metadata)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4), layout="constrained")
    for name, result in results.items():
        ax.plot(dates, np.sqrt(result["h"]), color=COLORS[name], linewidth=.75, label=name)
    ax.set(title=f"Safran {frequency}: fitted conditional volatility - identical training observations",
           ylabel="Conditional standard deviation (decimal return)", xlabel="Return end date")
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(ncol=4, frameon=False)
    ax.grid(alpha=.2)
    save(fig, "conditional_volatility_comparison")

    fig, axes = plt.subplots(3, 4, figsize=(13, 8), sharex=True)
    labels = (("z_t", r"$z_t$"), ("z_t_squared", r"$z_t^2$"), ("abs_z_t", r"$|z_t|$"))
    band = 1.96 / np.sqrt(len(dates))
    for row, (series, label) in enumerate(labels):
        maximum = max(max(abs(r["acf"].loc[(r["acf"].series == series) & (r["acf"].lag > 0), "acf"])) for r in results.values())
        limit = max(1.2 * maximum, 1.6 * band)
        for column, (name, result) in enumerate(results.items()):
            ax = axes[row, column]
            values = result["acf"][(result["acf"].series == series) & (result["acf"].lag > 0)]
            ax.vlines(values.lag, 0, values.acf, color=COLORS[name], linewidth=1)
            ax.axhline(0, color=".5", linewidth=.5)
            ax.axhspan(-band, band, color=".5", alpha=.12)
            ax.set(ylim=(-limit, limit), title=f"{name}: {label}", xlabel="Lag" if row == 2 else "")
    fig.suptitle(f"Safran {frequency}: standardized residual ACFs\nShading: pointwise iid reference bands, ignoring parameter estimation")
    fig.tight_layout()
    save(fig, "residual_acf_comparison")

    fig, axes = plt.subplots(2, 2, figsize=(9, 8), sharex=True, sharey=True)
    theoretical = stats.probplot(next(iter(results.values()))["z"], dist="norm", fit=False)[0]
    for ax, (name, result) in zip(axes.flat, results.items()):
        ax.scatter(theoretical, np.sort(result["z"]), s=5, alpha=.6, color=COLORS[name])
        ax.plot([theoretical.min(), theoretical.max()], [theoretical.min(), theoretical.max()], color=".35", linewidth=.8)
        ax.set(title=name, xlabel="Theoretical N(0,1) quantile", ylabel="Standardized residual")
        ax.grid(alpha=.2)
    fig.suptitle(f"Safran {frequency}: normal Q-Q comparison - identical training observations")
    fig.tight_layout()
    save(fig, "residual_qq_comparison")

    bins = original_bins[np.isclose(original_bins.bin_width, PRIMARY_WIDTH[frequency]) & (original_bins.n_obs > 0)]
    reference_h = nic_summary["reference_h_median"]
    full_limit = float(original_grid.epsilon_lag.abs().max())
    central_limit = nic_summary["central_plot_limit"]
    fig, axes = plt.subplots(2, 2, figsize=(12, 9.5))
    for row in range(2):
        for column, limit in enumerate((full_limit, central_limit)):
            ax = axes[row, column]
            selected = bins[bins.bin_midpoint.abs() <= limit + 1e-12]
            x = np.linspace(-limit, limit, 601)
            for name, result in results.items():
                if row == 0:
                    ax.plot(x, fixed_nic(name, result["parameters"], x, reference_h),
                            color=COLORS[name], linewidth=1.2, label=name)
                else:
                    means = result["nic_bins"]
                    means = means[np.isclose(means.bin_width, PRIMARY_WIDTH[frequency])
                                  & (means.n_obs > 0) & (means.bin_midpoint.abs() <= limit + 1e-12)]
                    ax.plot(means.bin_midpoint, means.model_bin_average, linestyle="none", marker="^",
                            color=COLORS[name], markersize=4, label=name)
            for sparse, face in ((False, "black"), (True, "white")):
                group = selected[(selected.n_obs < 20) == sparse]
                bars = group[group.conventional_se.notna()]
                ax.errorbar(bars.bin_midpoint, bars.empirical_mean_epsilon_t_squared,
                            yerr=2 * bars.conventional_se, fmt="o", color="black", mfc=face,
                            markersize=3.5, capsize=2, elinewidth=.7, zorder=5,
                            label="Empirical +/-2 SE" if not sparse else "Sparse empirical (n<20)")
                singletons = group[group.conventional_se.isna()]
                ax.plot(singletons.bin_midpoint, singletons.empirical_mean_epsilon_t_squared,
                        linestyle="none", marker="o", color="black", mfc=face, markersize=3.5)
            ax.set(title=("Fixed common variance" if row == 0 else "Varying-state bin averages")
                   + (": full range" if column == 0 else ": central view"),
                   xlabel=r"Common reference innovation $\epsilon_{t-1}$ (decimal)",
                   ylabel="Squared return / variance (decimal squared)", xlim=(-1.05 * limit, 1.05 * limit))
            ax.axvline(0, color=".6", linewidth=.5)
            ax.grid(alpha=.2)
    fig.tight_layout(rect=(0, .035, 1, .88))
    handles, legend = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, legend, loc="upper center", ncol=3, bbox_to_anchor=(.5, .95), frameon=False)
    fig.suptitle(f"Safran {frequency}: comparative news impact\nCommon h*={reference_h:.6g}, bin width={PRIMARY_WIDTH[frequency]:g}", y=.995)
    fig.text(.5, .008, "Empirical bins/points unchanged. All tails retained. Fixed curves and bin averages condition differently.", ha="center", fontsize=9)
    save(fig, "news_impact_comparison")


def comparison_table(results, frequency, simulated):
    rows = []
    horizon = max(LAGS[frequency])
    for name, result in results.items():
        s = result["summary"]
        tests = result["residual_tests"]
        def pvalue(test, series):
            return float(tests[(tests.test == test) & (tests.series == series) & (tests.lag == horizon)].p_value_approx.iloc[0])
        nic = result["nic_distances"]
        primary = nic[np.isclose(nic.bin_width, PRIMARY_WIDTH[frequency])].iloc[0]
        row = {"model": name, "nobs": s["nobs"], "n_free_parameters": s["n_free_parameters"],
               "log_likelihood": s["log_likelihood_decimal"], "aic": s["aic"], "bic": s["bic"],
               "persistence": s["properties"]["persistence_measure"],
               "strict_stationarity_gaussian": s["properties"]["strict_stationarity_gaussian"],
               "covariance_stationarity_gaussian": s["properties"]["covariance_stationarity_gaussian"],
               "fourth_moment_gaussian": s["properties"]["fourth_moment_gaussian"],
               "unconditional_variance_gaussian": s["properties"]["unconditional_variance_gaussian"],
               "unconditional_kurtosis_gaussian": s["properties"]["unconditional_pearson_kurtosis_gaussian"],
               "lb_z_p_at_horizon": pvalue("Ljung-Box", "z_t"),
               "lb_squared_z_p_at_horizon": pvalue("Ljung-Box", "z_t_squared"),
               "lb_abs_z_p_at_horizon": pvalue("Ljung-Box", "abs_z_t"),
               "arch_lm_p_at_horizon": pvalue("ARCH-LM", "z_t"),
               "engle_ng_joint_p": float(result["engle_ng_tests"].loc[result["engle_ng_tests"].test == "joint_sign_size_bias", "p_value_approx"].iloc[0]),
               "residual_pearson_kurtosis": s["distribution"]["pearson_kurtosis"],
               "nic_weighted_mse": primary.weighted_mse, "nic_unweighted_mse": primary.unweighted_mse,
               "nic_common_center_weighted_mse": primary.common_center_weighted_mse,
               "asymmetric_leverage_response": s["properties"]["asymmetric_leverage_response"],
               "converged": s["optimizer"]["success"]}
        for metric in ("max_abs_return_acf", "abs_return_acf_1", "sample_pearson_kurtosis",
                       "leverage_correlation_1", "abs_return_acf_horizon"):
            cell = simulated[(simulated.model == name) & (simulated.metric == metric)].iloc[0]
            for quantile in ("q025", "median", "q975"):
                row["simulation_" + metric + "_" + quantile] = float(cell["simulation_" + quantile])
        for p in ("mu", "omega", "alpha[1]", "gamma[1]", "beta[1]"):
            table = result["parameter_table"].set_index("parameter")
            for column, suffix in (("estimate", "estimate"), ("robust_std_error", "robust_se"), ("p_value_two_sided_normal", "p_value")):
                row[p + "_" + suffix] = float(table.loc[p, column]) if p in table.index else None
        rows.append(row)
    table = pd.DataFrame(rows)
    table["delta_aic"] = table.aic - table.aic.min()
    table["delta_bic"] = table.bic - table.bic.min()
    return table


def write_numerical_report(outputs, path, simulations, burn):
    lines = ["# Part II: four-model comparison", "",
             "Gaussian QML with a constant conditional mean and robust sandwich covariance. "
             "All dimensional estimates, likelihoods and criteria use decimal returns. "
             "Model names GJR and EGARCH denote asymmetric (1,1) specifications, each with "
             "one signed-shock term. Only the previously saved training observations are used.", "",
             "## Comparable estimation", "",
             "IGARCH substitutes beta=1-alpha into the same GARCH variance engine at every "
             "likelihood call. It has three free parameters including the mean; its reported "
             "beta and covariance are derived from alpha. The two models use the same fixed "
             "training backcast, variance bounds, Gaussian density and observations. The "
             "unrestricted fit is also started at the restricted optimum. The restricted "
             "likelihood must not exceed the unrestricted likelihood beyond the recorded "
             "numerical tolerance. GJR is additionally started at its nested GARCH fit. "
             "Multiple deterministic starts are compared within each prescribed specification; "
             "this is numerical optimization, not additional candidate selection. Optimizer "
             "success and multistart agreement do not prove a global optimum.", "",
             "The original GARCH result is reproduced by refitting its same likelihood "
             "and initialization, leaving its saved artifacts unchanged. GJR presample "
             "positive/negative squared shocks receive equal weight in the backcast. "
             "EGARCH initializes log h_1=omega+beta*log(backcast), with presample standardized "
             "shock effects centered at their Gaussian expectations. Every final recursion "
             "and decimal Gaussian likelihood is independently reconstructed.", "",
             "Numerical scale y=100*r: linear-variance omega=omega_y/10000. EGARCH instead "
             "uses omega_decimal=omega_y-2*(1-beta)*log(100); its full covariance includes "
             "the derivative d(omega_decimal)/d(beta)=2*log(100). Means divide by 100. "
             "log L_decimal=log L_scaled+n*log(100). Robust covariance is computed in the "
             "free parameterization and transformed by the full Jacobian. Normal Wald "
             "p-values are conventional approximations, especially at positivity/stationarity "
             "boundaries. No ordinary chi-square LR calibration is claimed for the IGARCH "
             "restriction on the stationarity boundary.", "",
             "Parameter CSVs contain estimates, robust SEs, Wald z statistics and normal "
             "p-values. Their natural logs are also saved, since extreme normal tails can "
             "underflow to zero in ordinary probability units. A printed zero is not an "
             "exact probability statement. Derived IGARCH beta has the same SE as alpha "
             "and perfect negative covariance with it; persistence is fixed, not estimated "
             "as another parameter. The imposed restrictions determine the IC parameter count.", "",
             "## Model-specific conditions", "",
             "For GARCH/GJR define A(Z)=beta+(alpha+gamma*I(Z<0))*Z^2, taking gamma=0 "
             "for GARCH and IGARCH. Positivity requires omega>0, beta>=0, alpha>=0, "
             "alpha+gamma>=0. A causal strictly stationary variance exists when E log A<0. "
             "Under iid Gaussian innovations, covariance stationarity requires "
             "p=alpha+beta+gamma/2<1 and Var(r)=omega/(1-p). A finite fourth return moment "
             "requires q=beta^2+2*beta*(alpha+gamma/2)+3*(alpha^2+alpha*gamma+gamma^2/2)<1. "
             "When it exists, Pearson kurtosis is 3*(1-p^2)/(1-q). More generally, the "
             "return moment 2s requires E[A^s]<1 and E|Z|^(2s)<infinity. Asymmetric "
             "non-Gaussian innovations change the gamma/2 and fourth-moment expressions.", "",
             "Exact IGARCH with omega>0 and nondegenerate Gaussian squared innovations can "
             "be strictly stationary even though p=1 and its stationary unconditional variance "
             "is infinite. Its return moments below order two can exist; finite variance, "
             "population kurtosis and covariance-based volatility measures cannot be assumed.", "",
             "EGARCH uses log h_t=omega+alpha*(|z_(t-1)|-sqrt(2/pi))+gamma*z_(t-1) "
             "+beta*log h_(t-1). Positivity is automatic and log-variance persistence is beta. "
             "For |beta|<1 and appropriate log-innovation moments the causal log-variance "
             "process is strictly stationary. Under the working Gaussian law all positive "
             "return moments then exist; this is not guaranteed for heavy-tailed innovations "
             "merely because Gaussian QML was used. E[h] is computed by the convergent "
             "product of Gaussian exponential moments, not exp(E[log h]). The code also "
             "computes E[h^2] and Gaussian-law kurtosis using that product. For g(Z)= "
             "alpha*(|Z|-sqrt(2/pi))+gamma*Z, E[h^s]=exp(s*omega/(1-beta)) "
             "times product_j E exp(s*beta^j*g(Z)). Filter invertibility and all QML "
             "regularity conditions are not established by these generative moment checks.", "",
             "All reported stationarity/moment results are point-estimate implications of "
             "the iid Gaussian working model, not moment-existence findings for Safran. "
             "GJR gamma>0 and EGARCH gamma<0 imply larger variance responses to negative "
             "than positive shocks of equal size at a fixed prior variance.", "",
             "## Diagnostics and NIC distances", "", DIAGNOSTIC_LIMITATIONS, "",
             "Engle-Ng screens regress z_t^2 on an intercept and, separately, lagged "
             "negative-sign, negative-size and positive-size variables, with size measured "
             "by the fitted raw innovation. The joint screen uses all three variables and "
             "n*R^2 with chi-square(3) reference. Joint-regression coefficient tests are "
             "also saved. These practical regressions omit parameter-score corrections "
             "discussed in Engle-Ng and have no bootstrap calibration. OLS t and n*R^2 "
             "p-values, Jarque-Bera references and the residual portmanteau tests are "
             "preliminary, not properly calibrated fitted-GARCH specification tests. "
             "They are not used to construct a p-value ranking or a composite score.", "",
             "NIC empirical points, counts, bin boundaries and baseline reference innovations "
             "are unchanged for every candidate. A common h_star is the baseline median "
             "fitted training variance. Fixed curves are hypothetical responses to a common "
             "innovation x with that prior variance; they are not the empirical conditional "
             "average. NIC distance uses actual candidate fitted variances averaged within "
             "each unchanged bin: sum_B(n_B/N)*(empirical_B-model_B)^2. Empty bins have "
             "zero weight; singleton/sparse occupied bins remain. The unweighted mean of "
             "these squared differences is a tail-sensitive check. Units are decimal return "
             "to the fourth power. No distance is calculated from the fixed-state curve.", "",
             "The empirical points retain baseline centering, whereas candidate means are "
             "estimated separately. The requested variance-only distances therefore ignore "
             "the small candidate/baseline mean difference. As a sensitivity, a common-centered "
             "second-moment comparison adds (mu_model-mu_baseline)^2 to each fitted variance "
             "bin average. Both versions are saved. The hypothetical fixed curves keep the "
             "same innovation value x for each model, rather than redefining empirical bins.", "",
             "## Stylized-fact simulations", "",
             f"Use {simulations} Gaussian paths per model/frequency, with {burn} presample "
             "updates, a common finite initial variance equal to h_star, the training sample "
             "length, a fixed seed and common Gaussian draws within frequency. All parameters "
             "are held fixed. The 2.5/50/97.5% summaries are Monte Carlo reference ranges, "
             "not confidence intervals incorporating parameter uncertainty or formal fit tests. "
             "No simulated model is re-estimated. Empirical/sample statistics use the same "
             "definitions on raw returns: simulated returns add the fitted mean to their "
             "innovations. Sample variance/kurtosis and linear ACFs center internally; "
             "absolute/squared-return ACFs and the leverage correlation use raw returns. "
             "IGARCH rows explicitly describe finite-start trajectories after "
             "warmup; discarding warmup cannot create a finite-variance stationary law. "
             "IGARCH sample variance, kurtosis and sample correlations must not be interpreted "
             "as estimates of nonexistent stationary population moments or used to validate "
             "a finite-variance model. Other models' simulations approximate their Gaussian "
             "stationary law after warmup. Finite warmup and Monte Carlo variation remain "
             "limitations. Every simulated path is retained; no clipping or explosive-path "
             "deletion is allowed.", "",
             "The five stylized facts are assessed via return ACFs, absolute/squared-return "
             "ACFs, unconditional kurtosis, signed-return/next-squared-return correlation "
             "and fixed-state asymmetry, and the longer-lag absolute-return ACF plus the "
             "model's own persistence parameter. These parameters have different meanings "
             "across specifications. Gaussian innovations give symmetric unconditional "
             "return margins even when volatility responds asymmetrically; they cannot "
             "by themselves replicate innovation skewness. Empirical heavy tails do not "
             "establish a population fourth moment or validate a Gaussian innovation law.", ""]
    for frequency, results, comparison, simulations_table, original, nesting in outputs:
        lines += [f"## {frequency.title()}: comparative selection table", "",
                  f"Training: {original['train_start']} to {original['train_end']}, {original['n_train']:,} returns. "
                  f"Residual horizon shown below is {max(LAGS[frequency])}; all predefined horizons "
                  "are available in the diagnostic CSVs. Parentheses after parameters contain robust SEs.", "",
                  "| Quantity / criterion | GARCH | IGARCH | GJR | EGARCH |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for parameter in ("mu", "omega", "alpha[1]", "gamma[1]", "beta[1]"):
            cells = []
            for name in MODELS:
                table = results[name]["parameter_table"].set_index("parameter")
                cells.append(f"{table.loc[parameter,'estimate']:.6g} ({table.loc[parameter,'robust_std_error']:.3g})"
                             if parameter in table.index else "--")
            lines.append("| " + parameter + " | " + " | ".join(cells) + " |")
        c = comparison.set_index("model")
        fields = [
            ("Log likelihood", "log_likelihood", ".4f"),
            ("1. AIC (lower is better)", "aic", ".4f"), ("2. BIC (lower is better)", "bic", ".4f"),
            ("Persistence (model-specific)", "persistence", ".6f"),
            ("Strict stationarity, Gaussian law", "strict_stationarity_gaussian", ""),
            ("Covariance stationarity, Gaussian law", "covariance_stationarity_gaussian", ""),
            ("Unconditional variance, Gaussian law", "unconditional_variance_gaussian", ".6g"),
            ("3. LB z p at horizon", "lb_z_p_at_horizon", ".4g"),
            ("3. LB squared z p at horizon", "lb_squared_z_p_at_horizon", ".4g"),
            ("3. LB absolute z p at horizon", "lb_abs_z_p_at_horizon", ".4g"),
            ("3. ARCH-LM p at horizon", "arch_lm_p_at_horizon", ".4g"),
            ("3. Engle-Ng joint p", "engle_ng_joint_p", ".4g"),
            ("3. Residual Pearson kurtosis", "residual_pearson_kurtosis", ".4f"),
            ("4. NIC observation-weighted MSE", "nic_weighted_mse", ".5g"),
            ("4. NIC unweighted MSE", "nic_unweighted_mse", ".5g"),
            ("5. Model unconditional Pearson kurtosis", "unconditional_kurtosis_gaussian", ".4f"),
            ("Converged", "converged", ""),
        ]
        for label, field, fmt in fields:
            cells = ["undefined" if pd.isna(c.loc[name, field]) else format(c.loc[name, field], fmt) for name in MODELS]
            lines.append("| " + label + " | " + " | ".join(cells) + " |")
        lines += ["", "IGARCH beta is derived; its three free parameters determine AIC/BIC. "
                  "EGARCH omega is a log-variance intercept and is not directly comparable "
                  "to the linear-variance intercepts. Undefined IGARCH variance/kurtosis means "
                  "no finite stationary population moment, not a missing estimation result.", "",
                  f"Restricted-minus-unrestricted log likelihood: {nesting['restricted_minus_unrestricted']:.10g}; "
                  f"allowed numerical tolerance: {nesting['tolerance']:.6g}. "
                  f"Saved-baseline likelihood reproduced to {nesting['baseline_log_likelihood_abs_difference']:.6g}.", "",
                  "### Criterion 5: simulated stylized-fact reference ranges", "",
                  "Each cell is median [2.5%,97.5%]. IGARCH ranges are finite-start descriptions only. "
                  "The empirical training statistic is shown separately.", "",
                  "| Fact / statistic | Training | GARCH | IGARCH (finite start) | GJR | EGARCH |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for metric in ("max_abs_return_acf", "abs_return_acf_1", "sample_pearson_kurtosis", "leverage_correlation_1", "abs_return_acf_horizon"):
            subset = simulations_table[simulations_table.metric == metric].set_index("model")
            cells = [f"{subset.loc[name,'simulation_median']:.4g} [{subset.loc[name,'simulation_q025']:.4g},{subset.loc[name,'simulation_q975']:.4g}]" for name in MODELS]
            lines.append(f"| {metric} | {subset.empirical_training_statistic.iloc[0]:.4g} | " + " | ".join(cells) + " |")
        lines += [""]
    lines += ["## Primary and library references", ""] + [f"- [{name}]({url})" for name, url in REFERENCES.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulations", type=int, default=500)
    parser.add_argument("--burn-in", type=int, default=3000)
    args = parser.parse_args()
    if args.simulations < 100 or args.burn_in < 1000:
        parser.error("Use at least 100 simulations and 1000 warmup updates for these reference comparisons")
    base, output = ROOT / "results" / "part2", ROOT / "results" / "part2" / "comparison"
    source_files = [base / "run_manifest.json", base / "nic_manifest.json"] + [
        base / frequency / filename for frequency in ("daily", "weekly") for filename in
        ("parameters.csv", "model_summary.json", "training_fitted.csv", "nic/pairs.csv", "nic/bins.csv", "nic/fixed_nic_grid.csv", "nic/summary.json")]
    fingerprints = {str(path.relative_to(ROOT)): sha256(path) for path in source_files}
    outputs = []
    output.mkdir(parents=True, exist_ok=True)
    for frequency in ("daily", "weekly"):
        pairs, baseline_parameters, h_star, original = read_baseline(base / frequency, frequency)
        saved = pd.read_csv(base / frequency / "training_fitted.csv", float_precision="round_trip")
        returns = saved[original["return_column"]].to_numpy()
        original_bins = pd.read_csv(base / frequency / "nic" / "bins.csv", float_precision="round_trip")
        original_grid = pd.read_csv(base / frequency / "nic" / "fixed_nic_grid.csv", float_precision="round_trip")
        nic_summary = json.loads((base / frequency / "nic" / "summary.json").read_text())
        backcast = original["backcast_variance_decimal"]
        fits, attempts, tolerance = fit_candidates(returns, baseline_parameters, backcast)
        results, fitted_tables = {}, []
        for name in MODELS:
            result = evaluate_fit(name, fits[name], returns, backcast, frequency)
            result["nic_bins"], result["nic_distances"] = compare_nic(
                name, result["parameters"], result["h"], baseline_parameters["mu"], pairs, original_bins, h_star)
            results[name] = result
            fitted_tables.append(pd.DataFrame({"model": name, "date": saved[original["date_column"]],
                                               "return": returns, "conditional_mean": result["parameters"]["mu"],
                                               "epsilon_t": result["epsilon"], "h_t": result["h"],
                                               "sigma_t": np.sqrt(result["h"]), "z_t": result["z"]}))
            print(frequency, name, "logL=", result["summary"]["log_likelihood_decimal"],
                  "AIC=", result["summary"]["aic"], "BIC=", result["summary"]["bic"], flush=True)
        baseline_difference = abs(results["GARCH"]["summary"]["log_likelihood_decimal"] - original["log_likelihood"])
        if baseline_difference > 1e-5:
            raise RuntimeError("The comparable GARCH refit does not reproduce the saved baseline likelihood")
        nesting = {"restricted_minus_unrestricted": results["IGARCH"]["summary"]["log_likelihood_decimal"] - results["GARCH"]["summary"]["log_likelihood_decimal"],
                   "tolerance": tolerance, "baseline_log_likelihood_abs_difference": baseline_difference,
                   "exact_igarch_alpha_plus_beta": results["IGARCH"]["parameters"]["alpha[1]"] + results["IGARCH"]["parameters"]["beta[1]"]}
        simulation_paths, simulated, observed = stylized_fact_comparison(
            results, returns, frequency, h_star, args.simulations, args.burn_in)
        directory = output / frequency
        directory.mkdir(parents=True, exist_ok=True)
        comparison = comparison_table(results, frequency, simulated)
        tables = {"model_comparison": comparison, "fitted_paths": pd.concat(fitted_tables, ignore_index=True),
                  "parameters": pd.concat([r["parameter_table"] for r in results.values()], ignore_index=True),
                  "acf": pd.concat([r["acf"] for r in results.values()], ignore_index=True),
                  "nic_bins": pd.concat([r["nic_bins"] for r in results.values()], ignore_index=True),
                  "nic_distances": pd.concat([r["nic_distances"] for r in results.values()], ignore_index=True),
                  "simulation_statistics": simulation_paths, "stylized_facts": simulated,
                  "residual_distribution": pd.DataFrame([{"model": name, **r["summary"]["distribution"]} for name, r in results.items()])}
        for label in ("residual_tests", "engle_ng_tests", "engle_ng_coefficients"):
            tables[label] = pd.concat([r[label].assign(model=name) for name, r in results.items()], ignore_index=True)
        for label, table in tables.items():
            table.to_csv(directory / f"{label}.csv", index=False, float_format="%.17g")
        write_json(directory / "models.json", {name: result["summary"] for name, result in results.items()})
        write_json(directory / "optimizer_attempts.json", attempts)
        write_json(directory / "verification.json", {"frequency": frequency, "n_train": len(returns),
                   "train_start": original["train_start"], "train_end": original["train_end"],
                   "n_nic_pairs": len(pairs), "common_h_star": h_star, "nesting": nesting,
                   "empirical_stylized_statistics": observed})
        dates = pd.to_datetime(saved["date" if frequency == "daily" else "date_t_plus_k"])
        save_figures(frequency, dates, results, original_bins, original_grid, nic_summary,
                     ROOT / "figures" / "part2" / "comparison" / frequency)
        outputs.append((frequency, results, comparison, simulated, original, nesting))
    if fingerprints != {str(path.relative_to(ROOT)): sha256(path) for path in source_files}:
        raise RuntimeError("A baseline or empirical NIC source artifact changed during model comparison")
    write_numerical_report(outputs, output / "numerical_report.md", args.simulations, args.burn_in)
    write_json(output / "manifest.json", {
        "python": platform.python_version(),
        "packages": {name: importlib.metadata.version(name) for name in ("arch", "numpy", "pandas", "scipy", "statsmodels", "matplotlib")},
        "source_sha256": fingerprints,
        "code_sha256": {str(path.relative_to(ROOT)): sha256(path) for path in
                        (Path(__file__), ROOT / "scripts" / "part2_volatility_models.py", ROOT / "scripts" / "fit_part2_garch.py", ROOT / "scripts" / "part2_news_impact.py")},
        "holdout_read_or_used": False, "models": MODELS, "scale": SCALE,
        "diagnostic_horizons": LAGS, "simulation_seed": SEED, "simulations": args.simulations,
        "simulation_warmup": args.burn_in, "gaussian_simulations_use_shared_draws_within_frequency": True,
        "igarch_simulation_interpretation": "finite-start paths after warmup, never finite-variance stationary draws",
        "nic_weights": "n_bin / n_training_pairs; all occupied original bins",
        "references": REFERENCES,
    })
    print("Comparison complete:", output / "numerical_report.md", flush=True)


if __name__ == "__main__":
    main()

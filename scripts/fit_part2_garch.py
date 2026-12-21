"""Part II: training-only constant-mean Gaussian-QML GARCH(1,1).

Run with Python 3.11+ after installing requirements-part2.txt. Input CSVs are
read-only. Only the first floor(2*n/3) nonmissing returns enter estimation,
initialization, diagnostics and figures; holdout return values are not parsed.
"""

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import tempfile
import warnings
from datetime import date
from pathlib import Path

# Keep headless plotting and its cache independent of the working directory.
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from arch import arch_model
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch
from statsmodels.tsa.stattools import acf


ROOT = Path(__file__).resolve().parents[1]
SCALE = 100.0
PARAMETERS = ["mu", "omega", "alpha[1]", "beta[1]"]
LAGS = {"daily": (5, 10, 20), "weekly": (4, 8, 12)}
ACF_LAGS = {"daily": 40, "weekly": 26}
OPTIMIZER_OPTIONS = {"maxiter": 2000, "ftol": 1e-10}
REFERENCES = {
    "arch_fit": "https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html",
    "arch_initialization": "https://arch.readthedocs.io/en/stable/_modules/arch/univariate/volatility.html",
    "ljung_box": "https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.acorr_ljungbox.html",
    "arch_lm": "https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.het_arch.html",
}
DIAGNOSTIC_LIMITATIONS = (
    "Ljung-Box tests zero autocorrelations through the stated lag in z_t, z_t^2 "
    "or |z_t|; ARCH-LM regresses z_t^2 on an intercept and its own lags. "
    "Reported chi-square p-values use lag degrees of freedom (model_df=0 and "
    "ddof=0); they are conventional screening approximations, without a correction "
    "for estimating the GARCH filter. Subtracting the GARCH parameter count is "
    "not a general calibration. Standard references rely on suitable weak "
    "dependence and finite moments; tests on squares can require fourth and "
    "higher moments. Heavy tails, remaining conditional heteroskedasticity and "
    "parameter estimation can distort size. These tests are not made robust by "
    "the parameter sandwich covariance. No bootstrap or multiplicity correction "
    "is applied; lag horizons are fixed before estimation. Nonrejection does "
    "not establish independence, the martingale-difference property, normality "
    "or model adequacy. ACF bands are pointwise iid reference bands only."
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_training(path, frequency):
    """Split chronologically before converting any return values to numbers."""
    date_column, return_column = (
        ("date", "r_t") if frequency == "daily" else ("week_ending", "r_t_t_plus_k")
    )
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {date_column, return_column}
        if frequency == "weekly":
            required.update({"date_t", "date_t_plus_k"})
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Missing columns in {path}: {required}")
        rows = list(reader)
    dates = [date.fromisoformat(row[date_column]) for row in rows]
    if not dates or any(b <= a for a, b in zip(dates, dates[1:])):
        raise ValueError(f"Dates must be unique and strictly increasing: {path}")
    baseline_date = None
    if frequency == "daily":
        if rows[0][return_column].strip():
            raise ValueError("Expected the initial daily price baseline with a missing return")
        baseline_date = rows.pop(0)[date_column]
    if any(not row[return_column].strip() for row in rows):
        raise ValueError(f"Unexpected missing return after the daily baseline exclusion: {path}")
    n_total = len(rows)
    n_train = 2 * n_total // 3
    if n_train <= max(ACF_LAGS[frequency], 75):
        raise ValueError("Insufficient training observations for this diagnostic protocol")
    training = pd.DataFrame(rows[:n_train])
    values = np.asarray([float(x) for x in training[return_column]], dtype=float)
    if not np.isfinite(values).all() or np.var(values) <= 0:
        raise ValueError("Training returns must be finite and nonconstant")
    training[return_column] = values
    split = {
        "frequency": frequency,
        "date_column": date_column,
        "return_column": return_column,
        "n_total_returns": n_total,
        "n_train": n_train,
        "n_holdout": n_total - n_train,
        "excluded_daily_baseline_date": baseline_date,
        "train_start": rows[0][date_column],
        "train_end": rows[n_train - 1][date_column],
        "train_first_interval_start": baseline_date if frequency == "daily" else rows[0]["date_t"],
        "train_last_actual_return_date": rows[n_train - 1].get("date_t_plus_k", rows[n_train - 1][date_column]),
        "holdout_start": rows[n_train][date_column],
        "holdout_end": rows[-1][date_column],
    }
    return training, values, split


def recursive_variance(residuals, omega, alpha, beta, backcast):
    """h_1=omega+(alpha+beta)*backcast; then use observed lagged residuals."""
    variance = np.empty(len(residuals))
    variance[0] = omega + (alpha + beta) * backcast
    for t in range(1, len(residuals)):
        variance[t] = omega + alpha * residuals[t - 1] ** 2 + beta * variance[t - 1]
    return variance


def preliminary_tests(z, frequency):
    records = []
    for name, series in [("z_t", z), ("z_t_squared", z**2), ("abs_z_t", np.abs(z))]:
        result = acorr_ljungbox(series, lags=list(LAGS[frequency]), model_df=0, return_df=True)
        for lag, row in result.iterrows():
            records.append({"test": "Ljung-Box", "series": name, "lag": int(lag),
                            "statistic": row.lb_stat, "reference_df": int(lag),
                            "p_value_approx": row.lb_pvalue, "n_effective": len(z),
                            "parameter_df_adjustment": 0})
    for lag in LAGS[frequency]:
        lm, lm_p, _, _ = het_arch(z, nlags=lag, ddof=0)
        records.append({"test": "ARCH-LM", "series": "z_t", "lag": lag,
                        "statistic": lm, "reference_df": lag, "p_value_approx": lm_p,
                        "n_effective": len(z) - lag, "parameter_df_adjustment": 0})
    return pd.DataFrame(records)


def fit_baseline(values, split):
    """Estimate one specification once; independently reconstruct and check it."""
    scaled = SCALE * values
    initial_residuals = scaled - scaled.mean()
    weights = 0.94 ** np.arange(min(75, len(values)))
    backcast_scaled = float(np.dot(weights / weights.sum(), initial_residuals[:len(weights)] ** 2))
    model = arch_model(scaled, mean="Constant", vol="GARCH", p=1, o=0, q=1,
                       power=2.0, dist="normal", hold_back=0, rescale=False)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fit = model.fit(disp="off", update_freq=0, cov_type="robust", show_warning=True,
                        backcast=backcast_scaled, options=OPTIMIZER_OPTIONS.copy())
        covariance_scaled = fit.param_cov.loc[PARAMETERS, PARAMETERS].to_numpy()
        library_se = fit.std_err.to_numpy()
    if fit.nobs != len(values) or list(fit.params.index) != PARAMETERS:
        raise RuntimeError("Unexpected fitted sample or parameter ordering")
    transform = np.array([1 / SCALE, 1 / SCALE**2, 1.0, 1.0])
    params = fit.params.to_numpy() * transform
    covariance = covariance_scaled * np.outer(transform, transform)
    standard_errors = np.sqrt(np.diag(covariance))
    if not (np.isfinite(covariance).all() and np.all(standard_errors > 0)):
        raise RuntimeError("Invalid robust parameter covariance; inference cannot be reported")
    np.testing.assert_allclose(standard_errors, library_se * transform, rtol=1e-12)
    statistics = params / standard_errors
    pvalues = 2 * stats.norm.sf(np.abs(statistics))
    log_pvalues = np.log(2.0) + stats.norm.logsf(np.abs(statistics))
    np.testing.assert_allclose(statistics, fit.tvalues.to_numpy(), rtol=1e-12)
    np.testing.assert_allclose(pvalues, fit.pvalues.to_numpy(), rtol=1e-12)
    parameter_table = pd.DataFrame({
        "parameter": PARAMETERS, "estimate": params, "robust_std_error": standard_errors,
        "wald_z": statistics, "p_value_two_sided_normal": pvalues,
        "log_p_value_two_sided_normal": log_pvalues,
        "unit": ["decimal_return", "decimal_return_squared", "dimensionless", "dimensionless"],
    })
    mu, omega, alpha, beta = params
    residuals = values - mu
    backcast = backcast_scaled / SCALE**2
    variance = recursive_variance(residuals, omega, alpha, beta, backcast)
    if not (np.isfinite(variance).all() and np.all(variance > 0)):
        raise RuntimeError("Non-positive or non-finite recursive variance")
    library_variance = np.asarray(fit.conditional_volatility)**2 / SCALE**2
    np.testing.assert_allclose(variance, library_variance, rtol=1e-10, atol=1e-15)
    z = residuals / np.sqrt(variance)
    np.testing.assert_allclose(z, np.asarray(fit.std_resid), rtol=1e-10, atol=1e-12)
    bounds = model.volatility.variance_bounds(initial_residuals) / SCALE**2
    bounds_violations = int(np.sum((variance < bounds[:, 0]) | (variance > bounds[:, 1])))
    if bounds_violations:
        raise RuntimeError("Variance safeguards bind; review the fitted recursion before reporting")
    # f_r(r)=SCALE*f_y(SCALE*r); ICs must use the same return convention.
    loglik = float(fit.loglikelihood + len(values) * np.log(SCALE))
    loglik_independent = float(np.sum(-0.5 * (np.log(2 * np.pi) + np.log(variance) + z**2)))
    np.testing.assert_allclose(loglik, loglik_independent, rtol=1e-11, atol=1e-8)
    k = len(params)
    aic = -2 * loglik + 2 * k
    bic = -2 * loglik + k * np.log(len(values))
    np.testing.assert_allclose(aic, fit.aic - 2 * len(values) * np.log(SCALE), atol=1e-8)
    np.testing.assert_allclose(bic, fit.bic - 2 * len(values) * np.log(SCALE), atol=1e-8)
    persistence = float(alpha + beta)
    positivity = bool(omega > 0 and alpha >= 0 and beta >= 0)
    stationary = bool(positivity and persistence < 1)
    optimizer = fit.optimization_result
    issues = [f"{w.category.__name__}: {w.message}" for w in caught]
    if np.any(pvalues == 0):
        issues.append("A normal-tail p-value underflows to zero; its finite natural log is saved in parameters.csv.")
    if not optimizer.success or fit.convergence_flag != 0:
        issues.append("Optimizer did not converge; estimates require numerical review.")
    if min(alpha, beta) < 1e-6 or omega / np.var(values) < 1e-6:
        issues.append("A positivity boundary is close; normal Wald inference may be unreliable.")
    if persistence >= 0.99:
        issues.append("Persistence exceeds 0.99; the unconditional variance is sensitive to small parameter changes."
                      if persistence < 1 else "Persistence is at least one; no finite unconditional variance exists.")
    covariance_eigenvalues = np.linalg.eigvalsh(covariance_scaled)
    if covariance_eigenvalues.min() <= 0:
        issues.append("Robust covariance is not positive definite.")
    covariance_condition = float(np.linalg.cond(covariance_scaled))
    if covariance_condition > 1e10:
        issues.append("Robust covariance is ill-conditioned even in the optimization units.")
    summary = {
        **split, "model": "ConstantMean-GARCH(1,1)", "quasi_likelihood": "Gaussian",
        "covariance_type": fit.cov_type, "return_units": "decimal", "internal_scale": SCALE,
        "n_parameters": k, "log_likelihood": loglik, "aic": float(aic), "bic": float(bic),
        "internal_scaled_log_likelihood": float(fit.loglikelihood),
        "persistence_alpha_plus_beta": persistence,
        "positivity_satisfied": positivity, "covariance_stationarity_satisfied": stationary,
        "unconditional_variance": float(omega / (1 - persistence)) if stationary else None,
        "unconditional_std_deviation": float(np.sqrt(omega / (1 - persistence))) if stationary else None,
        "backcast_variance_decimal": backcast, "initial_fitted_variance_decimal": float(variance[0]),
        "variance_bound_violations": bounds_violations,
        "recursive_variance_max_abs_error": float(np.max(np.abs(variance - library_variance))),
        "independent_log_likelihood_abs_error": abs(loglik - loglik_independent),
        "robust_covariance_condition_number_scaled": covariance_condition,
        "robust_covariance_min_eigenvalue_scaled": float(covariance_eigenvalues.min()),
        "optimizer": {"method": "SLSQP", "options": OPTIMIZER_OPTIONS,
                      "success": bool(optimizer.success), "status": int(optimizer.status),
                      "convergence_flag": int(fit.convergence_flag), "message": str(optimizer.message),
                      "iterations": int(optimizer.nit), "function_evaluations": int(optimizer.nfev)},
        "numerical_issues": issues, "diagnostic_lags": LAGS[split["frequency"]],
        "acf_lags": ACF_LAGS[split["frequency"]],
        "standardized_residual_mean": float(z.mean()),
        "standardized_residual_second_moment": float(np.mean(z**2)),
        "parameter_inference_limitations": (
            "Bollerslev-Wooldridge sandwich standard errors use numerical derivatives and "
            "regularity/moment conditions. Normal Wald statistics test each parameter=0; "
            "zero is a boundary for variance parameters, so those two-sided p-values are "
            "descriptive approximations, not boundary-corrected tests. Robust covariance "
            "does not repair an incorrect conditional mean/variance or guarantee valid "
            "inference under arbitrary heavy tails or dependence."
        ),
        "diagnostic_limitations": DIAGNOSTIC_LIMITATIONS,
    }
    return parameter_table, covariance, residuals, variance, z, summary


def save_figures(dates, variance, z, frequency, directory):
    directory.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "savefig.dpi": 180, "pdf.fonttype": 42})

    def save(fig, name):
        for extension in ("pdf", "png"):
            fig.savefig(directory / f"{name}.{extension}", bbox_inches="tight")
        plt.close(fig)

    residual_label = (r"$z_t = (r_t-\hat\mu)/\hat\sigma_t$" if frequency == "daily"
                      else r"$z_t = (r(t,t+k)-\hat\mu)/\hat\sigma_t$")
    for series, name, ylabel, title in [
        (np.sqrt(variance), "conditional_volatility", "Conditional standard deviation (decimal return)", "Fitted conditional volatility"),
        (z, "standardized_residuals", residual_label, "Standardized residuals"),
    ]:
        fig, ax = plt.subplots(figsize=(10, 3.5), layout="constrained")
        ax.plot(dates, series, linewidth=0.65, color="#175a78")
        if name == "standardized_residuals":
            ax.axhline(0, color="0.5", linewidth=0.7)
        ax.set(title=f"Safran {frequency}: {title} - training sample", ylabel=ylabel, xlabel="Return end date")
        ax.xaxis.set_major_locator(mdates.YearLocator(2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.grid(alpha=0.2)
        save(fig, name)

    fig, axes = plt.subplots(3, 1, figsize=(9, 8), layout="constrained")
    acf_records = []
    horizon = ACF_LAGS[frequency]
    band = float(stats.norm.ppf(0.975) / np.sqrt(len(z)))
    for ax, (name, title, series) in zip(axes, [
        ("z_t", r"$z_t$", z), ("z_t_squared", r"$z_t^2$", z**2),
        ("abs_z_t", r"$|z_t|$", np.abs(z)),
    ]):
        correlations = acf(series, nlags=horizon, fft=True, adjusted=False)
        ax.vlines(np.arange(1, horizon + 1), 0, correlations[1:], color="#175a78")
        ax.scatter(np.arange(1, horizon + 1), correlations[1:], color="#175a78", s=10)
        ax.axhline(0, color="0.4", linewidth=0.6)
        ax.axhspan(-band, band, color="#73b9ce", alpha=0.25)
        ax.set(title=f"ACF of {title}", ylabel="Autocorrelation", xlabel=f"Lag ({frequency} observations)", xlim=(0.5, horizon + 0.5))
        for lag, value in enumerate(correlations):
            acf_records.append({"series": name, "lag": lag, "acf": value,
                                "iid_reference_band_lower": -band, "iid_reference_band_upper": band})
    fig.suptitle(f"Safran {frequency}: standardized residual ACFs\nShading: pointwise 95% iid reference bands; parameter estimation ignored", fontsize=11)
    save(fig, "standardized_residual_acfs")

    theoretical, ordered = stats.probplot(z, dist="norm", fit=False)
    fig, ax = plt.subplots(figsize=(5.4, 5), layout="constrained")
    ax.scatter(theoretical, ordered, s=9, alpha=0.65, color="#175a78")
    lower, upper = float(np.min(theoretical)), float(np.max(theoretical))
    ax.plot([lower, upper], [lower, upper], color="#bd5737", linewidth=1, label="N(0,1) reference: y=x")
    ax.set(title=f"Safran {frequency}: normal Q-Q plot\nTraining standardized residuals", xlabel="Theoretical N(0,1) quantile", ylabel="Ordered standardized residual")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(alpha=0.2)
    save(fig, "normal_qq")
    return pd.DataFrame(acf_records)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_report(outputs, path):
    lines = ["# Part II: baseline GARCH(1,1)", "",
             "Training-only Gaussian QML with a constant conditional mean and robust "
             "Bollerslev-Wooldridge covariance. All reported dimensional quantities, "
             "log-likelihoods and information criteria use decimal returns. "
             "No holdout returns enter estimation or diagnostics.", "",
             "r_t = mu + epsilon_t; epsilon_t = sqrt(h_t) z_t; "
             "h_t = omega + alpha epsilon_(t-1)^2 + beta h_(t-1). "
             "For weekly observations substitute the course's r(t,t+k).", ""]
    for frequency, parameters, summary, tests in outputs:
        lines += [f"## {frequency.title()}", "",
                  f"Training: {summary['train_start']} to {summary['train_end']} "
                  f"({summary['n_train']:,} returns). Holdout reserved: {summary['n_holdout']:,} returns, "
                  f"{summary['holdout_start']} to {summary['holdout_end']}.", ""]
        if frequency == "weekly":
            lines += [f"Dates above are calendar week-ending labels. The first return interval "
                      f"starts at the close on {summary['train_first_interval_start']}; the last "
                      f"actual endpoint is {summary['train_last_actual_return_date']}.", ""]
        lines += ["| Parameter | Estimate | Robust SE | Wald z | Approx. two-sided p |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for row in parameters.itertuples():
            p_text = f"{row.p_value_two_sided_normal:.6g}" if row.p_value_two_sided_normal else "<1e-300"
            lines.append(f"| {row.parameter} | {row.estimate:.9g} | {row.robust_std_error:.9g} | {row.wald_z:.5f} | {p_text} |")
        lines += ["", f"Log-likelihood: {summary['log_likelihood']:.6f}; AIC: {summary['aic']:.6f}; "
                  f"BIC: {summary['bic']:.6f} (4 estimated parameters).",
                  f"Persistence alpha+beta: {summary['persistence_alpha_plus_beta']:.9f}; "
                  f"positivity satisfied: {summary['positivity_satisfied']}; "
                  f"covariance-stationarity satisfied: {summary['covariance_stationarity_satisfied']}."]
        if summary['unconditional_variance'] is not None:
            lines.append(f"Unconditional variance: {summary['unconditional_variance']:.10g}; "
                         f"unconditional standard deviation: {summary['unconditional_std_deviation']:.9g} per {frequency} observation.")
        else:
            lines.append("Finite unconditional variance does not exist under the fitted model.")
        optimizer = summary['optimizer']
        lines += [f"Optimizer: {optimizer['method']}; success={optimizer['success']}; "
                  f"status={optimizer['status']}; {optimizer['message']} "
                  f"({optimizer['iterations']} iterations).",
                  "Numerical issues: " + ("; ".join(summary['numerical_issues']) or "none flagged by the recorded checks."), "",
                  "| Preliminary test | Series | Lags | Statistic | Approx. p |",
                  "| --- | --- | ---: | ---: | ---: |"]
        for row in tests.itertuples():
            lines.append(f"| {row.test} | {row.series} | {row.lag} | {row.statistic:.6f} | {row.p_value_approx:.6g} |")
        lines += [""]
    lines += ["## Interpretation and limitations", "", outputs[0][2]['parameter_inference_limitations'], "",
              DIAGNOSTIC_LIMITATIONS, "",
              "Gaussian density is a working quasi-likelihood; a normal Q–Q plot examines "
              "the stronger Gaussian-innovation assumption, which QML does not require for "
              "consistency under appropriate conditions. The Q–Q reference is N(0,1), "
              "without refitting a normal distribution to the standardized residuals.", "",
              "Positivity requires omega>0, alpha>=0, beta>=0; finite unconditional variance "
              "also requires alpha+beta<1 with E[z_t^2|past]=1. These are point-estimate checks, "
              "not confidence statements or tests of stationarity in the data. The library "
              "constrains alpha+beta<=1; strict covariance stationarity is checked separately. "
              "The two frequencies use their own floor(2*n/3) cutoffs, hence slightly different "
              "ending dates. ICs across frequencies are not directly comparable.", "",
              "Initialization: the fixed backcast is the weighted mean of the first min(75,n) "
              "squared training returns centered by the training sample mean, weights proportional "
              "to 0.94^j. Both presample squared innovation and variance equal this backcast, "
              "so h_1=omega+(alpha+beta)*backcast. Later values use the fitted mean and observed "
              "lagged innovations. This is an in-sample fitted filter with estimated parameters "
              "and initialization, not an out-of-sample forecast or a real-time volatility estimate. "
              "The independent unbounded recursion must agree with arch; the script stops if "
              "its variance safeguards materially alter that recursion.", "",
              "Internal units: y=100*r; mu=mu_y/100, omega=omega_y/10000, "
              "h=h_y/10000, sigma=sigma_y/100; alpha, beta and standardized residuals are "
              "unchanged. Covariance is transformed by the corresponding diagonal Jacobian. "
              "log L_r=log L_y+n*log(100); AIC_r=AIC_y-2*n*log(100), and likewise for BIC. "
              "No annualization is applied. Convergence is local numerical evidence, not "
              "proof of a global optimum. No alternative specification or final model is selected.", "",
              "## Library documentation", ""]
    lines += [f"- [{name}]({url})" for name, url in REFERENCES.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "processed")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results" / "part2")
    parser.add_argument("--figures-dir", type=Path, default=ROOT / "figures" / "part2")
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()
    results_dir, figures_dir = args.results_dir.resolve(), args.figures_dir.resolve()
    for output_dir in (results_dir, figures_dir):
        if output_dir == data_dir or data_dir in output_dir.parents or output_dir in data_dir.parents:
            parser.error("Output directories must be separate from the input data directory")
    inputs = [data_dir / f"safran_{frequency}.csv" for frequency in ("daily", "weekly")]
    input_hashes = {path.name: sha256(path) for path in inputs}
    outputs, splits = [], []
    results_dir.mkdir(parents=True, exist_ok=True)
    for frequency, input_path in zip(("daily", "weekly"), inputs):
        training, values, split = load_training(input_path, frequency)
        splits.append(split)
        parameters, covariance, residuals, variance, z, summary = fit_baseline(values, split)
        tests = preliminary_tests(z, frequency)
        dates = pd.to_datetime(training["date_t_plus_k" if frequency == "weekly" else "date"])
        correlations = save_figures(dates, variance, z, frequency, figures_dir / frequency)
        directory = results_dir / frequency
        directory.mkdir(parents=True, exist_ok=True)
        parameters.to_csv(directory / "parameters.csv", index=False, float_format="%.17g")
        pd.DataFrame(covariance, index=PARAMETERS, columns=PARAMETERS).to_csv(directory / "robust_covariance.csv", index_label="parameter", float_format="%.17g")
        fitted = training[["date"] if frequency == "daily" else ["week_ending", "date_t", "date_t_plus_k"]].copy()
        fitted[split["return_column"]] = values
        fitted["conditional_mean_mu"] = parameters.loc[0, "estimate"]
        fitted["epsilon_t"] = residuals
        fitted["h_t"] = variance
        fitted["sigma_t"] = np.sqrt(variance)
        fitted["z_t"] = z
        fitted.to_csv(directory / "training_fitted.csv", index=False, float_format="%.17g")
        tests.to_csv(directory / "diagnostic_tests.csv", index=False, float_format="%.17g")
        correlations.to_csv(directory / "acf.csv", index=False, float_format="%.17g")
        write_json(directory / "model_summary.json", summary)
        outputs.append((frequency, parameters, summary, tests))
        print(f"{frequency}: n={len(values)}, {split['train_start']} to {split['train_end']}; "
              f"persistence={summary['persistence_alpha_plus_beta']:.6f}; "
              f"converged={summary['optimizer']['success']}")
    if input_hashes != {path.name: sha256(path) for path in inputs}:
        raise RuntimeError("An input file changed while the analysis was running")
    pd.DataFrame(splits).to_csv(results_dir / "sample_split.csv", index=False)
    statistic_columns = [
        "frequency", "n_train", "train_start", "train_end", "log_likelihood", "aic", "bic",
        "persistence_alpha_plus_beta", "positivity_satisfied", "covariance_stationarity_satisfied",
        "unconditional_variance", "unconditional_std_deviation",
    ]
    pd.DataFrame([{key: summary[key] for key in statistic_columns}
                  for _, _, summary, _ in outputs]).to_csv(
        results_dir / "model_statistics.csv", index=False, float_format="%.17g")
    write_json(results_dir / "run_manifest.json", {
        "python": platform.python_version(),
        "packages": {name: importlib.metadata.version(name) for name in
                     ("arch", "numpy", "pandas", "scipy", "statsmodels", "matplotlib")},
        "script_sha256": sha256(Path(__file__)), "input_sha256": input_hashes,
        "training_rule": "floor(2*n/3), after exclusion of the single initial missing daily return",
        "holdout_return_values_parsed": False, "holdout_used_for_estimation_or_diagnostics": False,
        "scale": SCALE, "optimizer_options": OPTIMIZER_OPTIONS,
        "predefined_diagnostic_lags": LAGS, "predefined_acf_lags": ACF_LAGS,
        "references": REFERENCES,
    })
    write_report(outputs, results_dir / "baseline_summary.md")
    print(f"Report: {results_dir / 'baseline_summary.md'}")
    if any(not output[2]["optimizer"]["success"] or output[2]["optimizer"]["convergence_flag"] != 0 for output in outputs):
        raise SystemExit("Nonconvergence: inspect the saved summaries before using the results")


if __name__ == "__main__":
    main()

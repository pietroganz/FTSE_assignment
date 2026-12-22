"""Conditional parametric-bootstrap residual diagnostics for four existing fits.

Each fixed replication simulates a new sample and re-estimates every parameter
of the SAME Student specification. No replacement draws, candidate search or
original-data access. Resume is fingerprint-checked; failed records are retained.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
import warnings

# Bound BLAS threads before importing numerical libraries in spawned workers.
for _variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_variable] = "1"
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))

import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox

try:
    from .compare_part2_models import ROOT, sha256, write_json
    from .fit_part2_garch import LAGS
    from .part2_student_models import build_student_model, scaled_gaussian_start
    from .part2_volatility_models import NORMAL_ABS_MEAN, OPTIONS, recursive_path
    from .part2_weekly_ar_gjr import ar_path, build_ar_model
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json
    from fit_part2_garch import LAGS
    from part2_student_models import build_student_model, scaled_gaussian_start
    from part2_volatility_models import NORMAL_ABS_MEAN, OPTIONS, recursive_path
    from part2_weekly_ar_gjr import ar_path, build_ar_model


BASE = ROOT / "results" / "part2"
OUTPUT = BASE / "bootstrap_diagnostics"
SEED = 20261222
REPLICATIONS = 999
REFERENCES = {
    "arch fit, SLSQP, backcast and robust covariance":
        "https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html",
    "Engle and Ng (1993), joint sign/size bias statistic":
        "https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x",
    "Monte Carlo plus-one convention; not an exact composite-null guarantee":
        "https://arxiv.org/abs/1603.05766",
}


def diagnostics(epsilon, z, lags):
    records = []
    for series, values in (("z_t", z), ("z_t_squared", z*z)):
        table = acorr_ljungbox(values, lags=list(lags), model_df=0, return_df=True)
        for lag, row in table.iterrows():
            records.append({"key": f"LB_{series}_{lag}", "test": "Ljung-Box", "series": series,
                            "lag": int(lag), "statistic": float(row.lb_stat),
                            "conventional_p": float(row.lb_pvalue)})
    lagged = epsilon[:-1]
    negative = (lagged < 0).astype(float)
    design = sm.add_constant(np.column_stack((negative, negative*lagged, (1-negative)*lagged)), has_constant="add")
    if np.linalg.matrix_rank(design) != 4:
        raise RuntimeError("Rank-deficient Engle-Ng regression")
    fit = sm.OLS(z[1:]**2, design).fit()
    lm = float((len(z)-1)*fit.rsquared)
    records.append({"key": "Engle_Ng_joint", "test": "Engle-Ng joint", "series": "z_t_squared",
                    "lag": 1, "statistic": lm, "conventional_p": float(stats.chi2.sf(lm, 3))})
    if not all(np.isfinite(row["statistic"]) for row in records):
        raise RuntimeError("Non-finite diagnostic")
    return records


def scaled_start(name, parameters):
    if name == "AR1-GJR-t":
        p = parameters
        return [100*p["c"], p["phi"], 10000*p["omega"], p["alpha[1]"],
                p["gamma[1]"], p["beta[1]"], p["nu"]]
    return scaled_gaussian_start(parameters, name.removesuffix("-t"), parameters["nu"])


def decimal_parameters(name, fit):
    p = {n: float(v) for n, v in fit.params.items()}
    if name == "AR1-GJR-t":
        p["c"], p["phi"] = p.pop("Const")/100, p.pop("r_lag")
    else:
        p["mu"] /= 100
    if name == "EGARCH-t":
        p["omega"] -= 2*(1-p["beta[1]"])*np.log(100)
    else:
        p["omega"] /= 10000
    return p


def simulate_returns(name, parameters, backcast, z):
    """Finite-start bootstrap with the identical first-variance likelihood rule.

    No stationary draw, unconditional-variance initialization or warmup is used.
    In particular EGARCH-t does not have a finite unconditional return variance.
    """
    p = parameters
    n = len(z)
    h = np.empty(n)
    if name == "EGARCH-t":
        log_h = p["omega"]+p["beta[1]"]*np.log(backcast)
        h[0] = np.exp(log_h)
        for t in range(1, n):
            log_h = (p["omega"]+p["beta[1]"]*log_h +
                     p["alpha[1]"]*(abs(z[t-1])-NORMAL_ABS_MEAN)+p["gamma[1]"]*z[t-1])
            h[t] = np.exp(log_h)
    else:
        h[0] = p["omega"]+(p["alpha[1]"]+p["gamma[1]"]/2+p["beta[1]"])*backcast
        for t in range(1, n):
            h[t] = p["omega"]+(p["beta[1]"] +
                    (p["alpha[1]"]+p["gamma[1]"]*(z[t-1] < 0))*z[t-1]**2)*h[t-1]
    epsilon = np.sqrt(h)*z
    if name == "AR1-GJR-t":
        returns = np.empty(n)
        previous = 0.
        for t in range(n):
            previous = p["c"]+p["phi"]*previous+epsilon[t]
            returns[t] = previous
    else:
        returns = p["mu"]+epsilon
    if not (np.isfinite(returns).all() and np.isfinite(h).all() and (h > 0).all()):
        raise RuntimeError("Non-finite simulated path; do not truncate or replace")
    return returns, epsilon, h


def replication_draws(seed, case_id, replication, nobs, nu):
    rng = np.random.default_rng(np.random.SeedSequence([seed, case_id, replication]))
    return rng.standard_t(nu, nobs)*np.sqrt((nu-2)/nu)


def refit(case, returns):
    """Highest valid likelihood over original starts plus the generating fit.

    Saved numerical starts are reused, not Gaussian/nested-model re-estimates.
    Every attempted start (including an exception or warning) is recorded.
    """
    best, attempts = None, []
    starts = [("generating_parameters", scaled_start(case["model"], case["parameters"]))] + case["starts"]
    for label, start in starts:
        record = {"start": label, "starting_parameters_scaled": start, "accepted": False}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                model = (build_ar_model(returns) if case["model"] == "AR1-GJR-t"
                         else build_student_model(case["model"], returns))
                fit = model.fit(disp="off", update_freq=0, cov_type="robust", show_warning=True,
                                starting_values=start, backcast=case["backcast"]*10000,
                                options=OPTIONS.copy())
                opt = fit.optimization_result
                accepted = bool(opt.success and fit.convergence_flag == 0 and fit.nobs == case["nobs"] and
                    np.isfinite(fit.loglikelihood) and np.isfinite(fit.params).all() and
                    np.isfinite(fit.std_resid).all() and np.isfinite(fit.conditional_volatility).all() and
                    (np.asarray(fit.conditional_volatility) > 0).all())
                record.update({"accepted": accepted, "optimizer_success": bool(opt.success),
                    "status": int(opt.status), "convergence_flag": int(fit.convergence_flag),
                    "message": str(opt.message), "iterations": int(opt.nit),
                    "log_likelihood_scaled": float(fit.loglikelihood) if np.isfinite(fit.loglikelihood) else None,
                    "parameters_scaled": {k: float(v) if np.isfinite(v) else None for k, v in fit.params.items()}})
                if accepted and (best is None or fit.loglikelihood > best.loglikelihood):
                    best = fit
            except Exception as error:
                record["exception"] = f"{type(error).__name__}: {error}"
        record["warnings"] = [f"{w.category.__name__}: {w.message}" for w in caught]
        attempts.append(record)
    return best, attempts


def run_replication(job):
    case, replication, seed = job
    result = {"replication": replication, "seed_entropy": [seed, case["id"], replication],
              "status": "simulation_failure", "attempts": [], "statistics": None}
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            z = replication_draws(seed, case["id"], replication, case["nobs"], case["parameters"]["nu"])
            returns, _, h = simulate_returns(case["model"], case["parameters"], case["backcast"], z)
        import hashlib
        result["simulated_return_sha256"] = hashlib.sha256(returns.astype("<f8").tobytes()).hexdigest()
        result["max_simulated_variance"] = float(h.max())
        result["status"] = "refit_failure"
        fit, result["attempts"] = refit(case, returns)
        if fit is None:
            result["error"] = "All deterministic refit attempts failed"
            return result
        p = decimal_parameters(case["model"], fit)
        result["parameters_decimal"] = p
        result["log_likelihood_decimal"] = float(fit.loglikelihood+len(returns)*np.log(100))
        result["status"] = "numerical_filter_failure"
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            if case["model"] == "AR1-GJR-t":
                _, epsilon, fitted_h = ar_path(returns, p, case["backcast"])
            else:
                epsilon, fitted_h = recursive_path(case["model"].removesuffix("-t"), returns, p, case["backcast"])
        library_h = np.asarray(fit.conditional_volatility)**2/10000
        relative = float(np.max(abs(fitted_h-library_h)/library_h))
        result["variance_recursion_max_relative_error"] = relative if np.isfinite(relative) else None
        if not np.isfinite(fitted_h).all() or not (fitted_h > 0).all() or not np.isfinite(relative) or relative > 1e-7:
            raise RuntimeError("Unbounded recursion differs from library filter; keep failed replication")
        np.testing.assert_allclose(epsilon, np.asarray(fit.resid)/100, rtol=1e-9, atol=1e-13)
        result["status"] = "diagnostic_failure"
        diagnostic = diagnostics(epsilon, epsilon/np.sqrt(fitted_h), case["lags"])
        result["statistics"] = {d["key"]: d["statistic"] for d in diagnostic}
        result["status"] = "ok"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def bootstrap_tail(observed, values):
    """Plus-one tail, exact binomial MC interval, and explicit failure bounds."""
    values = np.asarray(values, dtype=float)
    total, valid = len(values), int(np.isfinite(values).sum())
    failed = total-valid
    exceed = int(np.sum(values[np.isfinite(values)] >= observed))
    lower, upper = (1+exceed)/(total+1), (1+exceed+failed)/(total+1)
    conditional = (1+exceed)/(valid+1) if valid else np.nan
    # Envelope the complete-B binomial intervals over every possible missing
    # exceedance count. This permits outcome-dependent optimization failures;
    # it does not treat the empirical successful fraction as a known constant.
    ci_low = stats.binomtest(exceed, total).proportion_ci(confidence_level=.95, method="exact").low
    ci_high = stats.binomtest(exceed+failed, total).proportion_ci(confidence_level=.95, method="exact").high
    mc_low, mc_high = (1+total*ci_low)/(total+1), (1+total*ci_high)/(total+1)
    se_probability = np.clip(.5, lower, upper)  # Maximum p*(1-p) on the failure bounds.
    mcse = np.sqrt(se_probability*(1-se_probability)/total)
    p = lower if failed == 0 else np.nan
    decision = "reject" if upper < .05 else "do not reject" if lower >= .05 else "unresolved (failures)"
    return {"B_requested": total, "B_valid": valid, "B_failed": failed, "exceedances": exceed,
            "bootstrap_p": p, "bootstrap_p_given_valid": conditional,
            "failure_p_lower": lower, "failure_p_upper": upper, "mc_standard_error": mcse,
            "mc_95_low": mc_low, "mc_95_high": mc_high,
            "bootstrap_decision_5pct": decision, "mc_interval_crosses_5pct": bool(mc_low < .05 <= mc_high)}


def load_cases():
    cases, files = [], set()
    for case_id, (frequency, name) in enumerate((("daily", "GJR-t"), ("daily", "EGARCH-t"),
                                                 ("weekly", "GJR-t"), ("weekly", "AR1-GJR-t"))):
        directory = BASE/("weekly_ar_comparison" if name == "AR1-GJR-t" else f"final_comparison/{frequency}")
        models_file, paths_file = directory/"models.json", directory/("ar_fitted_paths.csv" if name == "AR1-GJR-t" else "student_fitted_paths.csv")
        attempts_file = directory/("optimizer_attempts.json" if name == "AR1-GJR-t" else "student_optimizer_attempts.json")
        tests_file, engle_file = directory/"residual_tests.csv", directory/"engle_ng_tests.csv"
        meta_file = BASE/frequency/"model_summary.json"
        files.update((models_file, paths_file, attempts_file, tests_file, engle_file, meta_file))
        model = json.loads(models_file.read_text())[name]
        backcast = json.loads(meta_file.read_text())["backcast_variance_decimal"]
        paths = pd.read_csv(paths_file, float_precision="round_trip")
        if "model" in paths:
            paths = paths[paths.model == name].reset_index(drop=True)
        n, first, last = (3685, "2005-05-12", "2019-10-09") if frequency == "daily" else (751, "2005-05-20", "2019-10-04")
        if len(paths) != n or paths.date.iloc[[0, -1]].tolist() != [first, last] or not pd.to_datetime(paths.date).is_monotonic_increasing:
            raise RuntimeError("Saved training sample changed")
        p = model["parameters_decimal"]
        if name == "AR1-GJR-t":
            _, epsilon, h = ar_path(paths["return"].to_numpy(), p, backcast)
        else:
            epsilon, h = recursive_path(name.removesuffix("-t"), paths["return"].to_numpy(), p, backcast)
        np.testing.assert_allclose(epsilon, paths.epsilon_t, atol=1e-14, rtol=1e-10)
        np.testing.assert_allclose(h, paths.h_t, atol=1e-14, rtol=1e-10)
        observed = diagnostics(epsilon, epsilon/np.sqrt(h), LAGS[frequency])
        saved = pd.read_csv(tests_file, float_precision="round_trip")
        joint = pd.read_csv(engle_file, float_precision="round_trip")
        for row in observed:
            if row["test"] == "Ljung-Box":
                target = saved[(saved.model == name) & (saved.test == "Ljung-Box") &
                               (saved.series == row["series"]) & (saved.lag == row["lag"])].iloc[0]
            else:
                target = joint[(joint.model == name) & (joint.test == "joint_sign_size_bias")].iloc[0]
            np.testing.assert_allclose([row["statistic"], row["conventional_p"]],
                                      [target.statistic, target.p_value_approx], atol=1e-10, rtol=1e-10)
        histories = json.loads(attempts_file.read_text())
        histories = histories if name == "AR1-GJR-t" else [a for a in histories if a["model"] == name]
        starts = [(a["start"], a["starting_parameters_scaled"]) for a in histories]
        cases.append({"id": case_id, "frequency": frequency, "model": name, "nobs": n,
                      "start": first, "end": last, "parameters": p, "backcast": backcast,
                      "lags": list(LAGS[frequency]), "starts": starts, "observed": observed})
    return cases, {str(p.relative_to(ROOT)): sha256(p) for p in sorted(files)}


def install_guard(output):
    state = {"active": True}
    def audit(event, args):
        if event != "open" or not state["active"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if p == ROOT/"data" or ROOT/"data" in p.parents:
            raise RuntimeError("Original-data/holdout open prohibited")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ((BASE in p.parents and output not in p.parents) or ROOT/"figures" in p.parents):
            raise RuntimeError("Previous result/figure modification prohibited")
    sys.addaudithook(audit)
    return state


def worker_initialize(output):
    install_guard(Path(output))


def read_records(directory):
    compressed, pending = directory/"replications.jsonl.gz", directory/"replications.pending.jsonl"
    if compressed.exists():
        with gzip.open(compressed, "rt") as stream:
            return [json.loads(line) for line in stream]
    if pending.exists():
        # Reject a truncated/duplicate record; never silently drop one on resume.
        return [json.loads(line) for line in pending.read_text().splitlines()]
    return []


def write_comparison(cases, records, output):
    rows, convergence = [], []
    for case in cases:
        sample = records[case["id"]]
        for observed in case["observed"]:
            values = [r["statistics"][observed["key"]] if r["status"] == "ok" else np.nan for r in sample]
            calibration = bootstrap_tail(observed["statistic"], values)
            conventional = "reject" if observed["conventional_p"] < .05 else "do not reject"
            rows.append({"frequency": case["frequency"], "model": case["model"], **observed, **calibration,
                         "conventional_decision_5pct": conventional,
                         "decision_changed_5pct": (calibration["bootstrap_decision_5pct"] in ("reject", "do not reject")
                                                   and calibration["bootstrap_decision_5pct"] != conventional)})
        attempts = [a for r in sample for a in r["attempts"]]
        convergence.append({"frequency": case["frequency"], "model": case["model"], "requested": len(sample),
            "valid": sum(r["status"] == "ok" for r in sample),
            "simulation_failures": sum(r["status"] == "simulation_failure" for r in sample),
            "refit_failures": sum(r["status"] == "refit_failure" for r in sample),
            "numerical_filter_failures": sum(r["status"] == "numerical_filter_failure" for r in sample),
            "diagnostic_failures": sum(r["status"] == "diagnostic_failure" for r in sample),
            "optimizer_attempts": len(attempts), "unsuccessful_attempts": sum(not a["accepted"] for a in attempts),
            "attempts_with_warnings": sum(bool(a["warnings"]) for a in attempts),
            "nu_at_lower_bound": sum(r.get("parameters_decimal", {}).get("nu", 10) <= 2.050001 for r in sample),
            "nu_at_upper_bound": sum(r.get("parameters_decimal", {}).get("nu", 0) >= 499.999 for r in sample)})
    comparison, convergence = pd.DataFrame(rows), pd.DataFrame(convergence)
    comparison.to_csv(output/"comparison.csv", index=False, float_format="%.17g")
    convergence.to_csv(output/"convergence.csv", index=False)
    lines = ["# Part II: parametric-bootstrap residual diagnostics", "",
        "The four original fitted models are reused as generating nulls. Each replication simulates "
        "a complete training-length return path under iid unit-variance Student-t innovations, "
        "re-estimates all mean/variance/nu parameters of that same specification and recomputes "
        "the diagnostics. Saved original optimizer starts plus the generating parameters are tried; "
        "the highest finite converged likelihood is retained. No additional candidate is fitted.", "",
        "This is a **conditional finite-start bootstrap**: keep each frequency's original saved "
        "backcast fixed in simulation and refitting; initialize the first variance with the original "
        "library rule. Weekly AR uses r_0=0 and all 751 observations. Daily uses 3685. No warmup "
        "or unconditional-variance draw is used. This isolates conditional sampling calibration "
        "given the original initialization; it does not include uncertainty in a data-estimated "
        "backcast or approximate an unconditional stationary start. EGARCH-t's infinite "
        "unconditional variance is therefore neither ignored nor used to initialize simulation.", "",
        "Estimation retains 100*r, disabled automatic rescaling, robust cov_type, Student "
        "nu bounds [2.05,500], SLSQP maxiter 3000/ftol 1e-10, and the original mean/variance "
        "equations. Robust parameter covariances are not needed for these diagnostic statistics. "
        "The library residual filter is independently reconstructed; a non-finite or materially "
        "different unbounded recursion is explicitly a failed replication. No innovation/path "
        "is clipped and no failed draw is replaced. Original diagnostic definitions are preserved: "
        "LB uses df=lag (model_df=0); Engle-Ng is (n-1)*R^2 from z_t^2 on a constant, "
        "negative-news dummy and negative/positive lagged raw-innovation size terms.", "",
        "For B completed replications with K statistics >= observed, p_boot=(1+K)/(B+1). "
        "With 999 replications its resolution is 0.001. The plus-one convention avoids zero "
        "p-values but does not make this estimated composite-null bootstrap an exact test. "
        "MC SE is the plug-in sqrt(p_boot*(1-p_boot)/B); the interval is an exact binomial "
        "Clopper-Pearson tail-probability interval mapped through the plus-one formula. "
        "It describes simulation uncertainty conditional on fitted parameters, not parameter "
        "uncertainty in the true null. No multiplicity correction is made. Reject strictly "
        "when p<0.05; an interval crossing 0.05 flags Monte Carlo-sensitive decisions.", "",
        "Failed draws remain in the denominator of worst-case p bounds: "
        "[(K+1)/(B+1),(K+F+1)/(B+1)]. With failures the primary point p is missing, "
        "the successful-only estimate is separately labeled in CSV, and the MC interval "
        "envelopes complete-B binomial intervals for every possible missing exceedance "
        "count from 0 to F. MC SE is the largest plug-in SE over the failure p bounds. "
        "Thus neither failures nor their outcome dependence are silently ignored.", "",
        "| Frequency | Model | Diagnostic | Lag | Conventional p | Bootstrap p | MC SE | 95% MC interval | 5% decision |",
        "|---|---|---|---:|---:|---:|---:|---|---|"]
    for row in comparison.itertuples():
        label = "LB(z)" if row.series == "z_t" else "LB(z^2)" if row.key.startswith("LB_") else "Engle-Ng joint"
        p = f"{row.bootstrap_p:.3f}" if np.isfinite(row.bootstrap_p) else f"[{row.failure_p_lower:.3f},{row.failure_p_upper:.3f}] (failures)"
        decision = f"{'R' if row.conventional_decision_5pct == 'reject' else 'NR'} -> {'R' if row.bootstrap_decision_5pct == 'reject' else 'NR' if row.bootstrap_decision_5pct == 'do not reject' else '?'}"
        if row.decision_changed_5pct:
            decision = f"**{decision}**"
        if row.mc_interval_crosses_5pct:
            decision += " (MC-sensitive)"
        lines.append(f"| {row.frequency} | {row.model} | {label} | {row.lag} | {row.conventional_p:.4f} | {p} | "
                     f"{row.mc_standard_error:.4f} | [{row.mc_95_low:.3f}, {row.mc_95_high:.3f}] | {decision} |")
    lines += ["", "R=reject; NR=do not reject. Bold marks changed point/bounded decisions, not a ranking of models.", "",
              "## Computation and failures", "", "```text", convergence.to_string(index=False), "```", "",
              "Every replication and every optimizer attempt is retained in each model's compressed JSONL. "
              "An unsuccessful start is not a failed replication if another start yields an acceptable fit. "
              "Seeds use SeedSequence([master_seed,case_id,replication_id]); parallel scheduling does "
              "not alter a draw. Fingerprint-checked resume retains failures and never redraws them.", "",
              "## Interpretation limits", "",
              "Calibration is model-based under each fitted Student-t law and its conditional dynamics. "
              "It incorporates refitting rather than treating filtered residuals as directly observed iid data. "
              "It is not robustness to arbitrary innovation distributions, dependence, changing parameters "
              "or model misspecification. Heavy tails, near-boundary persistence, initialization and "
              "composite-null/bootstrap regularity still matter; no general validity theorem is claimed "
              "for these four finite-sample calibrations. In particular simulated finite paths do not "
              "establish finite population moments for EGARCH-t. Nonrejection does not establish iid "
              "innovations or an adequate variance specification. The mean lag-one HAC and ARCH-LM "
              "tests are not recalibrated here, and NIC, distribution, IC and moment evidence are unchanged. "
              "The effect on the approved model selection is discussed separately in assessment.md.", "", "## Sources", ""]
    lines += [f"- [{name}]({url})" for name, url in REFERENCES.items()]
    (output/"comparison.md").write_text("\n".join(lines)+"\n")
    return comparison, convergence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replications", type=int, default=REPLICATIONS)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if args.replications < 1 or args.workers < 1:
        parser.error("Positive replications/workers required")
    for protected in (ROOT/"data", ROOT/"scripts", ROOT/"tests", ROOT/"figures"):
        if output == protected or protected in output.parents or output in protected.parents:
            parser.error("Output cannot overlap original data/code/tests/figures")
    if (output == BASE or BASE in output.parents) and output != OUTPUT and OUTPUT not in output.parents:
        parser.error("Output cannot replace previous Part II results")
    guard = install_guard(output)
    began = time.monotonic()
    try:
        cases, sources = load_cases()
        code = {str(p.relative_to(ROOT)): sha256(p) for p in (
            Path(__file__), ROOT/"scripts/part2_student_models.py", ROOT/"scripts/part2_volatility_models.py",
            ROOT/"scripts/part2_weekly_ar_gjr.py", ROOT/"scripts/compare_part2_models.py", ROOT/"scripts/fit_part2_garch.py")}
        settings = {"schema": 1, "replications_per_model": args.replications, "seed": args.seed,
                    "cases": cases, "options": OPTIONS, "input_sha256": sources, "code_sha256": code,
                    "initialization": "conditional on saved fixed backcast; no warmup; AR r0=0"}
        output.mkdir(parents=True, exist_ok=True)
        settings_file = output/"run_settings.json"
        if settings_file.exists():
            if not args.resume or json.loads(settings_file.read_text()) != json.loads(json.dumps(settings)):
                raise RuntimeError("Existing run requires --resume and identical code/input/settings fingerprints")
        else:
            write_json(settings_file, settings)
        records = {}
        with ProcessPoolExecutor(max_workers=args.workers, initializer=worker_initialize, initargs=(str(output),)) as pool:
            for case in cases:
                directory = output/case["frequency"]/case["model"]
                directory.mkdir(parents=True, exist_ok=True)
                saved = read_records(directory)
                ids = [r["replication"] for r in saved]
                if ids != list(range(1, len(ids)+1)) or len(ids) > args.replications:
                    raise RuntimeError("Non-sequential/duplicate/excess saved replication IDs")
                if len(saved) < args.replications:
                    jobs = ((case, i, args.seed) for i in range(len(saved)+1, args.replications+1))
                    with (directory/"replications.pending.jsonl").open("a") as stream:
                        for result in pool.map(run_replication, jobs, chunksize=1):
                            stream.write(json.dumps(result, allow_nan=False, separators=(",", ":"))+"\n")
                            stream.flush()
                            saved.append(result)
                            if len(saved) % 25 == 0 or len(saved) == args.replications:
                                print(f"{case['frequency']} {case['model']}: {len(saved)}/{args.replications}; "
                                      f"failed={sum(r['status'] != 'ok' for r in saved)}; elapsed={time.monotonic()-began:.1f}s", flush=True)
                    with (directory/"replications.jsonl.gz").open("wb") as raw:
                        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
                            for record in saved:
                                compressed.write((json.dumps(record, allow_nan=False, separators=(",", ":"))+"\n").encode())
                    assert len(read_records(directory)) == args.replications
                    (directory/"replications.pending.jsonl").unlink()
                records[case["id"]] = saved
                flat = [{"replication": r["replication"], "status": r["status"],
                         "attempts": len(r["attempts"]), "failed_attempts": sum(not a["accepted"] for a in r["attempts"]),
                         "error": r.get("error"), **(r["statistics"] or {})} for r in saved]
                pd.DataFrame(flat).to_csv(directory/"replications.csv", index=False, float_format="%.17g")
        comparison, convergence = write_comparison(cases, records, output)
        if any(sha256(ROOT/p) != digest for p, digest in sources.items()):
            raise RuntimeError("A source artifact changed")
        write_json(output/"manifest.json", {**settings, "python": platform.python_version(),
            "packages": {p: importlib.metadata.version(p) for p in ("arch", "numpy", "pandas", "scipy", "statsmodels")},
            "workers": args.workers, "runtime_data_open_and_previous_output_write_guard": True,
            "holdout_used": False, "additional_candidate_models": 0, "references": REFERENCES,
            "completed_slots": sum(len(v) for v in records.values()),
            "failed_replications": int(convergence[["simulation_failures", "refit_failures", "numerical_filter_failures", "diagnostic_failures"]].to_numpy().sum())})
        print(comparison[["frequency", "model", "key", "conventional_p", "bootstrap_p", "decision_changed_5pct"]].to_string(index=False), flush=True)
        print(f"Complete: {output}", flush=True)
    finally:
        guard["active"] = False


if __name__ == "__main__":
    main()

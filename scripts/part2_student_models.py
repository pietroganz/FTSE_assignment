"""The six prescribed Student-t fits and distribution-specific moment checks.

EGARCH retains arch's sqrt(2/pi) centering. The equivalent Student-centered
intercept and its full delta-method covariance are reported separately.
"""

import warnings

import numpy as np
import pandas as pd
from arch import arch_model
from arch.univariate import ConstantMean, StudentsT
from scipy import integrate, special, stats

try:
    from .part2_volatility_models import IGARCH11, NORMAL_ABS_MEAN, OPTIONS, SCALE
except ImportError:
    from part2_volatility_models import IGARCH11, NORMAL_ABS_MEAN, OPTIONS, SCALE


STUDENT_MODELS = {"daily": ("GJR-t", "EGARCH-t"),
                  "weekly": ("GARCH-t", "IGARCH-t", "GJR-t", "EGARCH-t")}


def student_abs_mean(nu):
    if nu <= 2:
        raise ValueError("Unit-variance Student innovations require nu>2")
    return float(np.exp(.5 * np.log(nu - 2) + special.gammaln((nu - 1) / 2)
                        - .5 * np.log(np.pi) - special.gammaln(nu / 2)))


def student_abs_mean_derivative(nu):
    return student_abs_mean(nu) * (.5 / (nu - 2) + .5 * special.digamma((nu - 1) / 2)
                                  - .5 * special.digamma(nu / 2))


def innovation_distribution(nu=None):
    return stats.norm() if nu is None else stats.t(df=nu, scale=np.sqrt((nu - 2) / nu))


def build_student_model(name, returns):
    base = name.removesuffix("-t")
    if base == "IGARCH":
        return ConstantMean(SCALE * returns, hold_back=0, volatility=IGARCH11(),
                            distribution=StudentsT(), rescale=False)
    return arch_model(SCALE * returns, mean="Constant", vol="EGARCH" if base == "EGARCH" else "GARCH",
                      p=1, o=int(base in ("GJR", "EGARCH")), q=1, dist="StudentsT",
                      hold_back=0, rescale=False)


def fit_student_attempts(name, returns, backcast, starts):
    best, attempts = None, []
    for label, start in starts:
        model = build_student_model(name, returns)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fit = model.fit(disp="off", update_freq=0, cov_type="robust", show_warning=True,
                            starting_values=start, backcast=backcast * SCALE**2,
                            options=OPTIONS.copy())
        opt = fit.optimization_result
        acceptable = bool(opt.success and fit.convergence_flag == 0 and np.isfinite(fit.loglikelihood)
                          and np.isfinite(fit.params).all())
        attempts.append({"model": name, "start": label,
                         "starting_parameters_scaled": None if start is None else list(map(float, start)),
                         "success": bool(opt.success), "status": int(opt.status),
                         "convergence_flag": int(fit.convergence_flag), "message": str(opt.message),
                         "iterations": int(opt.nit), "function_evaluations": int(opt.nfev),
                         "log_likelihood_scaled": float(fit.loglikelihood),
                         "parameters_scaled": fit.params.to_dict(),
                         "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]})
        if acceptable and (best is None or fit.loglikelihood > best.loglikelihood):
            best = fit
    if best is None:
        raise RuntimeError(f"No converged finite {name} fit")
    return best, attempts


def scaled_gaussian_start(parameters, base, nu):
    names = ["mu", "omega", "alpha[1]"] + (["gamma[1]"] if base in ("GJR", "EGARCH") else [])
    if base != "IGARCH":
        names.append("beta[1]")
    p = parameters.copy()
    p["mu"] *= SCALE
    p["omega"] = (p["omega"] + 2 * (1 - p["beta[1]"]) * np.log(SCALE)
                  if base == "EGARCH" else p["omega"] * SCALE**2)
    return [p[n] for n in names] + [nu]


def fit_student_candidates(returns, gaussian_results, backcast, frequency):
    fits, history, nesting = {}, [], {}
    order = (("IGARCH-t", "GARCH-t", "GJR-t", "EGARCH-t") if frequency == "weekly"
             else STUDENT_MODELS[frequency])
    for name in order:
        base = name.removesuffix("-t")
        p = gaussian_results[base]["parameters"]
        starts = [("default", None)] + [(f"Gaussian_nu_{nu}", scaled_gaussian_start(p, base, nu))
                                        for nu in (5., 10., 30.)]
        if name == "GARCH-t":
            r = fits["IGARCH-t"].params
            starts.append(("exact_IGARCH_boundary", [r["mu"], r["omega"], r["alpha[1]"],
                                                    1 - r["alpha[1]"], r["nu"]]))
        if name == "GJR-t" and "GARCH-t" in fits:
            r = fits["GARCH-t"].params
            starts.append(("nested_GARCH_t", [r["mu"], r["omega"], r["alpha[1]"], 0., r["beta[1]"], r["nu"]]))
        fits[name], attempts = fit_student_attempts(name, returns, backcast, starts)
        history.extend(attempts)
    if frequency == "weekly":
        tolerance = max(1e-6, 1e-8 * abs(float(fits["GARCH-t"].loglikelihood)))
        difference = float(fits["IGARCH-t"].loglikelihood - fits["GARCH-t"].loglikelihood)
        if difference > tolerance:
            raise RuntimeError("Restricted IGARCH-t exceeds unrestricted GARCH-t likelihood")
        if fits["GARCH-t"].loglikelihood > fits["GJR-t"].loglikelihood + tolerance:
            raise RuntimeError("GJR-t has a lower likelihood than its nested GARCH-t start")
        nesting = {"IGARCH_t_minus_GARCH_t": difference, "tolerance": tolerance,
                   "GARCH_t_minus_GJR_t": float(fits["GARCH-t"].loglikelihood - fits["GJR-t"].loglikelihood)}
    return {name: fits[name] for name in STUDENT_MODELS[frequency]}, history, nesting


def student_parameters(name, fit):
    base = name.removesuffix("-t")
    names = list(fit.params.index)
    values = fit.params.to_numpy().copy()
    jacobian = np.eye(len(values))
    values[0] /= SCALE
    jacobian[0, 0] = 1 / SCALE
    if base == "EGARCH":
        bi = names.index("beta[1]")
        values[1] -= 2 * (1 - values[bi]) * np.log(SCALE)
        jacobian[1, bi] = 2 * np.log(SCALE)
    else:
        values[1] /= SCALE**2
        jacobian[1, 1] = 1 / SCALE**2
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        covariance_scaled = fit.param_cov.to_numpy()
    free_covariance = jacobian @ covariance_scaled @ jacobian.T
    free_names = names.copy()
    if base == "IGARCH":
        expansion = np.vstack([np.eye(len(values)), -np.eye(len(values))[names.index("alpha[1]")]])
        values = np.r_[values, 1 - values[names.index("alpha[1]")]]
        covariance = expansion @ free_covariance @ expansion.T
        names.append("beta[1]")
    else:
        covariance = free_covariance
    se = np.sqrt(np.diag(covariance))
    if not np.isfinite(covariance).all() or not (se > 0).all():
        raise RuntimeError("Invalid Student likelihood sandwich covariance")
    z = values / se
    table = pd.DataFrame({"model": name, "parameter": names, "estimate": values,
                          "robust_std_error": se, "wald_z": z,
                          "p_value_two_sided_normal": 2 * stats.norm.sf(abs(z)),
                          "log_p_value_two_sided_normal": np.log(2) + stats.norm.logsf(abs(z)),
                          "derived_parameter": [base == "IGARCH" and n == "beta[1]" for n in names]})
    table["unit"] = ["decimal_return" if n == "mu" else "log_decimal_variance_intercept"
                     if n == "omega" and base == "EGARCH" else "decimal_return_squared"
                     if n == "omega" else "dimensionless" for n in names]
    # nu=0 is outside the parameter space; nu/SE is not a Gaussianity test.
    table["test_note"] = "Conventional zero-null Wald approximation; boundary caveats apply"
    table.loc[table.parameter == "nu", ["wald_z", "p_value_two_sided_normal", "log_p_value_two_sided_normal"]] = np.nan
    table.loc[table.parameter == "nu", "test_note"] = "No zero-null Wald test: nu=0 is inadmissible; Gaussian limit is nu=infinity"
    parameters = dict(zip(names, map(float, values)))
    info = {"free_parameter_names": free_names, "free_covariance_decimal": free_covariance.tolist(),
            "reported_parameter_names": names, "reported_covariance_decimal": covariance.tolist(),
            "covariance_condition_scaled": float(np.linalg.cond(covariance_scaled)),
            "covariance_min_eigenvalue_scaled": float(np.linalg.eigvalsh(covariance_scaled).min()),
            "covariance_warnings": [f"{w.category.__name__}: {w.message}" for w in caught]}
    if base == "EGARCH":
        nu, alpha = parameters["nu"], parameters["alpha[1]"]
        difference = student_abs_mean(nu) - NORMAL_ABS_MEAN
        gradient = np.zeros(len(names))
        gradient[names.index("omega")] = 1
        gradient[names.index("alpha[1]")] = difference
        gradient[names.index("nu")] = alpha * student_abs_mean_derivative(nu)
        info["equivalent_Student_centered_omega_decimal"] = parameters["omega"] + alpha * difference
        info["equivalent_Student_centered_omega_robust_se"] = float(np.sqrt(gradient @ covariance @ gradient))
        info["student_abs_innovation_expectation"] = student_abs_mean(nu)
        info["centering_used_in_filter"] = float(NORMAL_ABS_MEAN)
    return parameters, table, info


def student_egarch_log_moment(order, p):
    """Finite-case log E[h^order]; divergent cases are classified beforehand."""
    a, g, b, nu = p["alpha[1]"], p.get("gamma[1]", 0.), p["beta[1]"], p["nu"]
    if a == 0 and g == 0:
        return order * p["omega"] / (1 - b)
    law = innovation_distribution(nu)
    total, power = order * p["omega"] / (1 - b), 1.
    for _ in range(100000):
        t = order * power
        slopes = t * np.array([a + g, a - g])
        if (slopes > 0).any():
            raise ValueError("A Student-t positive exponential-tail moment diverges")
        value = integrate.quad(lambda z: (np.exp(slopes[0] * z) + np.exp(slopes[1] * z))
                               * law.pdf(z), 0, np.inf, epsabs=1e-11)[0]
        total += -t * a * NORMAL_ABS_MEAN + np.log(value)
        power *= b
        if abs(power) < 1e-10:
            return float(total)
    raise RuntimeError("Student EGARCH finite moment product did not converge")


def student_properties(name, p):
    base = name.removesuffix("-t")
    w, a, b, g, nu = p["omega"], p["alpha[1]"], p["beta[1]"], p.get("gamma[1]", 0.), p["nu"]
    law = innovation_distribution(nu)
    kappa = 3 * (nu - 2) / (nu - 4) if nu > 4 else None
    out = {"innovation_law": "iid unit-variance Student-t at the fitted nu; a maintained distributional model",
           "nu": nu, "innovation_fourth_moment_exists": bool(nu > 4),
           "innovation_pearson_kurtosis": kappa, "student_abs_innovation_expectation": student_abs_mean(nu),
           "unconditional_variance": None, "unconditional_pearson_kurtosis": None}
    if base == "EGARCH":
        stationary = abs(b) < 1
        exponential = bool((b >= 0 and a + abs(g) <= 0) or (a == 0 and g == 0))
        second = bool(stationary and exponential)
        fourth = bool(second and nu > 4)
        out.update({"positivity_satisfied": True, "persistence_measure": b,
                    "persistence_definition": "beta in log conditional variance",
                    "strict_stationarity": bool(stationary), "covariance_stationarity": second,
                    "fourth_moment_exists": fourth,
                    "positive_exponential_moments_exist": exponential,
                    "absolute_first_return_moment_exists": second,
                    "positive_tail_exponent_slope": a + g, "negative_tail_exponent_slope": a - g,
                    "strict_stationarity_condition": "|beta|<1 and E|g(Z)|<infinity; nu>2 suffices for g's second moment",
                    "moment_condition": "E[h^s] needs every E exp(s*beta^j*g(Z)) finite. Student polynomial tails require both s*beta^j*(alpha+/-gamma)<=0; nu>4 is also needed for E[r^4].",
                    "variance_status": "finite" if second else "infinite" if stationary else "no_stationary_law",
                    "kurtosis_status": "finite" if fourth else "undefined_infinite_variance" if not second else "infinite_fourth_moment",
                    "asymmetric_leverage_response": bool(g < 0),
                    "expected_log_variance_if_stationary": (w + a * (student_abs_mean(nu) - NORMAL_ABS_MEAN)) / (1 - b) if stationary else None})
        if second:
            lm = student_egarch_log_moment(1., p)
            out["unconditional_variance"] = float(np.exp(lm))
            if fourth:
                out["unconditional_pearson_kurtosis"] = float(kappa * np.exp(student_egarch_log_moment(2., p) - 2 * lm))
    else:
        positive = w > 0 and a >= 0 and b >= 0 and a + g >= 0
        persistence = 1. if base == "IGARCH" else a + b + g / 2
        def integrand(z):
            return (np.log(b + a * z*z) + np.log(b + (a + g) * z*z)) * law.pdf(z)
        log_a, error = integrate.quad(integrand, 0, np.inf, epsabs=1e-10, epsrel=1e-10)
        second = bool(positive and persistence < 1)
        shock_second = a*a + a*g + g*g / 2
        coefficient = (b*b + 2*b*(a+g/2) + kappa * shock_second) if kappa is not None else None
        fourth = bool(second and nu > 4 and coefficient < 1)
        out.update({"positivity_satisfied": bool(positive), "persistence_measure": float(persistence),
                    "persistence_definition": "alpha+beta=1 exactly" if base == "IGARCH" else "alpha+beta+gamma/2 under the fitted symmetric Student law",
                    "strict_stationarity": bool(positive and log_a < 0), "covariance_stationarity": second,
                    "fourth_moment_exists": fourth,
                    "strict_stationarity_condition": "positivity and E log[beta+(alpha+gamma*I(Z<0))*Z^2]<0 under fitted standardized Student-t",
                    "moment_condition": "Finite variance: p=alpha+beta+gamma/2<1. Finite fourth: nu>4 and beta^2+2*beta*(alpha+gamma/2)+kappa_Z*(alpha^2+alpha*gamma+gamma^2/2)<1.",
                    "variance_recursion_log_expectation": float(log_a), "quadrature_error": float(error),
                    "fourth_moment_coefficient": float(coefficient) if coefficient is not None else None,
                    "variance_status": "finite" if second else "infinite" if positive and log_a < 0 else "no_stationary_law",
                    "kurtosis_status": "finite" if fourth else "infinite_fourth_moment" if second else "undefined_infinite_variance",
                    "asymmetric_leverage_response": bool(g > 0)})
        if second:
            out["unconditional_variance"] = float(w / (1 - persistence))
        if fourth:
            out["unconditional_pearson_kurtosis"] = float(kappa * (1 - persistence**2) / (1 - coefficient))
    persistence = abs(out["persistence_measure"])
    out["response_half_life_observations"] = float(np.log(.5) / np.log(persistence)) if 0 < persistence < 1 else None
    return out

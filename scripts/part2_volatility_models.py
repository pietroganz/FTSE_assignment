"""Estimation, transformations and Gaussian-law properties for Part II candidates.

IGARCH has two free variance parameters: omega and alpha. beta=1-alpha is
substituted into the exact same arch GARCH recursion at every likelihood call.
No near-unit approximation, penalty or unrestricted covariance is used.
"""

import warnings

import numpy as np
import pandas as pd
from arch import arch_model
from arch.univariate import ConstantMean, GARCH, Normal
from scipy import integrate, special, stats


SCALE = 100.0
NORMAL_ABS_MEAN = np.sqrt(2 / np.pi)
MODELS = ("GARCH", "IGARCH", "GJR", "EGARCH")
OPTIONS = {"maxiter": 3000, "ftol": 1e-10}


class IGARCH11(GARCH):
    """Exactly integrated GARCH(1,1), parameterized by (omega, alpha).

    This component supports estimation and simulation. The comparison uses
    independent forward simulations and does not request arch forecasts.
    """

    def __init__(self):
        super().__init__(p=1, o=0, q=1)
        self._num_params = 2
        self._name = "IGARCH(1,1), beta=1-alpha"
        self._engine = GARCH(p=1, o=0, q=1)

    def parameter_names(self):
        return ["omega", "alpha[1]"]

    def bounds(self, resids):
        return self._engine.bounds(resids)[:2]

    def constraints(self):
        return np.array([[1., 0.], [0., 1.], [0., -1.]]), np.array([0., 0., -1.])

    def starting_values(self, resids):
        return np.array([0.005 * np.mean(np.asarray(resids)**2), 0.05])

    def compute_variance(self, parameters, resids, sigma2, backcast, var_bounds):
        omega, alpha = parameters
        return self._engine.compute_variance(
            np.array([omega, alpha, 1 - alpha]), resids, sigma2, backcast, var_bounds)

    def simulate(self, parameters, nobs, rng, burn=500, initial_value=None):
        omega, alpha = parameters
        if initial_value is None:
            raise ValueError("IGARCH simulation requires an explicit finite initial variance")
        return self._engine.simulate([omega, alpha, 1 - alpha], nobs, rng, burn, initial_value)

    def forecast(self, *args, **kwargs):
        raise NotImplementedError("This IGARCH component is for estimation/simulation; no forecasts are requested")


def build_model(name, scaled_returns):
    if name == "IGARCH":
        return ConstantMean(scaled_returns, hold_back=0, volatility=IGARCH11(),
                            distribution=Normal(), rescale=False)
    return arch_model(scaled_returns, mean="Constant", vol="EGARCH" if name == "EGARCH" else "GARCH",
                      p=1, o=int(name in ("GJR", "EGARCH")), q=1, dist="normal",
                      hold_back=0, rescale=False)


def fit_attempts(name, returns, backcast, starts):
    """Keep the highest finite likelihood among converged deterministic starts."""
    best, attempts = None, []
    for label, starting in starts:
        model = build_model(name, SCALE * returns)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fit = model.fit(disp="off", update_freq=0, cov_type="robust", show_warning=True,
                            starting_values=starting, backcast=backcast * SCALE**2,
                            options=OPTIONS.copy())
        optimizer = fit.optimization_result
        acceptable = (bool(optimizer.success) and fit.convergence_flag == 0
                      and np.isfinite(fit.loglikelihood) and np.isfinite(fit.params).all())
        attempts.append({
            "model": name, "start": label, "start_parameters_scaled": None if starting is None else list(map(float, starting)),
            "success": bool(optimizer.success), "status": int(optimizer.status),
            "convergence_flag": int(fit.convergence_flag), "message": str(optimizer.message),
            "iterations": int(optimizer.nit), "function_evaluations": int(optimizer.nfev),
            "log_likelihood_scaled": float(fit.loglikelihood),
            "parameters_scaled": fit.params.to_dict(),
            "warnings": [f"{w.category.__name__}: {w.message}" for w in caught],
        })
        if acceptable and (best is None or fit.loglikelihood > best.loglikelihood):
            best = fit
    if best is None:
        raise RuntimeError(f"No converged finite {name} fit; inspect optimizer attempts")
    return best, attempts


def fit_candidates(returns, baseline_parameters, backcast):
    """Fit exact restriction first, then seed its unrestricted parent at that point."""
    y = SCALE * returns
    mu, variance = float(y.mean()), float(y.var())
    integrated, attempts = fit_attempts("IGARCH", returns, backcast, [
        ("default", None),
        ("alpha_002", [mu, variance * .002, .02]),
        ("alpha_012", [mu, variance * .01, .12]),
    ])
    restricted = integrated.params
    baseline_start = np.array([baseline_parameters["mu"] * SCALE,
                               baseline_parameters["omega"] * SCALE**2,
                               baseline_parameters["alpha[1]"], baseline_parameters["beta[1]"]])
    restricted_start = np.array([restricted["mu"], restricted["omega"],
                                 restricted["alpha[1]"], 1 - restricted["alpha[1]"]])
    garch, history = fit_attempts("GARCH", returns, backcast, [
        ("saved_baseline", baseline_start), ("IGARCH_boundary", restricted_start), ("default", None)])
    attempts.extend(history)
    p = garch.params
    gjr, history = fit_attempts("GJR", returns, backcast, [
        ("nested_GARCH", [p["mu"], p["omega"], p["alpha[1]"], 0., p["beta[1]"]]),
        ("asymmetric", [mu, variance * .01, .02, .10, .92]), ("default", None)])
    attempts.extend(history)
    egarch, history = fit_attempts("EGARCH", returns, backcast, [
        ("default", None),
        ("leverage_persistent", [mu, .02 * np.log(variance), .10, -.10, .98]),
        ("leverage_moderate", [mu, .10 * np.log(variance), .20, -.10, .90]),
        ("symmetric_start", [mu, .04 * np.log(variance), .15, 0., .96]),
    ])
    attempts.extend(history)
    tolerance = max(1e-6, 1e-8 * abs(float(garch.loglikelihood)))
    if integrated.loglikelihood > garch.loglikelihood + tolerance:
        raise RuntimeError("Restricted IGARCH likelihood exceeds its unrestricted GARCH parent")
    if garch.loglikelihood > gjr.loglikelihood + tolerance:
        raise RuntimeError("GJR likelihood is below its nested GARCH start")
    return {"GARCH": garch, "IGARCH": integrated, "GJR": gjr, "EGARCH": egarch}, attempts, tolerance


def decimal_parameters(name, fit):
    """Transform means, intercepts and the FULL robust covariance to decimal units."""
    names = list(fit.params.index)
    parameters = fit.params.to_numpy().copy()
    jacobian = np.eye(len(parameters))
    parameters[0] /= SCALE
    jacobian[0, 0] = 1 / SCALE
    if name == "EGARCH":
        beta_index = names.index("beta[1]")
        parameters[1] -= 2 * (1 - parameters[beta_index]) * np.log(SCALE)
        jacobian[1, beta_index] = 2 * np.log(SCALE)
    else:
        parameters[1] /= SCALE**2
        jacobian[1, 1] = 1 / SCALE**2
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        covariance_scaled = fit.param_cov.to_numpy()
    covariance_free = jacobian @ covariance_scaled @ jacobian.T
    free_names = names.copy()
    if name == "IGARCH":
        # beta is derived, not a fourth free parameter. Its SE equals alpha's.
        expansion = np.array([[1., 0., 0.], [0., 1., 0.], [0., 0., 1.], [0., 0., -1.]])
        parameters = np.r_[parameters, 1 - parameters[2]]
        names.append("beta[1]")
        covariance = expansion @ covariance_free @ expansion.T
    else:
        covariance = covariance_free
    se = np.sqrt(np.diag(covariance))
    if not np.isfinite(covariance).all() or not (se > 0).all():
        raise RuntimeError(f"Invalid robust covariance for {name}")
    z = parameters / se
    table = pd.DataFrame({
        "model": name, "parameter": names, "estimate": parameters, "robust_std_error": se,
        "wald_z": z, "p_value_two_sided_normal": 2 * stats.norm.sf(np.abs(z)),
        "log_p_value_two_sided_normal": np.log(2.) + stats.norm.logsf(np.abs(z)),
        "derived_parameter": [name == "IGARCH" and p == "beta[1]" for p in names],
        "unit": ["decimal_return" if p == "mu" else
                 "log_decimal_variance_intercept" if p == "omega" and name == "EGARCH" else
                 "decimal_return_squared" if p == "omega" else "dimensionless" for p in names],
    })
    info = {"free_parameter_names": free_names, "free_covariance_decimal": covariance_free.tolist(),
            "reported_parameter_names": names, "reported_covariance_decimal": covariance.tolist(),
            "covariance_condition_scaled": float(np.linalg.cond(covariance_scaled)),
            "covariance_min_eigenvalue_scaled": float(np.linalg.eigvalsh(covariance_scaled).min()),
            "covariance_warnings": [f"{w.category.__name__}: {w.message}" for w in caught]}
    return dict(zip(names, map(float, parameters))), table, info


def recursive_path(name, returns, parameters, backcast):
    """Unbounded model recursion, independent of arch's numerical safeguards."""
    p = parameters
    epsilon = returns - p["mu"]
    omega, alpha, beta, gamma = p["omega"], p["alpha[1]"], p["beta[1]"], p.get("gamma[1]", 0.)
    h = np.empty(len(returns))
    if name == "EGARCH":
        log_h = omega + beta * np.log(backcast)
        h[0] = np.exp(log_h)
        for t in range(1, len(h)):
            z = epsilon[t - 1] / np.sqrt(h[t - 1])
            log_h = omega + beta * log_h + alpha * (abs(z) - NORMAL_ABS_MEAN) + gamma * z
            h[t] = np.exp(log_h)
    else:
        h[0] = omega + (alpha + gamma / 2 + beta) * backcast
        for t in range(1, len(h)):
            h[t] = omega + (alpha + gamma * (epsilon[t - 1] < 0)) * epsilon[t - 1]**2 + beta * h[t - 1]
    return epsilon, h


def log_mgf_egarch(t, alpha, gamma):
    """log E exp(t*[alpha*(|Z|-sqrt(2/pi))+gamma*Z]), Z standard normal."""
    if abs(t) * (abs(alpha) + abs(gamma)) < 1e-5:
        return .5 * t**2 * (alpha**2 * (1 - 2 / np.pi) + gamma**2)
    values = t * np.array([alpha + gamma, alpha - gamma])
    return float(-t * alpha * NORMAL_ABS_MEAN
                 + special.logsumexp(.5 * values**2 + special.log_ndtr(values)))


def egarch_log_variance_moment(order, omega, alpha, gamma, beta):
    if abs(beta) >= 1:
        raise ValueError("A causal stationary EGARCH log variance requires |beta|<1")
    total = order * omega / (1 - beta)
    power = 1.
    for j in range(100000):
        total += log_mgf_egarch(order * power, alpha, gamma)
        power *= beta
        if abs(power) < 1e-10:
            return float(total), j + 1
    raise RuntimeError("EGARCH moment product did not converge")


def gaussian_properties(name, parameters):
    """Point-estimate conditions under the iid Gaussian WORKING innovation law.

    QML does not establish that the real innovations follow that law. For GJR,
    delta=E[Z^2 I(Z<0)]=1/2 is specifically the symmetric-law assumption.
    """
    p = parameters
    omega, alpha, beta, gamma = p["omega"], p["alpha[1]"], p["beta[1]"], p.get("gamma[1]", 0.)
    out = {"innovation_law_for_properties": "iid N(0,1), a working assumption, not established by Gaussian QML"}
    if name == "EGARCH":
        stationary = abs(beta) < 1
        out.update({"positivity_satisfied": True, "persistence_measure": beta,
                    "persistence_definition": "beta in log conditional variance",
                    "strict_stationarity_gaussian": stationary,
                    "covariance_stationarity_gaussian": stationary,
                    "fourth_moment_gaussian": stationary,
                    "strict_stationarity_condition": "|beta|<1 and finite log-innovation moment (satisfied for Gaussian Z)",
                    "moment_condition": "Under Gaussian Z and |beta|<1, all positive return moments exist; other innovation laws require appropriate exponential moments",
                    "variance_recursion_log_expectation": None,
                    "asymmetric_leverage_response": bool(gamma < 0)})
        if stationary:
            log_first, iterations = egarch_log_variance_moment(1., omega, alpha, gamma, beta)
            log_second, _ = egarch_log_variance_moment(2., omega, alpha, gamma, beta)
            out.update({"unconditional_variance_gaussian": float(np.exp(log_first)),
                        "unconditional_pearson_kurtosis_gaussian": float(3 * np.exp(log_second - 2 * log_first)),
                        "egarch_moment_product_terms": iterations})
        else:
            out.update({"unconditional_variance_gaussian": None, "unconditional_pearson_kurtosis_gaussian": None})
    else:
        positivity = omega > 0 and alpha >= 0 and beta >= 0 and alpha + gamma >= 0
        persistence = 1. if name == "IGARCH" else alpha + gamma / 2 + beta
        second_coefficient = beta**2 + 2 * beta * (alpha + gamma / 2) + 3 * (alpha**2 + alpha * gamma + gamma**2 / 2)
        def integrand(z):
            pos = beta + alpha * z**2
            neg = beta + (alpha + gamma) * z**2
            return float((np.log(pos) + np.log(neg)) * stats.norm.pdf(z))
        if positivity and (alpha != 0 or gamma != 0 or beta > 0):
            log_expectation, error = integrate.quad(integrand, 0., np.inf, epsabs=1e-10, epsrel=1e-10)
        else:
            log_expectation, error = -np.inf if positivity else np.nan, 0.
        finite_variance = bool(positivity and persistence < 1)
        finite_fourth = bool(finite_variance and second_coefficient < 1)
        out.update({"positivity_satisfied": bool(positivity), "persistence_measure": float(persistence),
                    "persistence_definition": "alpha+beta (fixed at 1)" if name == "IGARCH" else
                    "alpha+beta+gamma/2 under symmetric unit-variance innovations" if name == "GJR" else "alpha+beta",
                    "strict_stationarity_gaussian": bool(positivity and log_expectation < 0),
                    "covariance_stationarity_gaussian": finite_variance,
                    "fourth_moment_gaussian": finite_fourth,
                    "strict_stationarity_condition": "E log[beta+(alpha+gamma*I(Z<0))*Z^2]<0, with positivity",
                    "variance_recursion_log_expectation": float(log_expectation) if np.isfinite(log_expectation) else None,
                    "log_expectation_quadrature_error": float(error),
                    "fourth_moment_coefficient_gaussian": float(second_coefficient),
                    "moment_condition": "For return moment 2q, E[(beta+(alpha+gamma*I(Z<0))*Z^2)^q]<1 and E|Z|^(2q)<infinity; for q=1, persistence<1; for q=2, coefficient<1",
                    "unconditional_variance_gaussian": float(omega / (1 - persistence)) if finite_variance else None,
                    "unconditional_pearson_kurtosis_gaussian": float(3 * (1 - persistence**2) / (1 - second_coefficient)) if finite_fourth else None,
                    "asymmetric_leverage_response": bool(gamma > 0)})
    persistence = abs(out["persistence_measure"])
    out["response_half_life_observations"] = float(np.log(.5) / np.log(persistence)) if 0 < persistence < 1 else None
    return out


def fixed_nic(name, parameters, x, reference_h):
    p = parameters
    if name == "EGARCH":
        z = np.asarray(x) / np.sqrt(reference_h)
        return np.exp(p["omega"] + p["beta[1]"] * np.log(reference_h)
                      + p["alpha[1]"] * (np.abs(z) - NORMAL_ABS_MEAN) + p["gamma[1]"] * z)
    return (p["omega"] + p["beta[1]"] * reference_h
            + (p["alpha[1]"] + p.get("gamma[1]", 0.) * (np.asarray(x) < 0)) * np.asarray(x)**2)

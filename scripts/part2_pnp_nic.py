"""Fixed-state partially nonparametric NICs for the two selected Part II fits.

Gaussian-QML recursive linear-spline reference, following Engle--Ng section III.
Only saved training artifacts are read. The spline is NEVER plotted as a curve.
This diagnostic does not refit/select a parametric model or produce forecasts.
"""

import importlib.metadata
import json
import os
import platform
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.signal import lfilter

try:
    from .compare_part2_models import ROOT, sha256, write_json
    from .part2_volatility_models import fixed_nic
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json
    from part2_volatility_models import fixed_nic


BASE = ROOT / "results" / "part2"
OUTPUT = BASE / "pnp_nic"
FIGURES = ROOT / "figures" / "part2" / "pnp_nic"
KNOTS = np.arange(-4., 5.)
SPARSE = 20
FLOOR = 1e-8  # Scaled variance; a numerical constraint, not data truncation.
OPTIONS = {"maxiter": 3000, "ftol": 1e-12}
REFERENCES = {
    "Engle and Ng (1993), section III, PNP recursive linear spline":
        "https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x",
    "Cavaliere lecture, slides 30 and 41, graphical presentation only":
        "https://drive.google.com/file/d/1ZZ1spmeoI7KWznHfz5flwD4Q1lMjnuBM/view",
    "Bartlett HAC bandwidth convention":
        "https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html",
}
LIMITATIONS = (
    "The fixed-knot PNP is a finite-dimensional conditional Gaussian-QML reference, "
    "not a nonparametrically consistent estimator without further sieve arguments. "
    "Gaussian QML does not require Gaussian innovations, but needs a correct variance "
    "approximation, identification and suitable normalized-score moments/dependence. "
    "HAC allows score serial dependence, not arbitrary dependence or infinite score variance. "
    "All bars condition on the selected estimated mean, innovation sample SD, reference "
    "variance, initial variance and fixed knots; no first-stage uncertainty, spline bias, "
    "bootstrap, simultaneous coverage or post-selection correction is included. "
    "Daily selected GJR-t has infinite unconditional fourth return moment; a finite "
    "innovation fourth moment does not prove PNP score regularity. Squared-return bin "
    "averages/SEs are especially vulnerable. Weekly tails are sparse. Counts >=20 are "
    "a display heuristic, not evidence that asymptotic inference is valid. "
    "The recursive reference is constrained positive on its observed training path and "
    "displayed fixed-state nodes only; its news component can be negative, so positivity "
    "at all unobserved states and stationarity are NOT guaranteed. It is not a forecast "
    "model or an additional candidate. Stable beta alone does not establish PNP stationarity. "
    "Asymmetry is predictive and descriptive; these plots do not identify causal leverage."
)


def spline_design(x, knots=KNOTS, tails=(True, True)):
    """Nodal linear spline plus separately estimated outward slopes when identified.

    Interior node levels are unrestricted: no imposed symmetry/convexity/monotonicity.
    A tail slope with no observations beyond the extreme knot is fixed at zero;
    it has no effect on any evaluated node or any training observation.
    """
    x = np.asarray(x, dtype=float)
    knots = np.asarray(knots, dtype=float)
    if knots.ndim != 1 or len(knots) < 2 or not (np.diff(knots) > 0).all():
        raise ValueError("Knots must be strictly increasing")
    design = np.zeros((len(x), len(knots) + sum(tails)))
    left, right = x < knots[0], x > knots[-1]
    design[left, 0] = 1.
    design[right, len(knots)-1] = 1.
    middle = ~(left | right)
    j = np.clip(np.searchsorted(knots, x[middle], side="right")-1, 0, len(knots)-2)
    w = (x[middle]-knots[j])/(knots[j+1]-knots[j])
    rows = np.flatnonzero(middle)
    design[rows, j], design[rows, j+1] = 1-w, w
    col = len(knots)
    if tails[0]:
        design[left, col] = knots[0]-x[left]
        col += 1
    if tails[1]:
        design[right, col] = x[right]-knots[-1]
    return design


def variance_path(theta, design, initial):
    """q_t=f(u_(t-1))+beta*q_(t-1); initial is q at first training date."""
    beta = theta[-1]
    q = lfilter([1.], [1., -beta], design @ theta[:-1], zi=[beta*initial])[0]
    derivative = np.column_stack((
        lfilter([1.], [1., -beta], design, axis=0),
        lfilter([1.], [1., -beta], np.r_[initial, q[:-1]]),
    ))
    return q, derivative


def objective(theta, design, initial, y):
    q, derivative = variance_path(theta, design, initial)
    if not np.isfinite(q).all() or (q <= 0).any():
        # SLSQP may evaluate an infeasible trial; never alter observations or q.
        negative = np.minimum(q, 0.)
        return 1e5 + float(negative @ negative), 2*negative @ derivative
    standardized_square = y*y/q
    value = .5*np.mean(np.log(q)+standardized_square)
    gradient = np.mean(.5*(1-standardized_square)[:, None]*derivative/q[:, None], axis=0)
    return float(value), gradient


def numerical_jacobian(function, theta, step=1e-5):
    columns = []
    for j in range(len(theta)):
        delta = np.zeros_like(theta)
        delta[j] = step*max(1., abs(theta[j]))
        columns.append((function(theta+delta)-function(theta-delta))/(2*delta[j]))
    return np.column_stack(columns)


def hac_meat(scores, bandwidth):
    """Long-run covariance of centered likelihood scores, Bartlett weights."""
    centered = scores-scores.mean(axis=0)
    n = len(centered)
    meat = centered.T @ centered/n
    for lag in range(1, bandwidth+1):
        gamma = centered[lag:].T @ centered[:-lag]/n
        meat += (1-lag/(bandwidth+1))*(gamma+gamma.T)
    return (meat+meat.T)/2


def covariance(theta, design, initial, y, bandwidth):
    q, derivative = variance_path(theta, design, initial)
    scores = .5*(y*y/q-1)[:, None]*derivative/q[:, None]
    hessian = numerical_jacobian(lambda t: objective(t, design, initial, y)[1], theta)
    hessian = (hessian+hessian.T)/2
    eigen = np.linalg.eigvalsh(hessian)
    if eigen.min() <= 0:
        raise RuntimeError("Non-positive observed information; do not report Wald bars")
    inverse = np.linalg.inv(hessian)
    cov = inverse @ hac_meat(scores, bandwidth) @ inverse/len(y)
    return (cov+cov.T)/2, hessian, scores


def fit_reference(epsilon, selected_h, parameters, h_star, knots=KNOTS):
    scale = float(np.std(epsilon, ddof=1))
    u, y = epsilon[:-1]/scale, epsilon[1:]/scale
    initial = float(selected_h[0]/scale**2)
    tails = (bool(np.any(u < knots[0])), bool(np.any(u > knots[-1])))
    design = spline_design(u, knots, tails)
    if np.linalg.matrix_rank(design) != design.shape[1]:
        raise RuntimeError("Unidentified spline coefficients")
    values = parameters["omega"]/scale**2 + (parameters["alpha[1]"] +
                    parameters["gamma[1]"]*(knots < 0))*knots**2
    extra = []
    if tails[0]:
        extra.append(2*abs(knots[0])*(parameters["alpha[1]"]+parameters["gamma[1]"]))
    if tails[1]:
        extra.append(2*knots[-1]*parameters["alpha[1]"])
    start = np.r_[values, extra, parameters["beta[1]"]]
    evaluation = np.column_stack((spline_design(knots, knots, tails),
                                  np.full(len(knots), h_star/scale**2)))
    constraints = [
        {"type": "ineq", "fun": lambda t: variance_path(t, design, initial)[0]-FLOOR,
         "jac": lambda t: variance_path(t, design, initial)[1]},
        {"type": "ineq", "fun": lambda t: evaluation @ t-FLOOR,
         "jac": lambda t: evaluation},
    ]
    attempts, best = [], None
    for label, factor in (("selected_shape", 1.), ("lower_news", .8), ("higher_news", 1.2)):
        trial = start.copy()
        trial[:-1] *= factor
        fit = minimize(objective, trial, args=(design, initial, y), jac=True,
                       method="SLSQP", bounds=[(None, None)]*design.shape[1]+[(0., .999999)],
                       constraints=constraints, options=OPTIONS.copy())
        attempts.append({"start": label, "success": bool(fit.success), "status": int(fit.status),
                         "message": str(fit.message), "iterations": int(fit.nit),
                         "objective": float(fit.fun), "theta": fit.x.tolist()})
        if fit.success and np.isfinite(fit.fun) and (best is None or fit.fun < best.fun):
            best = fit
    if best is None:
        raise RuntimeError("No converged PNP reference fit")
    theta = best.x
    q, _ = variance_path(theta, design, initial)
    bandwidth = int(np.floor(4*(len(y)/100)**(2/9)))
    cov, hessian, scores = covariance(theta, design, initial, y, bandwidth)
    # All empirical constraints must be interior for the ordinary sandwich below.
    interior = bool(q.min() > 100*FLOOR and (evaluation @ theta).min() > 100*FLOOR
                    and 1e-5 < theta[-1] < .999989)
    hessian2 = numerical_jacobian(lambda t: objective(t, design, initial, y)[1], theta, 2e-6)
    hessian2 = (hessian2+hessian2.T)/2
    inverse = np.linalg.inv(hessian)
    alternatives = {str(b): (inverse @ hac_meat(scores, b) @ inverse/len(y)).tolist()
                    for b in sorted({0, max(1, bandwidth//2), bandwidth, 2*bandwidth})}
    names = [f"f_at_{k:g}_sigma" for k in knots]
    if tails[0]:
        names.append("left_outward_slope")
    if tails[1]:
        names.append("right_outward_slope")
    names.append("beta")
    info = {"theta": theta.tolist(), "parameter_names": names, "knots_sigma": knots.tolist(),
            "estimated_outward_tail_slopes": list(tails), "sigma_epsilon_sample_ddof1": scale,
            "initial_q_fixed": initial, "h_star_decimal_squared": h_star,
            "n_pairs": len(y), "objective_average_scaled": float(best.fun),
            "gaussian_quasi_log_likelihood_decimal_pairs": float(-len(y)*(best.fun+.5*np.log(2*np.pi)+np.log(scale))),
            "attempts": attempts, "options": OPTIONS, "covariance_hac": cov.tolist(),
            "covariance_bandwidth_sensitivity": alternatives, "hac_bandwidth": bandwidth,
            "hessian": hessian.tolist(), "hessian_min_eigenvalue": float(np.linalg.eigvalsh(hessian).min()),
            "hessian_condition": float(np.linalg.cond(hessian)),
            "hessian_step_relative_difference": float(np.linalg.norm(hessian-hessian2)/np.linalg.norm(hessian)),
            "score_mean_max_abs": float(np.abs(scores.mean(axis=0)).max()),
            "min_fitted_variance_decimal_squared": float(q.min()*scale**2),
            "constraints_interior": interior, "global_positivity_or_stationarity_claimed": False,
            "limits": LIMITATIONS}
    return info, q*scale**2


def point_gradient(x_sigma, fit):
    scale = fit["sigma_epsilon_sample_ddof1"]
    return scale**2*np.column_stack((
        spline_design(np.asarray(x_sigma), np.array(fit["knots_sigma"]),
                      tuple(fit["estimated_outward_tail_slopes"])),
        np.full(len(x_sigma), fit["h_star_decimal_squared"]/scale**2),
    ))


def support_table(epsilon, selected_h, scale, widths=(.75, 1., 1.25)):
    """Local counts/old-style means describe support, NOT the fixed-state PNP target."""
    u, target = epsilon[:-1]/scale, epsilon[1:]**2
    rows = []
    for width in widths:
        for k in KNOTS:
            left, right = k-width/2, k+width/2
            mask = (u >= left) & (u < right)
            n = int(mask.sum())
            se = float(target[mask].std(ddof=1)/np.sqrt(n)) if n >= 2 else np.nan
            rows.append({"shock_sigma": k, "support_window_width_sigma": width,
                         "bin_left_decimal": left*scale, "bin_right_decimal": right*scale,
                         "right_endpoint_inclusive": False, "n_obs": n, "few_observations": n < SPARSE,
                         "unadjusted_local_mean_epsilon_t_squared": float(target[mask].mean()) if n else np.nan,
                         "unadjusted_local_mean_conventional_se": se,
                         "bin_average_selected_h_t": float(selected_h[1:][mask].mean()) if n else np.nan})
    return pd.DataFrame(rows)


def make_points(epsilon, selected_h, parameters, fit):
    scale, h_star = fit["sigma_epsilon_sample_ddof1"], fit["h_star_decimal_squared"]
    support = support_table(epsilon, selected_h, scale)
    table = support[support.support_window_width_sigma == 1.].reset_index(drop=True).copy()
    gradient = point_gradient(KNOTS, fit)
    table["epsilon_lag_decimal"] = KNOTS*scale
    table["pnp_fixed_state_variance"] = gradient @ np.array(fit["theta"])
    table["robust_hac_se_conditional"] = np.sqrt(np.diag(gradient @ np.array(fit["covariance_hac"]) @ gradient.T))
    table["plus_minus_2_se_lower"] = table.pnp_fixed_state_variance-2*table.robust_hac_se_conditional
    table["plus_minus_2_se_upper"] = table.pnp_fixed_state_variance+2*table.robust_hac_se_conditional
    table["theoretical_fixed_state_variance"] = fixed_nic("GJR", parameters, KNOTS*scale, h_star)
    table["pnp_minus_theoretical"] = table.pnp_fixed_state_variance-table.theoretical_fixed_state_variance
    table["h_star_decimal_squared"] = h_star
    table["error_bar_displayed"] = ((table.n_obs >= SPARSE) & fit["constraints_interior"] &
                                     np.isfinite(table.robust_hac_se_conditional) &
                                     (fit["hessian_condition"] < 1e8))
    table["bar_note"] = np.where(table.error_bar_displayed,
        "Pointwise +/-2 conditional HAC SE; descriptive, regularity not established",
        "Omitted: local n<20 or nonregular/numerically unstable covariance")
    return table, support


def plot_nic(frequency, points, parameters, fit):
    """Exactly one panel; the ONLY continuous line is the selected theoretical NIC."""
    fig, ax = plt.subplots(figsize=(8., 5.7))
    scale, h_star = fit["sigma_epsilon_sample_ddof1"], fit["h_star_decimal_squared"]
    grid = np.linspace(-4.15*scale, 4.15*scale, 801)
    label = "GJR-GARCH-t" if frequency == "daily" else "AR(1)-GJR-GARCH-t"
    ax.plot(grid, fixed_nic("GJR", parameters, grid, h_star), color="#3633ab", lw=1.8,
            label=f"{label}, fixed previous variance", zorder=2)
    for sparse in (False, True):
        rows = points[points.few_observations == sparse]
        ax.plot(rows.epsilon_lag_decimal, rows.pnp_fixed_state_variance, linestyle="None",
                marker="o", ms=5.5, color="black", markerfacecolor="white" if sparse else "black",
                markeredgewidth=1.2, zorder=4)
    shown = points[points.error_bar_displayed]
    ax.errorbar(shown.epsilon_lag_decimal, shown.pnp_fixed_state_variance,
                yerr=2*shown.robust_hac_se_conditional, fmt="none", ecolor="black", capsize=3., lw=1., zorder=3)
    for row in points[points.few_observations].itertuples():
        ax.annotate(f"n={row.n_obs}", (row.epsilon_lag_decimal, row.pnp_fixed_state_variance),
                    xytext=(0, 9), textcoords="offset points", ha="center", fontsize=8)
    handles = [Line2D([], [], color="#3633ab", lw=1.8, label=f"{label}, fixed previous variance"),
               Line2D([], [], color="black", marker="o", linestyle="None", label="PNP points (+/-2 HAC s.e. where shown)"),
               Line2D([], [], color="black", marker="o", markerfacecolor="white", linestyle="None", label="Few observations (n<20); bar omitted")]
    ax.legend(handles=handles, loc="upper center", fontsize=8.5, frameon=False)
    ax.set_xlabel(r"News $\varepsilon_{t-1}$ (decimal log return)")
    ax.set_ylabel(r"Conditional variance $h_t$ (decimal return squared)")
    ax.set_title(f"Safran {frequency} returns: news impact curve", pad=12)
    ax.set_xlim(-4.4*scale, 4.4*scale)
    ax.set_ylim(bottom=min(0., float(points.loc[points.error_bar_displayed, "plus_minus_2_se_lower"].min())))
    # Leave space for the legend, with no truncation of displayed bars or points.
    ax.set_ylim(top=ax.get_ylim()[1]*1.24)
    ax.ticklabel_format(axis="y", style="plain", useOffset=False)
    ax.grid(True, linestyle=":", color=".73", linewidth=.7)
    ax.set_axisbelow(True)
    secondary = ax.secondary_xaxis("top", functions=(lambda x: x/scale, lambda u: u*scale))
    secondary.set_xticks(KNOTS)
    secondary.set_xticklabels([f"{k:g}" for k in KNOTS])
    secondary.set_xlabel(r"News in innovation sample standard deviations ($s_\varepsilon$)", labelpad=7)
    fig.text(.12, .035,
             f"Both objects: h*={h_star:.8f};  s(epsilon)={scale:.6f}.  Local n: window +/-0.5 s(epsilon).\n"
             "Bars are conditional pointwise approximations; tail points and spline bias require caution.",
             fontsize=8, va="bottom")
    fig.subplots_adjust(left=.12, right=.97, top=.79, bottom=.19)
    return fig


def load_training(frequency):
    if frequency == "daily":
        model = "GJR-t"
        source = BASE/"final_comparison"/"daily"
        model_file, path_file = source/"models.json", source/"student_fitted_paths.csv"
        paths = pd.read_csv(path_file, float_precision="round_trip")
        paths = paths[paths.model == model].reset_index(drop=True)
        count, start, end = 3685, "2005-05-12", "2019-10-09"
    else:
        model = "AR1-GJR-t"
        source = BASE/"weekly_ar_comparison"
        model_file, path_file = source/"models.json", source/"ar_fitted_paths.csv"
        paths = pd.read_csv(path_file, float_precision="round_trip")
        count, start, end = 751, "2005-05-20", "2019-10-04"
    parameters = json.loads(model_file.read_text())[model]["parameters_decimal"]
    reference_file = BASE/frequency/"nic"/"summary.json"
    h_star = json.loads(reference_file.read_text())["reference_h_median"]
    if len(paths) != count or paths.date.iloc[[0, -1]].tolist() != [start, end]:
        raise RuntimeError("Training sample changed")
    if not pd.to_datetime(paths.date).is_monotonic_increasing or paths.date.duplicated().any():
        raise RuntimeError("Training dates not strictly chronological")
    if frequency == "daily":
        mean = np.full(count, parameters["mu"])
    else:
        lag = np.r_[0., paths["return"].to_numpy()[:-1]]
        np.testing.assert_allclose(paths.r_lag, lag, rtol=0, atol=1e-15)
        mean = parameters["c"]+parameters["phi"]*lag
    epsilon = paths["return"].to_numpy()-mean
    np.testing.assert_allclose(paths.conditional_mean, mean, rtol=1e-13, atol=1e-15)
    np.testing.assert_allclose(paths.epsilon_t, epsilon, rtol=1e-13, atol=1e-15)
    expected_h = fixed_nic("GJR", parameters, epsilon[:-1], paths.h_t.to_numpy()[:-1])
    np.testing.assert_allclose(expected_h, paths.h_t.to_numpy()[1:], rtol=1e-12, atol=1e-15)
    if not np.isfinite(epsilon).all() or not (paths.h_t > 0).all():
        raise RuntimeError("Invalid training filter")
    return paths, parameters, h_star, [model_file, path_file, reference_file]


@contextmanager
def isolation_guard():
    active = {"value": True}
    def audit(event, args):
        if event != "open" or not active["value"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        path = Path(os.fsdecode(args[0])).resolve()
        if path == ROOT/"data" or ROOT/"data" in path.parents:
            raise RuntimeError("Original data/holdout access prohibited")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ((BASE in path.parents and OUTPUT not in path.parents) or
                        (ROOT/"figures"/"part2" in path.parents and FIGURES not in path.parents)):
            raise RuntimeError("Previous result/figure modification prohibited")
    sys.addaudithook(audit)
    try:
        yield
    finally:
        active["value"] = False


def write_report(records):
    lines = ["# Part II: fixed-state partially nonparametric news impact curves", "",
             "Exactly two main figures are produced, one per frequency, with PNG companions. "
             "The only continuous curve in each is the unchanged selected-model NIC. "
             "PNP points are black, isolated, and evaluated at 0 and +/-1,2,3,4 innovation sample SDs. "
             "Open points flag local n<20; these points have no displayed bar.", "",
             "## Estimation and comparison", "",
             "Use selected-model innovations: daily epsilon=r-mu_hat; weekly epsilon=r-c_hat-phi_hat*r_lag. "
             "Let s be their training sample SD (ddof=1), u=epsilon/s and q=h/s^2. "
             "Estimate q_t=f(u_(t-1))+beta*q_(t-1) by conditional Gaussian QML on n-1 training pairs. "
             "f is a continuous piecewise-linear spline with unrestricted node values at -4,...,4 "
             "and separate outward tail slopes where observed. This is the recursive linear-spline "
             "PNP construction of Engle-Ng, with sample SD for the unknown innovation scale. "
             "All pairs, including shocks outside +/-4 SD, enter estimation. "
             "No return is clipped. The first saved selected variance initializes the filter. "
             "Three deterministic starts check numerical stability; no smoothing penalty or "
             "information criterion is used to select a spline/model.", "",
             "At each requested x, PNP(x)=s^2*f(x/s)+beta_PNP*h*. The selected GJR curve is "
             "omega+(alpha+gamma*1{x<0})*x^2+beta_GJR*h*. Both use the SAME h*, retained from "
             "the original baseline training-variance median for continuity with earlier NICs. "
             "AR dynamics are removed in the weekly innovations; the NIC concerns conditional "
             "innovation variance, not the conditional second moment of raw returns. "
             "These fixed-state objects differ from E[epsilon_t^2 | epsilon_(t-1)=x] averaged over "
             "variance states. Local bin means and bin-averaged selected h_t remain in CSVs for "
             "reference only; they are not substituted for the PNP points.", "",
             "The observed Hessian and Bartlett-HAC covariance of analytic Gaussian-QML scores "
             "give pointwise delta-method SEs. Bandwidth=floor(4*(n_pairs/100)^(2/9)). "
             "The NIC derivative holds h* fixed; it must not propagate h* through the recursion. "
             "Unlagged Bollerslev-Wooldridge and half/double HAC bandwidths are saved as sensitivities. "
             "A coarser five-node PNP (-4,-2,0,2,4 SD) is also evaluated at the same nine shocks, "
             "without an additional figure. This is reference-estimation sensitivity, not a new "
             "GARCH candidate. Local support counts are recalculated for widths .75/1/1.25 SD.", ""]
    for frequency, result in records.items():
        fit, points, coarse = result["fit"], result["points"], result["coarse"]
        s = fit["sigma_epsilon_sample_ddof1"]
        p = points.set_index("shock_sigma")
        lines += [f"## {frequency.capitalize()}", "",
                  f"Training: {result['start']} to {result['end']}; {result['n']} returns, {fit['n_pairs']} pairs. "
                  f"s={s:.10f}; h*={fit['h_star_decimal_squared']:.10f}. "
                  f"PNP beta={fit['theta'][-1]:.6f}; HAC bandwidth={fit['hac_bandwidth']}. "
                  f"All three starts converged: {all(a['success'] for a in fit['attempts'])}. "
                  f"Constraints interior: {fit['constraints_interior']}; Hessian condition={fit['hessian_condition']:.4g}. "
                  f"Bars shown at {int(points.error_bar_displayed.sum())}/9 points.", "",
                  "| Shock / s | Local n | PNP variance | Robust HAC SE | Selected-model variance | Bar shown |",
                  "|---:|---:|---:|---:|---:|:---:|"]
        for row in points.itertuples():
            lines.append(f"| {row.shock_sigma:g} | {row.n_obs} | {row.pnp_fixed_state_variance:.8f} | "
                         f"{row.robust_hac_se_conditional:.8f} | {row.theoretical_fixed_state_variance:.8f} | {row.error_bar_displayed} |")
        lines += ["", f"At zero news, PNP/model variance ratio={p.loc[0., 'pnp_fixed_state_variance']/p.loc[0., 'theoretical_fixed_state_variance']:.3f}. "
                  "The following paired contrasts are descriptive and have no formal asymmetry-test p-values:", ""]
        for k in (1., 2., 3., 4.):
            difference = p.loc[-k, "pnp_fixed_state_variance"]-p.loc[k, "pnp_fixed_state_variance"]
            theory = p.loc[-k, "theoretical_fixed_state_variance"]-p.loc[k, "theoretical_fixed_state_variance"]
            lines.append(f"- At +/-{k:g} SD: PNP negative-minus-positive={difference:.8f}; selected model={theory:.8f}; "
                         f"local counts {int(p.loc[-k,'n_obs'])}/{int(p.loc[k,'n_obs'])}.")
        pn = points.pnp_fixed_state_variance.to_numpy()
        tn = points.theoretical_fixed_state_variance.to_numpy()
        lines += ["", f"Central three-point second difference (PNP/model)={pn[3]-2*pn[4]+pn[5]:.8f}/"
                  f"{tn[3]-2*tn[4]+tn[5]:.8f} in variance units per one-SD grid step squared. "
                  f"Maximum absolute five-node versus nine-node PNP change={np.max(abs(coarse-pn)):.8f}. "
                  "A linear spline has piecewise constant slopes; these are discrete curvature comparisons, "
                  "not spline second derivatives.", ""]
    lines += ["## Interpretation", "",
              "Daily: the zero-news PNP variance is about 2.4% above the selected model; the "
              "central magnitude is close. The PNP minimum among the nine points is at +1 SD, "
              "and central discrete curvature is flatter than the two GJR half-parabolas. "
              "Negative-minus-positive impacts at 1 and 2 SD agree in sign and broadly in magnitude "
              "with GJR. At -3 SD the selected curve is 0.000272 above the PNP point, exceeding "
              "its displayed conditional +/-2 SE range; this is a local descriptive discrepancy, "
              "not a calibrated model rejection. At +/-4 SD the direction reverses, with only "
              "12/8 local observations and appreciable knot sensitivity. "
              "Weekly: the zero-news PNP variance is about 5.9% above the selected model. "
              "The PNP minimum is again at +1 SD, with a negative central second difference, "
              "unlike the selected model's convex shape. At +/-1 and +/-2 SD the PNP "
              "negative-minus-positive contrast remains positive, but its magnitudes differ "
              "from the selected curve. Outer positive points rise more sharply, yet local "
              "counts at +/-3 SD are 8/9 and at +/-4 SD only 4/1. Those tails cannot establish "
              "a reliable asymmetry reversal. Weekly knot sensitivity changes +2 SD by about "
              "0.000404 and +4 SD by about 0.001054; the tail shape is weakly identified. "
              "Consequently the curves support the asymmetric benchmark as a useful broad description, "
              "with local shape departures and weak tail identification; they do not establish its full "
              "adequacy or justify a further candidate search.", "", "## Assumptions and limitations", "", LIMITATIONS, "",
              "Raw squared-return bin means mix variance states, have smoothing/binning bias, and their "
              "conventional SD/sqrt(n) SEs ignore dependence. PNP HAC bars instead use conditional "
              "likelihood scores but still need regularity. A width-based count does not measure all "
              "information in a global recursive fit. Positivity is enforced only on the fitted path "
              "and requested fixed-state nodes; inference is reported only when those constraints and "
              "beta bounds are numerically interior and the observed Hessian is positive definite "
              "with condition number below 1e8. These checks do not prove asymptotic validity. "
              "Full conditional covariance estimates are exported even for sparse points, for audit; "
              "their bars are deliberately omitted from the figures.", "", "## Sources", ""]
    lines += [f"- [{name}]({url})" for name, url in REFERENCES.items()]
    (OUTPUT/"summary.md").write_text("\n".join(lines)+"\n")


def main():
    records, sources = {}, {}
    with isolation_guard():
        OUTPUT.mkdir(parents=True, exist_ok=True)
        FIGURES.mkdir(parents=True, exist_ok=True)
        for frequency in ("daily", "weekly"):
            paths, parameters, h_star, inputs = load_training(frequency)
            sources.update({str(p.relative_to(ROOT)): sha256(p) for p in inputs})
            epsilon, selected_h = paths.epsilon_t.to_numpy(), paths.h_t.to_numpy()
            fit, pnp_h = fit_reference(epsilon, selected_h, parameters, h_star)
            points, support = make_points(epsilon, selected_h, parameters, fit)
            coarse, _ = fit_reference(epsilon, selected_h, parameters, h_star, np.arange(-4., 5., 2.))
            coarse_values = point_gradient(KNOTS, coarse) @ np.array(coarse["theta"])
            out = OUTPUT/frequency
            out.mkdir(exist_ok=True)
            points.to_csv(out/"points.csv", index=False)
            support.to_csv(out/"local_support.csv", index=False)
            pairs = pd.DataFrame({"lag_date": paths.date.iloc[:-1].to_numpy(), "target_date": paths.date.iloc[1:].to_numpy(),
                "epsilon_lag": epsilon[:-1], "epsilon_t": epsilon[1:], "epsilon_t_squared": epsilon[1:]**2,
                "selected_h_lag": selected_h[:-1], "selected_h_t": selected_h[1:], "pnp_h_t": pnp_h})
            pairs.to_csv(out/"training_pairs.csv", index=False)
            rows = []
            gradient = point_gradient(KNOTS, fit)
            for bandwidth, cov in fit["covariance_bandwidth_sensitivity"].items():
                se = np.sqrt(np.diag(gradient @ np.array(cov) @ gradient.T))
                rows.extend({"shock_sigma": float(k), "hac_bandwidth": int(bandwidth),
                             "robust_conditional_se": float(value)} for k, value in zip(KNOTS, se))
            pd.DataFrame(rows).to_csv(out/"hac_sensitivity.csv", index=False)
            pd.DataFrame({"shock_sigma": KNOTS, "nine_node_pnp": points.pnp_fixed_state_variance,
                          "five_node_pnp": coarse_values, "difference": coarse_values-points.pnp_fixed_state_variance}).to_csv(out/"knot_sensitivity.csv", index=False)
            grid = np.linspace(-4.15, 4.15, 801)*fit["sigma_epsilon_sample_ddof1"]
            pd.DataFrame({"epsilon_lag_decimal": grid, "theoretical_fixed_state_variance": fixed_nic("GJR", parameters, grid, h_star)}).to_csv(out/"theoretical_curve.csv", index=False)
            write_json(out/"fit.json", fit)
            write_json(out/"coarse_fit.json", coarse)
            fig = plot_nic(frequency, points, parameters, fit)
            fig.savefig(FIGURES/f"{frequency}_nic.pdf", metadata={"CreationDate": None, "ModDate": None})
            fig.savefig(FIGURES/f"{frequency}_nic.png", dpi=200)
            plt.close(fig)
            records[frequency] = {"fit": fit, "points": points, "coarse": coarse_values,
                                  "start": paths.date.iloc[0], "end": paths.date.iloc[-1], "n": len(paths)}
            print(f"{frequency}: {len(paths)} training returns / {len(pairs)} pairs; "
                  f"{int(points.error_bar_displayed.sum())}/9 pointwise bars; beta_PNP={fit['theta'][-1]:.6f}", flush=True)
        write_report(records)
        for relative, digest in sources.items():
            if sha256(ROOT/relative) != digest:
                raise RuntimeError("Source artifact modified")
        write_json(OUTPUT/"manifest.json", {"input_sha256": sources,
            "code_sha256": {str(Path(__file__).relative_to(ROOT)): sha256(Path(__file__))},
            "python": platform.python_version(),
            "versions": {p: importlib.metadata.version(p) for p in ("numpy", "pandas", "scipy", "matplotlib", "arch", "statsmodels")},
            "training_only": True, "holdout_used": False, "selected_models_refitted": False,
            "main_figures": ["daily_nic", "weekly_nic"], "references": REFERENCES,
            "runtime_data_open_and_previous_output_write_guard": True})


if __name__ == "__main__":
    main()

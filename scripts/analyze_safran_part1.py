"""Reproduce the Safran Part I stylized-fact analysis from the processed CSVs.

Run from the repository root with Python 3.10+, numpy, scipy, matplotlib and
statsmodels. The earlier preparation script and the datasets are unchanged.
All tests use log-returns in decimal units. No model is fitted for Part II.
"""

import csv
import numpy as np
from scipy import stats
from statsmodels.tsa.stattools import adfuller
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch

from plot_safran import (DAILY, WEEKLY, GAUSSIAN, NEUTRAL, ROOT, read_csv,
                         get_series, set_style, save_figure, price_figure,
                         return_figure, distribution_figure)
import matplotlib.pyplot as plt


OUT = ROOT / "results" / "part1"
LAGS = 24
Q = 12
Z95 = stats.norm.ppf(0.975)
COLORS = {"Daily": DAILY, "Weekly": WEEKLY}


def write_rows(filename, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / filename).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def standardized(x, ddof=0):
    return (x - np.mean(x)) / np.std(x, ddof=ddof)


def bandwidth(n):
    # Common automatic Newey-West lag rule; also report sensitivity to 2L.
    return max(1, int(4 * (n / 100) ** (2 / 9)))


def hac_cov(g, lag):
    """Bartlett long-run covariance of a vector of moment scores."""
    g = np.asarray(g, dtype=float)
    if g.ndim == 1:
        g = g[:, None]
    g = g - g.mean(axis=0)
    n = len(g)
    cov = g.T @ g / n
    for j in range(1, min(lag, n - 1) + 1):
        gamma = g[j:].T @ g[:-j] / n
        cov += (1 - j / (lag + 1)) * (gamma + gamma.T)
    return (cov + cov.T) / 2


def wald(moment, cov, n):
    """Wald statistic, rejecting singular covariance rather than using a silent inverse."""
    moment = np.atleast_1d(moment)
    if np.linalg.eigvalsh(cov).min() <= 0:
        raise ValueError("Moment covariance is not positive definite")
    statistic = float(n * moment @ np.linalg.solve(cov, moment))
    return statistic, float(stats.chi2.sf(statistic, len(moment)))


def lag_products(x, maxlag):
    """ACF as the sample mean of standardized, zero-padded lag products."""
    z = standardized(x)
    g = np.zeros((len(z), maxlag))
    for j in range(1, maxlag + 1):
        g[j:, j - 1] = z[j:] * z[:-j]
    return g


def unit_root_rows(freq, log_price, returns):
    rows = []
    for series, values in (("log_price", log_price), ("log_return", returns)):
        for name, options in (("DF", {"maxlag": 0, "autolag": None}),
                              ("ADF (BIC)", {"autolag": "BIC"})):
            statistic, pvalue, lag, nobs, critical, *_ = adfuller(
                values, regression="c", **options)
            rows.append(dict(frequency=freq, series=series, test=name,
                             deterministic="constant", lag=lag,
                             nobs=nobs, statistic=statistic, p_value=pvalue,
                             critical_1pct=critical["1%"],
                             critical_5pct=critical["5%"],
                             critical_10pct=critical["10%"]))
    return rows


def acf_and_tests(freq, r):
    n = len(r)
    L = bandwidth(n)
    rows = []
    for label, x in (("r", r), ("abs(r)", np.abs(r)), ("r^2", r**2)):
        g = lag_products(x, LAGS)
        rho = g.mean(axis=0)
        cov = hac_cov(g, L)
        robust_se = np.sqrt(np.diag(cov) / n)
        for j in range(LAGS):
            rows.append(dict(frequency=freq, transform=label, lag=j+1,
                             acf=rho[j], iid_null_band=Z95 / np.sqrt(n),
                             hac_bandwidth=L,
                             hac_null_band=(Z95 * robust_se[j] if label == "r" else ""),
                             hac_pointwise_p=(2 * stats.norm.sf(abs(rho[j]) / robust_se[j])
                                              if label == "r" else "")))

    # Under H0 the derivative of the denominator is zero. Estimate the full
    # long-run covariance of autocorrelation scores, not just its diagonal.
    g = lag_products(r, Q)
    rho = g.mean(axis=0)
    tests = []
    lb = acorr_ljungbox(r, lags=[Q], return_df=True).iloc[0]
    manual = n * (n + 2) * np.sum(rho**2 / (n - np.arange(1, Q+1)))
    np.testing.assert_allclose(manual, lb.lb_stat, rtol=1e-10)
    tests.append(dict(frequency=freq, test="Ljung-Box", lags=Q,
                      hac_bandwidth="", statistic=lb.lb_stat, df=Q,
                      p_value=lb.lb_pvalue))
    for L0 in (L, 2*L):
        stat, p = wald(rho, hac_cov(g, L0), n)
        tests.append(dict(frequency=freq, test="HAC autocorrelation Wald", lags=Q,
                          hac_bandwidth=L0, statistic=stat, df=Q, p_value=p))
    lm, p, *_ = het_arch(r - r.mean(), nlags=Q)
    tests.append(dict(frequency=freq, test="Engle ARCH-LM", lags=Q,
                      hac_bandwidth="", statistic=lm, df=Q, p_value=p))
    return rows, tests


def multiperiod_rows(freq, r, periods_per_year):
    # Adjacent past and future windows do not overlap *within* a regression row;
    # the rows overlap as t advances by one observation. No inferential output.
    cs = np.r_[0., np.cumsum(r)]
    rows = []
    for years in range(1, 11):
        k = years * periods_per_year
        if 2*k >= len(cs):
            raise ValueError(f"Insufficient observations for {years}-year horizon")
        past = cs[k:len(cs)-k] - cs[:len(cs)-2*k]
        future = cs[2*k:] - cs[k:len(cs)-k]
        np.testing.assert_allclose(past[0], r[:k].sum(), atol=1e-12)
        np.testing.assert_allclose(future[0], r[k:2*k].sum(), atol=1e-12)
        intercept, beta = np.linalg.lstsq(np.c_[np.ones(len(past)), past],
                                         future, rcond=None)[0]
        np.testing.assert_allclose(beta, np.cov(future, past)[0, 1] / np.var(past, ddof=1))
        rows.append(dict(frequency=freq, horizon_years=years, k_observations=k,
                         overlapping_regression_rows=len(past),
                         disjoint_pair_count=len(r)//(2*k),
                         intercept=intercept, beta_hat=beta))
    return rows


def leverage_rows(freq, r):
    rows = []
    for transform, proxy in (("abs(r)", np.abs(r)), ("r^2", r**2)):
        for k in range(1, LAGS+1):
            # r_t leads the future volatility proxy: no contemporaneous or reverse-lag term.
            x, y = r[:-k], proxy[k:]
            scores = standardized(x) * standardized(y)
            rho = scores.mean()
            L = bandwidth(len(scores))
            se0 = np.sqrt(hac_cov(scores, L)[0, 0] / len(scores))
            rows.append(dict(frequency=freq, future_proxy=transform, lag=k,
                             n_pairs=len(scores), correlation=rho, hac_bandwidth=L,
                             hac_null_band=Z95*se0,
                             pointwise_two_sided_p=2*stats.norm.sf(abs(rho)/se0)))
    return rows


def distributions(freq, r):
    n = len(r)
    z = standardized(r, ddof=1)
    # Classical JB uses central sample moments with denominator T.
    z0 = standardized(r)
    skew = float(np.mean(z0**3))
    kurt = float(np.mean(z0**4))
    jb = stats.jarque_bera(r)
    np.testing.assert_allclose(jb.statistic, n*(skew**2 + (kurt-3)**2/4)/6)
    # Null influence scores for skewness/excess kurtosis, including the
    # estimated mean and scale terms (Bai-Ng-style HAC moment Wald test).
    g = np.column_stack((z0**3-3*z0, z0**4-6*z0**2+3))
    moment = np.array([skew, kurt-3])
    np.testing.assert_allclose(g.mean(axis=0), moment, atol=1e-12)
    L = bandwidth(n)
    w, p = wald(moment, hac_cov(g, L), n)
    w2, p2 = wald(moment, hac_cov(g, 2*L), n)
    # Complement the high-order-moment diagnostic with fixed CDF ordinates.
    # Estimation of the mean and scale contributes the phi(c) correction
    # to the influence score under the Gaussian marginal null.
    c = np.array([-2., -1., 0., 1., 2.])
    cdf_differences = (z0[:, None] <= c) - stats.norm.cdf(c)
    adjustment = stats.norm.pdf(c) * (z0[:, None] +
                                     (z0[:, None]**2 - 1)*c/2)
    cdf_scores = cdf_differences + adjustment
    cdf_moment = cdf_differences.mean(axis=0)
    np.testing.assert_allclose(cdf_scores.mean(axis=0), cdf_moment, atol=1e-12)
    cw, cp = wald(cdf_moment, hac_cov(cdf_scores, L), n)
    cw2, cp2 = wald(cdf_moment, hac_cov(cdf_scores, 2*L), n)
    row = dict(frequency=freq, n=n, mean=r.mean(), sample_sd=r.std(ddof=1),
               min=r.min(), max=r.max(), skewness=skew, kurtosis=kurt,
               excess_kurtosis=kurt-3, jarque_bera=jb.statistic,
               jb_p_value=jb.pvalue, jb_log_p_value=-jb.statistic/2,
               hac_bandwidth=L, normality_wald=w, normality_wald_p=p,
               doubled_bandwidth=2*L, doubled_wald=w2, doubled_wald_p=p2,
               gaussian_cdf_wald=cw, gaussian_cdf_df=len(c), gaussian_cdf_p=cp,
               doubled_cdf_wald=cw2, doubled_cdf_p=cp2)
    # Expected counts are marginal expectations; independence is not assumed.
    exceed = []
    for tail, empirical, prob in (("left: z < -4", z < -4, stats.norm.cdf(-4)),
                                  ("right: z > +4", z > 4, stats.norm.sf(4)),
                                  ("both: abs(z) > 4", np.abs(z)>4, 2*stats.norm.sf(4))):
        count = int(empirical.sum())
        exceed.append(dict(frequency=freq, tail=tail, n=n, observed_count=count,
                           empirical_probability=count/n, gaussian_probability=prob,
                           expected_gaussian_count=n*prob,
                           observed_to_expected=count/(n*prob),
                           gaussian_mean_interval_periods=1/prob))
    return row, exceed


def extreme_losses(dates, r):
    z = standardized(r, ddof=1)
    n = len(r)
    rows = []
    for rank, i in enumerate(np.argsort(r)[:5], 1):
        log_prob = stats.norm.logcdf(z[i])
        prob = np.exp(log_prob)
        rows.append(dict(rank=rank, date=str(dates[i]), log_return=r[i],
                         simple_return=np.expm1(r[i]), loss_percent=-100*np.expm1(r[i]),
                         standardized_return=z[i], gaussian_left_probability=prob,
                         gaussian_log10_probability=log_prob/np.log(10),
                         expected_count_in_sample=n*prob,
                         empirical_count_at_or_below=int(np.sum(r<=r[i])),
                         empirical_probability=np.mean(r<=r[i]),
                         gaussian_mean_interval_trading_days=np.exp(-log_prob)))
    return rows


def hill_and_survival(freq, r):
    n = len(r)
    curves, thresholds, survival = [], [], []
    for tail, values in (("Left (losses)", -r), ("Right (gains)", r)):
        x = np.sort(values[values>0])[::-1]
        kmax = min(len(x)-1, int(0.10*n))
        logx = np.log(x)
        k_values = np.arange(5, kmax+1)
        avg_log_excess = np.cumsum(logx)[k_values-1]/k_values - logx[k_values]
        alpha = 1/avg_log_excess
        if np.any(~np.isfinite(alpha)) or np.any(alpha<=0):
            raise ValueError(f"Invalid Hill estimates for {freq} {tail}")
        for k, a in zip(k_values, alpha):
            curves.append(dict(frequency=freq, tail=tail, k=int(k), fraction_total=k/n,
                               threshold=x[k], alpha_hat=a))
        for frac in (0.01, 0.025, 0.05):
            k = max(5, int(round(n*frac)))
            a = alpha[k-5]
            # Duplicated thresholds are possible; report strict exceedances.
            actual = int(np.sum(x>x[k]))
            thresholds.append(dict(frequency=freq, tail=tail, target_fraction=frac,
                                   n=n, k=k, threshold=x[k], strict_exceedances=actual,
                                   alpha_hat=a))
        # Strict empirical survival: exclude the maximum (probability zero),
        # denominator is the full sample, not the number of positive returns.
        for v in np.unique(x[:kmax+1]):
            count = int(np.sum(x>v))
            if count:
                survival.append(dict(frequency=freq, tail=tail, x=v,
                                     exceedances=count, survival=count/n,
                                     log_x=np.log(v), log_survival=np.log(count/n)))
    return curves, thresholds, survival


def select(rows, **kwargs):
    return [row for row in rows if all(row[k] == v for k, v in kwargs.items())]


def cols(rows, key):
    return np.asarray([row[key] for row in rows], dtype=float)


def stem(ax, x, y, color):
    ax.axhline(0, color=NEUTRAL, linewidth=.7)
    ax.vlines(x, 0, y, color=color, linewidth=1.1)
    ax.scatter(x, y, color=color, s=9, zorder=3)
    ax.set_xlim(.4, LAGS+.6)
    ax.set_xticks([1, 6, 12, 18, 24])
    ax.grid(axis="y", color="#DCE2E7", linewidth=.5)


def acf_figure(rows):
    fig, axes = plt.subplots(3, 2, figsize=(7.4, 6.3), sharex=True, layout="constrained")
    for i, (transform, label) in enumerate((("r", r"$r_t$"), ("abs(r)", r"$|r_t|$"), ("r^2", r"$r_t^2$"))):
        for j, freq in enumerate(COLORS):
            ax = axes[i, j]
            d = select(rows, frequency=freq, transform=transform)
            lag, rho, iid = (cols(d, k) for k in ("lag", "acf", "iid_null_band"))
            stem(ax, lag, rho, COLORS[freq])
            ax.plot(lag, iid, linestyle="--", color=NEUTRAL, linewidth=.8, label="i.i.d. bands")
            ax.plot(lag, -iid, linestyle="--", color=NEUTRAL, linewidth=.8)
            if i == 0:
                robust = cols(d, "hac_null_band")
                ax.plot(lag, robust, color=GAUSSIAN, linewidth=1.1, label="HAC bands")
                ax.plot(lag, -robust, color=GAUSSIAN, linewidth=1.1)
            ax.set_title(f"({chr(97+2*i+j)}) {freq}: {label}", loc="left")
            if j == 0:
                ax.set_ylabel("Sample ACF")
            if i == 2:
                ax.set_xlabel("Lag")
        lo = min(ax.get_ylim()[0] for ax in axes[i]); hi = max(ax.get_ylim()[1] for ax in axes[i])
        for ax in axes[i]:
            ax.set_ylim(lo, hi)
    axes[0, 0].legend(loc="best", fontsize=7, frameon=False)
    save_figure(fig, "figure_3_autocorrelations")


def multiperiod_figure(rows):
    fig, ax = plt.subplots(figsize=(7.4, 3.4), layout="constrained")
    ax.axhline(0, color=NEUTRAL, linewidth=.9, linestyle="--")
    for freq, color in COLORS.items():
        d = select(rows, frequency=freq)
        ax.plot(cols(d, "horizon_years"), cols(d, "beta_hat"), color=color,
                label=freq, marker="o", markersize=4, linewidth=1.5)
    ax.set_xticks(range(1, 11)); ax.set_xlabel("Return horizon (years)")
    ax.set_ylabel(r"OLS estimate $\widehat{\beta}_k$")
    ax.grid(axis="y", color="#DCE2E7", linewidth=.5)
    ax.legend(frameon=False, loc="best")
    save_figure(fig, "figure_4_multiperiod")


def leverage_figure(rows):
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 4.7), sharex=True, layout="constrained")
    for i, (proxy, label) in enumerate((("r^2", r"$r_{t+k}^2$"), ("abs(r)", r"$|r_{t+k}|$"))):
        for j, freq in enumerate(COLORS):
            ax = axes[i, j]
            d = select(rows, frequency=freq, future_proxy=proxy)
            lag, rho, bands = (cols(d, k) for k in ("lag", "correlation", "hac_null_band"))
            stem(ax, lag, rho, COLORS[freq])
            ax.plot(lag, bands, color=GAUSSIAN, linestyle="--", linewidth=.8, label="HAC null bands")
            ax.plot(lag, -bands, color=GAUSSIAN, linestyle="--", linewidth=.8)
            ax.set_title(f"({chr(97+2*i+j)}) {freq}: {label}", loc="left")
            if j == 0:
                ax.set_ylabel(r"Corr($r_t$, proxy)")
            if i == 1:
                ax.set_xlabel("Lead (periods)")
        lo = min(ax.get_ylim()[0] for ax in axes[i]); hi = max(ax.get_ylim()[1] for ax in axes[i])
        for ax in axes[i]:
            ax.set_ylim(lo, hi)
    axes[0, 0].legend(loc="best", fontsize=7, frameon=False)
    save_figure(fig, "figure_5_leverage")


def tail_figure(curves, thresholds, survival):
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 5.7), layout="constrained")
    tails = {"Left (losses)": DAILY, "Right (gains)": GAUSSIAN}
    for j, freq in enumerate(COLORS):
        ax, hill = axes[:, j]
        for tail, color in tails.items():
            d = select(survival, frequency=freq, tail=tail)
            ax.scatter(cols(d, "log_x"), cols(d, "log_survival"), color=color,
                       s=8, alpha=.72, label=tail, edgecolors="none")
            baseline = select(thresholds, frequency=freq, tail=tail, target_fraction=.01)[0]
            u, a, n, k = (baseline[key] for key in ("threshold", "alpha_hat", "n", "k"))
            xx = np.linspace(np.log(u), max(cols(d, "log_x")), 100)
            ax.plot(xx, np.log(baseline["strict_exceedances"]/n)-a*(xx-np.log(u)),
                    color=color, linewidth=1.2, linestyle="--")
            d = select(curves, frequency=freq, tail=tail)
            hill.plot(cols(d, "k"), cols(d, "alpha_hat"), color=color, linewidth=1.1, label=tail)
            estimates = select(thresholds, frequency=freq, tail=tail)
            hill.scatter(cols(estimates, "k"), cols(estimates, "alpha_hat"), color=color, s=21, zorder=4)
        for a in (2, 3, 4):
            hill.axhline(a, color=NEUTRAL, linewidth=.6, linestyle=":")
        ax.set_title(f"({chr(97+j)}) {freq} tail survival", loc="left")
        hill.set_title(f"({chr(99+j)}) {freq} Hill estimates", loc="left")
        ax.set_xlabel(r"$\log x$"); ax.set_ylabel(r"$\log\widehat{P}(X>x)$")
        hill.set_xlabel(r"Number of order statistics $k$"); hill.set_ylabel(r"$\widehat{\alpha}(k)$")
        hill.set_ylim(bottom=0)
        for axis in (ax, hill):
            axis.grid(axis="y", color="#DCE2E7", linewidth=.5)
    axes[0, 0].legend(frameon=False, fontsize=8, loc="best")
    save_figure(fig, "figure_7_tails")


def main():
    set_style()
    daily = read_csv("safran_daily.csv")
    weekly = read_csv("safran_weekly.csv")
    datesD, rD = get_series(daily, "date", "r_t")
    datesW, rW = get_series(weekly, "week_ending", "r_t_t_plus_k")
    _, pD = get_series(daily, "date", "p_t")
    _, pW_close = get_series(weekly, "week_ending", "p_t_plus_k")
    daily_logs = {row["date"]: float(row["p_t"]) for row in daily}
    pW = np.r_[daily_logs[weekly[0]["date_t"]], pW_close]
    np.testing.assert_allclose(np.diff(pD), rD, atol=1e-12)
    np.testing.assert_allclose(np.diff(pW), rW, atol=1e-12)
    if (len(rD), len(rW)) != (5528, 1127):
        raise ValueError("Unexpected main sample sizes; verify data preparation")

    unit, acfs, tests, multi, leverage = [], [], [], [], []
    dist, exceed, curves, thresholds, survival = [], [], [], [], []
    for freq, p, r, nyr in (("Daily", pD, rD, 252), ("Weekly", pW, rW, 52)):
        unit.extend(unit_root_rows(freq, p, r))
        acf, test = acf_and_tests(freq, r); acfs.extend(acf); tests.extend(test)
        multi.extend(multiperiod_rows(freq, r, nyr))
        leverage.extend(leverage_rows(freq, r))
        distribution, extremes = distributions(freq, r); dist.append(distribution); exceed.extend(extremes)
        hill, tail, surv = hill_and_survival(freq, r)
        curves.extend(hill); thresholds.extend(tail); survival.extend(surv)

    losses = extreme_losses(datesD, rD)
    for file, rows in (("unit_root_tests.csv", unit), ("autocorrelations.csv", acfs),
                       ("dependence_tests.csv", tests), ("multiperiod_regressions.csv", multi),
                       ("leverage.csv", leverage), ("distribution_statistics.csv", dist),
                       ("gaussian_exceedances.csv", exceed), ("five_largest_daily_losses.csv", losses),
                       ("hill_curve.csv", curves), ("tail_indices.csv", thresholds),
                       ("tail_survival.csv", survival)):
        write_rows(file, rows)

    price_figure(daily)
    return_figure(datesD, rD, datesW, rW)
    acf_figure(acfs)
    multiperiod_figure(multi)
    leverage_figure(leverage)
    distribution_figure(rD, rW)
    tail_figure(curves, thresholds, survival)
    print(f"Part I complete: {OUT}, plus seven numbered figures (PDF and PNG).")


if __name__ == "__main__":
    main()

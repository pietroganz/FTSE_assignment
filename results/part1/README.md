# Part I — Safran: numerical results and interpretation

## Sample and reproducibility

The following results use 5,528 daily and 1,127 non-overlapping weekly log-returns from the existing post-merger main sample, ending on 18 December 2026. The underlying data and cutoff have not been changed. The accompanying script `scripts/analyze_safran_part1.py` generates the eleven CSV files and seven figures. The weekly price series starts with the actual daily log-price at the first week's `date_t`, then uses each subsequent week-end log-price; hence its first difference equals the weekly aggregated return exactly. Reported p-values equal to zero in CSV output are numerical underflows, not literal probabilities of zero.

## 1. Random walk and unit roots

`unit_root_tests.csv` reports DF and BIC-selected ADF regressions with a constant on log-prices and log-returns (MacKinnon p-values and critical values). An intercept permits drift; no deterministic time trend is imposed. The lag search uses the statsmodels default maximum (Schwert rule). Daily log-prices yield a DF/ADF statistic of -0.372 (p = 0.915, zero selected lags); weekly log-prices give a DF statistic of -0.362 (p = 0.916) and an ADF statistic of -0.221 (p = 0.936, one selected lag). Returns strongly reject a unit root at either frequency. This is consistent with I(1) log-prices, not proof of a random walk; the ADF design does not specifically accommodate permanent volatility changes or structural breaks. Conventional unit-root inference remains subject to its regularity conditions.

## 2. Uncorrelatedness and nonlinear dependence

`autocorrelations.csv`, `dependence_tests.csv` and Figure 3:

| Diagnostic | Daily | Weekly |
| --- | ---: | ---: |
| Ljung–Box Q(12) | 47.955 | 41.484 |
| Conventional p-value | 3.18e-6 | 4.07e-5 |
| HAC autocorrelation Wald(12) | 7.742 | 15.854 |
| HAC p-value | 0.805 | 0.198 |
| HAC p-value, doubled bandwidth | 0.871 | 0.251 |
| ARCH-LM(12) | 1568.340 | 357.742 |
| ARCH-LM conventional p-value | < 1e-300 | 3.26e-69 |

Conventional correlogram bands are +/-1.96/sqrt(T): pointwise i.i.d. references, not simultaneous confidence bands. For the robust test, let z_t be returns demeaned and divided by their sample root mean square deviation (divisor T). Define the lag-product scores g_t(j) = z_t z_(t-j), setting unavailable leading terms to zero, so their sample mean is the usual sample ACF. Under the null of zero autocorrelation, the denominator estimation has no first-order contribution. Estimate the full long-run covariance matrix S of the first 12 scores using Bartlett/Newey–West weights. The test statistic is T * rho_hat' S^(-1) rho_hat, asymptotically chi-square(12) under suitable weak-dependence, finite score variance and regularity conditions. Pointwise robust null bands are +/-1.96 sqrt(S_jj/T). The bandwidth is floor(4(T/100)^(2/9)): 9 daily and 6 weekly; double it for the sensitivity check. This is a HAC covariance-matrix approach in the spirit of Lobato, Nankervis and Savin (2002), not an exact reproduction of Dalla, Giraitis and Phillips (2022). Its robustness is to conditional heteroskedasticity and suitable serial dependence, not automatically to infinite moments or arbitrary nonstationarity.

The conventional Ljung–Box conclusion changes substantially when dependence in the scores is accommodated. Both robust p-values are above 5%, even after doubling bandwidth: the data do not provide evidence against zero autocorrelation through lag 12 under the test's assumptions. This is failure to reject, not proof of uncorrelatedness or a martingale difference sequence. ACFs of absolute and squared returns exhibit considerable positive persistence; at lag 1 the absolute-return ACF is 0.255 daily and 0.326 weekly, and the squared-return ACF is 0.262 and 0.505. ARCH-LM regresses squared demeaned residuals on a constant and 12 lagged squares and uses (T-12)R^2. The very high LM statistics and the plots are consistent with nonlinear dependence/volatility clustering; they motivate GARCH-type models. If the fourth moment does not exist, the population squared-return ACF is not defined and conventional ARCH-LM approximation may fail; therefore emphasize absolute-return persistence and descriptive evidence rather than treating all nominal p-values as reliable under heavy tails.

## 3. Long-horizon return predictability

`multiperiod_regressions.csv` and Figure 4 use OLS with an intercept of future r(t,t+k) on past r(t-k,t), with the course definition of multiperiod returns. Each pair uses adjacent, distinct windows; pairs overlap as the date advances one observation. Horizons 1–10 years are represented by 252 daily or 52 weekly observations per year, an approximate trading/calendar-year conversion. The plotted slopes are negative at horizons 1–7, positive at 8–9, and negative again at 10 years, with closely similar paths at both frequencies. The minima occur at year 7 daily (-0.553) and year 6 weekly (-0.535). The intermediate-horizon negative slopes resemble some of the mean-reversion evidence in Fama and French (1988), but the pattern is not a clean U shape. At ten years, 489 daily and 88 weekly overlapping regression rows represent only two adjacent ten-year windows' worth of non-overlapping time coverage (one disjoint pair). Repeated overlapping windows do not create independent information. We deliberately report only OLS point estimates, no p-values/confidence intervals/test conclusions, because the sample is short relative to long horizons and OLS may be substantially biased in finite samples. The daily and weekly estimates are not independent replications. No news-impact analysis (Christiano–Eichenbaum) is included, per the student's decision.

## 4. Leverage effect

`leverage.csv` and Figure 5 report Pearson correlations between r_t and future r_(t+k)^2 or |r_(t+k)| at leads 1–24, aligned so that returns precede the volatility proxy. The lag-specific null bands use the HAC long-run variance of the product of standardized aligned observations, under zero cross-correlation with the same automatic bandwidth rule. Most correlations are negative at both frequencies, particularly at short leads: at lead 1 the absolute-return cross-correlations are -0.037 daily and -0.147 weekly; the squared-return counterparts are -0.032 and -0.132. All four lead-one pointwise two-sided tests fail to reject at 5%; some later leads exceed their pointwise bands. This is suggestive of leverage/asymmetry, not decisive joint evidence or identification of a causal mechanism. The bands are not adjusted for multiple testing. The square-based statistic requires finite fourth moments and the inference additional finite score variance; `abs(r)` is a useful complementary proxy, but its robust inference also requires appropriate moments. Consider asymmetric GARCH models in Part II regardless of these inconclusive individual tests.

## 5. Marginal non-Gaussianity and extreme losses

`distribution_statistics.csv`, `gaussian_exceedances.csv`, `five_largest_daily_losses.csv` and Figure 6. Figures and exceedance counts standardize by the full-sample mean and sample SD (divisor T-1), not estimated conditional volatility; the histogram and Scott bandwidth KDE compare with N(0,1), and Q–Q plots retain all observed extremes. The conventional central-moment skewness/kurtosis estimates use divisor T.

| Statistic | Daily | Weekly |
| --- | ---: | ---: |
| Mean | 0.000608 | 0.002980 |
| Sample SD | 0.021419 | 0.047118 |
| Skewness | -0.437 | -0.739 |
| Kurtosis (Gaussian = 3) | 15.398 | 10.134 |
| Jarque–Bera | 35581.09 | 2492.40 |
| HAC skewness/kurtosis Wald p-value | 0.195 | 0.209 |
| HAC Gaussian CDF Wald p-value | 2.19e-53 | 6.20e-9 |

Classical JB has extremely small nominal p-values, but its i.i.d. calibration does not account for dependence. The first robust moment Wald uses the normal-null influence scores (z^3-3z, z^4-6z^2+3) with z standardized using divisor T, following the general HAC principle of Bai and Ng (2005). Its large estimated covariance (sensitive to high-order moments/extremes) means it does not reject at 5%, including the doubled-bandwidth sensitivity check. This is not evidence that the marginal distribution is normal. After inspecting this low-power moment diagnostic, add an explicitly supplementary, exploratory HAC CDF-moment Wald test at c = -2, -1, 0, 1, 2. The moment is the empirical CDF at c minus Phi(c). The null influence scores include estimation of location and scale: I(z<=c)-Phi(c)+phi(c)[z+c(z^2-1)/2]. The same Bartlett covariance rule and chi-square(5) calibration (under regular weak dependence and a normal marginal null) give very small p-values even with double bandwidth. This is a test of selected CDF implications of Gaussianity, not a fully omnibus test; it is not selected in place of or concealed from the other results. The plots and extreme-loss evidence are especially informative given possible nonexistence of higher moments. Note that rejection concerns the unconditional marginal return distribution, not Gaussianity of conditional innovations in an eventual GARCH model.

| Daily losses, ranked by log-return | Log-return | Simple loss (%) | Standardized return | Gaussian left probability | Mean interval (trading days) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2020-03-18 | -0.25973 | 22.87 | -12.15 | 2.72e-34 | 3.68e33 |
| 2020-03-12 | -0.18454 | 16.85 | -8.64 | 2.71e-18 | 3.69e17 |
| 2020-04-01 | -0.17968 | 16.45 | -8.42 | 1.93e-17 | 5.19e16 |
| 2008-07-31 | -0.17171 | 15.78 | -8.04 | 4.31e-16 | 2.32e15 |
| 2020-03-23 | -0.14893 | 13.84 | -6.98 | 1.46e-12 | 6.85e11 |

The simple return is exp(r_t)-1; the percentage loss is its negative multiplied by 100. For each realized loss, p = Phi(z_t); the expected number of observations at least this negative in the Gaussian benchmark is T*p, and 1/p is the implied average recurrence interval (not a forecast). These are plug-in marginal Gaussian benchmarks, not tests of the probabilities of sample order statistics; clustering precludes independent-event interpretation. For the one-sided -4 threshold the benchmark probability is 0.0000316712 (0.003167%), implying once per 31,574 periods on average. Daily: 17/5528 = 0.3075% observed, compared with 0.175 expected observations (97.1 times expected). Weekly: 4/1127 = 0.3549% observed, compared with 0.0357 expected observations (112.1 times expected). Two-sided and right-tail comparisons are also supplied. Expected counts use linearity of expectation, not assumed independence.

## 6. Tail indices and moment existence

`tail_indices.csv`, `hill_curve.csv`, `tail_survival.csv` and Figure 7. Fit separate tails to positive loss magnitudes -r_t and positive gains r_t, using descending order statistics, with alpha_hat(k) = [mean_{j=1..k} log(X_(j)/X_(k+1))]^(-1). The threshold is chosen separately per tail; k is rounded as a fraction of the *full* sample size, as in the slides. The 1% estimate is the baseline; 2.5% and 5% are threshold sensitivity checks. Hill plots cover k from 5 to 10% of T and mark the three thresholds. The log-log plot uses strict empirical exceedances P_hat(X>x) over the whole sample, omitting the maximum where strict survival is zero; dashed lines use the 1% Hill slope and are anchored at the empirical threshold survival. The fit is approximate, not a least-squares line.

| Fraction | Daily loss | Daily gain | Weekly loss | Weekly gain |
| --- | ---: | ---: | ---: | ---: |
| 1% (55 / 11) | 3.060 | 3.514 | 3.248 | 3.905 |
| 2.5% (138 / 28) | 2.560 | 3.221 | 2.414 | 2.574 |
| 5% (276 / 56) | 2.554 | 2.769 | 2.281 | 3.101 |

Under Pareto/regularly varying tails, absolute moments of order strictly below min(alpha_L, alpha_R) exist, and those strictly above do not (the boundary can depend on the precise slowly varying factor). All displayed estimates are above 2 and below 4; point estimates are consistent with finite variance and infinite fourth moment, with third-moment existence sensitive to the threshold. For the 1% estimates the weekly tail uses only 11 extremes. Estimation uncertainty and volatility clustering, the threshold bias–variance tradeoff, and possible departures from a genuine Pareto tail are major limitations. The Hill curve is a tuning sensitivity diagnostic, not a confidence band. No i.i.d.-based Hill confidence intervals or formal moment-existence declarations are made. In particular, evidence of infinite *unconditional returns'* fourth moment does not establish infinite fourth moment of the GARCH innovations in Parts II/III.

## References for the methods

- Cavaliere, G., *Financial and Time Series Econometrics: Part I*, course slides, pp. 6–18, especially pp. 9–15.
- Fama, E. F. and French, K. R. (1988), [Permanent and Temporary Components of Stock Prices](https://doi.org/10.1086/261535), *Journal of Political Economy* 96(2), 246–273. Poterba, J. M. and Summers, L. H. (1988), [Mean Reversion in Stock Prices: Evidence and Implications](https://doi.org/10.1016/0304-405X(88)90021-9), *Journal of Financial Economics* 22(1), 27–59.
- Lobato, I. N., Nankervis, J. C. and Savin, N. E. (2002), [Testing for Zero Autocorrelation in the Presence of Statistical Dependence](https://www.cambridge.org/core/journals/econometric-theory/article/abs/testing-for-zero-autocorrelation-in-the-presence-of-statistical-dependence/BB9E13D0554A1857F3090649CA1EFFC4), *Econometric Theory* 18(3). Dalla, V., Giraitis, L. and Phillips, P. C. B. (2022), [Robust Tests for White Noise and Cross-Correlation](https://doi.org/10.1017/S0266466620000341), *Econometric Theory* 38(5), 913–941.
- Engle, R. F. (1982), *Autoregressive Conditional Heteroscedasticity with Estimates of the Variance of United Kingdom Inflation*, *Econometrica* 50(4), 987–1007.
- Bai, J. and Ng, S. (2005), [Tests for Skewness, Kurtosis, and Normality for Time Series Data](https://www.columbia.edu/~jb3064/papers/2005_Testing_skewness_kurtosis_and_normality_for_time_series.pdf), *Journal of Business & Economic Statistics* 23(1), 49–60.
- Hill, B. M. (1975), *A Simple General Approach to Inference About the Tail of a Distribution*, *Annals of Statistics* 3(5), 1163–1174.

# Part II: four-model comparison

Gaussian QML with a constant conditional mean and robust sandwich covariance. All dimensional estimates, likelihoods and criteria use decimal returns. Model names GJR and EGARCH denote asymmetric (1,1) specifications, each with one signed-shock term. Only the previously saved training observations are used.

## Comparable estimation

IGARCH substitutes beta=1-alpha into the same GARCH variance engine at every likelihood call. It has three free parameters including the mean; its reported beta and covariance are derived from alpha. The two models use the same fixed training backcast, variance bounds, Gaussian density and observations. The unrestricted fit is also started at the restricted optimum. The restricted likelihood must not exceed the unrestricted likelihood beyond the recorded numerical tolerance. GJR is additionally started at its nested GARCH fit. Multiple deterministic starts are compared within each prescribed specification; this is numerical optimization, not additional candidate selection. Optimizer success and multistart agreement do not prove a global optimum.

The original GARCH result is reproduced by refitting its same likelihood and initialization, leaving its saved artifacts unchanged. GJR presample positive/negative squared shocks receive equal weight in the backcast. EGARCH initializes log h_1=omega+beta*log(backcast), with presample standardized shock effects centered at their Gaussian expectations. Every final recursion and decimal Gaussian likelihood is independently reconstructed.

Numerical scale y=100*r: linear-variance omega=omega_y/10000. EGARCH instead uses omega_decimal=omega_y-2*(1-beta)*log(100); its full covariance includes the derivative d(omega_decimal)/d(beta)=2*log(100). Means divide by 100. log L_decimal=log L_scaled+n*log(100). Robust covariance is computed in the free parameterization and transformed by the full Jacobian. Normal Wald p-values are conventional approximations, especially at positivity/stationarity boundaries. No ordinary chi-square LR calibration is claimed for the IGARCH restriction on the stationarity boundary.

Parameter CSVs contain estimates, robust SEs, Wald z statistics and normal p-values. Their natural logs are also saved, since extreme normal tails can underflow to zero in ordinary probability units. A printed zero is not an exact probability statement. Derived IGARCH beta has the same SE as alpha and perfect negative covariance with it; persistence is fixed, not estimated as another parameter. The imposed restrictions determine the IC parameter count.

## Model-specific conditions

For GARCH/GJR define A(Z)=beta+(alpha+gamma*I(Z<0))*Z^2, taking gamma=0 for GARCH and IGARCH. Positivity requires omega>0, beta>=0, alpha>=0, alpha+gamma>=0. A causal strictly stationary variance exists when E log A<0. Under iid Gaussian innovations, covariance stationarity requires p=alpha+beta+gamma/2<1 and Var(r)=omega/(1-p). A finite fourth return moment requires q=beta^2+2*beta*(alpha+gamma/2)+3*(alpha^2+alpha*gamma+gamma^2/2)<1. When it exists, Pearson kurtosis is 3*(1-p^2)/(1-q). More generally, the return moment 2s requires E[A^s]<1 and E|Z|^(2s)<infinity. Asymmetric non-Gaussian innovations change the gamma/2 and fourth-moment expressions.

Exact IGARCH with omega>0 and nondegenerate Gaussian squared innovations can be strictly stationary even though p=1 and its stationary unconditional variance is infinite. Its return moments below order two can exist; finite variance, population kurtosis and covariance-based volatility measures cannot be assumed.

EGARCH uses log h_t=omega+alpha*(|z_(t-1)|-sqrt(2/pi))+gamma*z_(t-1) +beta*log h_(t-1). Positivity is automatic and log-variance persistence is beta. For |beta|<1 and appropriate log-innovation moments the causal log-variance process is strictly stationary. Under the working Gaussian law all positive return moments then exist; this is not guaranteed for heavy-tailed innovations merely because Gaussian QML was used. E[h] is computed by the convergent product of Gaussian exponential moments, not exp(E[log h]). The code also computes E[h^2] and Gaussian-law kurtosis using that product. For g(Z)= alpha*(|Z|-sqrt(2/pi))+gamma*Z, E[h^s]=exp(s*omega/(1-beta)) times product_j E exp(s*beta^j*g(Z)). Filter invertibility and all QML regularity conditions are not established by these generative moment checks.

All reported stationarity/moment results are point-estimate implications of the iid Gaussian working model, not moment-existence findings for Safran. GJR gamma>0 and EGARCH gamma<0 imply larger variance responses to negative than positive shocks of equal size at a fixed prior variance.

## Diagnostics and NIC distances

Ljung-Box tests zero autocorrelations through the stated lag in z_t, z_t^2 or |z_t|; ARCH-LM regresses z_t^2 on an intercept and its own lags. Reported chi-square p-values use lag degrees of freedom (model_df=0 and ddof=0); they are conventional screening approximations, without a correction for estimating the GARCH filter. Subtracting the GARCH parameter count is not a general calibration. Standard references rely on suitable weak dependence and finite moments; tests on squares can require fourth and higher moments. Heavy tails, remaining conditional heteroskedasticity and parameter estimation can distort size. These tests are not made robust by the parameter sandwich covariance. No bootstrap or multiplicity correction is applied; lag horizons are fixed before estimation. Nonrejection does not establish independence, the martingale-difference property, normality or model adequacy. ACF bands are pointwise iid reference bands only.

Engle-Ng screens regress z_t^2 on an intercept and, separately, lagged negative-sign, negative-size and positive-size variables, with size measured by the fitted raw innovation. The joint screen uses all three variables and n*R^2 with chi-square(3) reference. Joint-regression coefficient tests are also saved. These practical regressions omit parameter-score corrections discussed in Engle-Ng and have no bootstrap calibration. OLS t and n*R^2 p-values, Jarque-Bera references and the residual portmanteau tests are preliminary, not properly calibrated fitted-GARCH specification tests. They are not used to construct a p-value ranking or a composite score.

NIC empirical points, counts, bin boundaries and baseline reference innovations are unchanged for every candidate. A common h_star is the baseline median fitted training variance. Fixed curves are hypothetical responses to a common innovation x with that prior variance; they are not the empirical conditional average. NIC distance uses actual candidate fitted variances averaged within each unchanged bin: sum_B(n_B/N)*(empirical_B-model_B)^2. Empty bins have zero weight; singleton/sparse occupied bins remain. The unweighted mean of these squared differences is a tail-sensitive check. Units are decimal return to the fourth power. No distance is calculated from the fixed-state curve.

The empirical points retain baseline centering, whereas candidate means are estimated separately. The requested variance-only distances therefore ignore the small candidate/baseline mean difference. As a sensitivity, a common-centered second-moment comparison adds (mu_model-mu_baseline)^2 to each fitted variance bin average. Both versions are saved. The hypothetical fixed curves keep the same innovation value x for each model, rather than redefining empirical bins.

## Stylized-fact simulations

Use 500 Gaussian paths per model/frequency, with 3000 presample updates, a common finite initial variance equal to h_star, the training sample length, a fixed seed and common Gaussian draws within frequency. All parameters are held fixed. The 2.5/50/97.5% summaries are Monte Carlo reference ranges, not confidence intervals incorporating parameter uncertainty or formal fit tests. No simulated model is re-estimated. Empirical/sample statistics use the same definitions on raw returns: simulated returns add the fitted mean to their innovations. Sample variance/kurtosis and linear ACFs center internally; absolute/squared-return ACFs and the leverage correlation use raw returns. IGARCH rows explicitly describe finite-start trajectories after warmup; discarding warmup cannot create a finite-variance stationary law. IGARCH sample variance, kurtosis and sample correlations must not be interpreted as estimates of nonexistent stationary population moments or used to validate a finite-variance model. Other models' simulations approximate their Gaussian stationary law after warmup. Finite warmup and Monte Carlo variation remain limitations. Every simulated path is retained; no clipping or explosive-path deletion is allowed.

The five stylized facts are assessed via return ACFs, absolute/squared-return ACFs, unconditional kurtosis, signed-return/next-squared-return correlation and fixed-state asymmetry, and the longer-lag absolute-return ACF plus the model's own persistence parameter. These parameters have different meanings across specifications. Gaussian innovations give symmetric unconditional return margins even when volatility responds asymmetrically; they cannot by themselves replicate innovation skewness. Empirical heavy tails do not establish a population fourth moment or validate a Gaussian innovation law.

## Daily: comparative selection table

Training: 2005-05-12 to 2019-10-09, 3,685 returns. Residual horizon shown below is 20; all predefined horizons are available in the diagnostic CSVs. Parentheses after parameters contain robust SEs.

| Quantity / criterion | GARCH | IGARCH | GJR | EGARCH |
| --- | ---: | ---: | ---: | ---: |
| mu | 0.00110262 (0.000271) | 0.00110024 (0.000272) | 0.000855391 (0.000266) | 0.00075057 (0.00026) |
| omega | 1.67657e-06 (8.4e-07) | 8.62386e-07 (4.41e-07) | 2.15524e-06 (9.62e-07) | -0.0511705 (0.0208) |
| alpha[1] | 0.0356922 (0.00882) | 0.0368069 (0.00947) | 0.0112181 (0.0062) | 0.0693731 (0.0168) |
| gamma[1] | -- | -- | 0.0513719 (0.0151) | -0.0528757 (0.0105) |
| beta[1] | 0.960107 (0.00981) | 0.963193 (0.00947) | 0.957836 (0.0107) | 0.993244 (0.00262) |
| Log likelihood | 9584.2907 | 9581.2672 | 9605.0722 | 9619.9917 |
| 1. AIC (lower is better) | -19160.5814 | -19156.5343 | -19200.1445 | -19229.9834 |
| 2. BIC (lower is better) | -19135.7333 | -19137.8982 | -19169.0844 | -19198.9233 |
| Persistence (model-specific) | 0.995799 | 1.000000 | 0.994740 | 0.993244 |
| Strict stationarity, Gaussian law | True | True | True | True |
| Covariance stationarity, Gaussian law | True | False | True | True |
| Unconditional variance, Gaussian law | 0.000399101 | undefined | 0.00040977 | 0.000610463 |
| 3. LB z p at horizon | 0.09563 | 0.1044 | 0.06118 | 0.05086 |
| 3. LB squared z p at horizon | 0.9948 | 0.9926 | 0.978 | 0.9746 |
| 3. LB absolute z p at horizon | 0.2201 | 0.213 | 0.5105 | 0.4381 |
| 3. ARCH-LM p at horizon | 0.9947 | 0.993 | 0.9749 | 0.9701 |
| 3. Engle-Ng joint p | 0.1316 | 0.1447 | 0.7885 | 0.8797 |
| 3. Residual Pearson kurtosis | 5.2459 | 5.3177 | 5.1669 | 5.2120 |
| 4. NIC observation-weighted MSE | 9.0836e-09 | 1.0036e-08 | 9.5713e-09 | 8.0615e-09 |
| 4. NIC unweighted MSE | 3.4335e-07 | 3.9343e-07 | 5.1252e-07 | 2.7428e-07 |
| 5. Model unconditional Pearson kurtosis | 4.3097 | undefined | 5.4375 | 4.3239 |
| Converged | True | True | True | True |

IGARCH beta is derived; its three free parameters determine AIC/BIC. EGARCH omega is a log-variance intercept and is not directly comparable to the linear-variance intercepts. Undefined IGARCH variance/kurtosis means no finite stationary population moment, not a missing estimation result.

Restricted-minus-unrestricted log likelihood: -3.023532336; allowed numerical tolerance: 7.38576e-05. Saved-baseline likelihood reproduced to 5.45697e-11.

### Criterion 5: simulated stylized-fact reference ranges

Each cell is median [2.5%,97.5%]. IGARCH ranges are finite-start descriptions only. The empirical training statistic is shown separately.

| Fact / statistic | Training | GARCH | IGARCH (finite start) | GJR | EGARCH |
| --- | ---: | ---: | ---: | ---: | ---: |
| max_abs_return_acf | 0.0423 | 0.03943 [0.02614,0.06006] | 0.04596 [0.02856,0.07588] | 0.04124 [0.02601,0.07203] | 0.04147 [0.02596,0.0656] |
| abs_return_acf_1 | 0.1764 | 0.107 [0.04199,0.2127] | 0.2056 [0.07432,0.4251] | 0.1303 [0.0578,0.2608] | 0.1345 [0.06528,0.2259] |
| sample_pearson_kurtosis | 7.739 | 3.652 [3.147,5.433] | 4.684 [3.38,9.964] | 3.951 [3.257,6.87] | 3.978 [3.39,5.663] |
| leverage_correlation_1 | -0.04068 | -0.0015 [-0.04876,0.03725] | -0.002377 [-0.06148,0.04836] | -0.02294 [-0.07427,0.01996] | -0.03304 [-0.07789,0.006756] |
| abs_return_acf_horizon | 0.1339 | 0.09233 [0.03467,0.2095] | 0.1901 [0.06792,0.4094] | 0.1096 [0.04141,0.241] | 0.1104 [0.05306,0.2018] |

## Weekly: comparative selection table

Training: 2005-05-20 to 2019-10-04, 751 returns. Residual horizon shown below is 12; all predefined horizons are available in the diagnostic CSVs. Parentheses after parameters contain robust SEs.

| Quantity / criterion | GARCH | IGARCH | GJR | EGARCH |
| --- | ---: | ---: | ---: | ---: |
| mu | 0.00437098 (0.00131) | 0.00436173 (0.00131) | 0.00346653 (0.00133) | 0.00339863 (0.00132) |
| omega | 1.92376e-05 (1.34e-05) | 9.72814e-06 (6.42e-06) | 2.24303e-05 (1.55e-05) | -0.0934209 (0.0928) |
| alpha[1] | 0.0643739 (0.0206) | 0.0698871 (0.0226) | 0.0200982 (0.0144) | 0.106821 (0.0576) |
| gamma[1] | -- | -- | 0.0722352 (0.0371) | -0.0741555 (0.0318) |
| beta[1] | 0.925994 (0.0248) | 0.930113 (0.0226) | 0.929814 (0.0238) | 0.9852 (0.0144) |
| Log likelihood | 1355.1789 | 1354.4079 | 1359.4211 | 1358.2803 |
| 1. AIC (lower is better) | -2702.3578 | -2702.8157 | -2708.8422 | -2706.5605 |
| 2. BIC (lower is better) | -2683.8722 | -2688.9515 | -2685.7352 | -2683.4535 |
| Persistence (model-specific) | 0.990368 | 1.000000 | 0.986030 | 0.985200 |
| Strict stationarity, Gaussian law | True | True | True | True |
| Covariance stationarity, Gaussian law | True | False | True | True |
| Unconditional variance, Gaussian law | 0.00199727 | undefined | 0.00160564 | 0.00215175 |
| 3. LB z p at horizon | 0.1279 | 0.146 | 0.09036 | 0.09781 |
| 3. LB squared z p at horizon | 0.06497 | 0.1284 | 0.04108 | 0.0007396 |
| 3. LB absolute z p at horizon | 0.2958 | 0.3659 | 0.1873 | 0.1033 |
| 3. ARCH-LM p at horizon | 0.05884 | 0.1119 | 0.03157 | 0.0005845 |
| 3. Engle-Ng joint p | 0.08763 | 0.08785 | 0.2779 | 0.4889 |
| 3. Residual Pearson kurtosis | 4.1569 | 4.1135 | 4.3713 | 4.4471 |
| 4. NIC observation-weighted MSE | 6.0323e-07 | 6.7852e-07 | 5.8966e-07 | 4.3247e-07 |
| 4. NIC unweighted MSE | 4.608e-06 | 6.0678e-06 | 5.7492e-06 | 3.5928e-06 |
| 5. Model unconditional Pearson kurtosis | 5.2846 | undefined | 4.7533 | 4.3411 |
| Converged | True | True | True | True |

IGARCH beta is derived; its three free parameters determine AIC/BIC. EGARCH omega is a log-variance intercept and is not directly comparable to the linear-variance intercepts. Undefined IGARCH variance/kurtosis means no finite stationary population moment, not a missing estimation result.

Restricted-minus-unrestricted log likelihood: -0.7710605225; allowed numerical tolerance: 2.1033e-05. Saved-baseline likelihood reproduced to 2.72848e-12.

### Criterion 5: simulated stylized-fact reference ranges

Each cell is median [2.5%,97.5%]. IGARCH ranges are finite-start descriptions only. The empirical training statistic is shown separately.

| Fact / statistic | Training | GARCH | IGARCH (finite start) | GJR | EGARCH |
| --- | ---: | ---: | ---: | ---: | ---: |
| max_abs_return_acf | 0.09715 | 0.07871 [0.04506,0.1379] | 0.08665 [0.04609,0.1473] | 0.07716 [0.04677,0.1347] | 0.07752 [0.04675,0.1355] |
| abs_return_acf_1 | 0.1792 | 0.1217 [0.01838,0.2856] | 0.1861 [0.04913,0.418] | 0.112 [0.008917,0.2761] | 0.124 [0.01884,0.2717] |
| sample_pearson_kurtosis | 6.006 | 3.585 [2.883,5.599] | 4.128 [3.006,9.464] | 3.58 [2.902,6.015] | 3.795 [3.012,5.758] |
| leverage_correlation_1 | -0.1271 | -0.004081 [-0.1029,0.0904] | -0.001337 [-0.1175,0.102] | -0.0337 [-0.1338,0.05911] | -0.04643 [-0.1544,0.04372] |
| abs_return_acf_horizon | 0.214 | 0.09815 [-0.01145,0.2551] | 0.1639 [0.02059,0.3998] | 0.08427 [-0.02227,0.2384] | 0.09852 [-0.002649,0.2272] |

## Primary and library references

- [arch EGARCH equation](https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.EGARCH.html)
- [arch robust covariance](https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html)
- [Engle and Ng (1993), section II](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x)
- [Bollerslev, Engle and Nelson (1994), sections 1.3 and 3](https://public.econ.duke.edu/~boller/Published_Papers/ben_hand_94.pdf)

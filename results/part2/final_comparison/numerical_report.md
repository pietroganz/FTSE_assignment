# Part II: final Gaussian and Student-t comparison

The final candidate set contains six daily and eight weekly models. Only six new Student-t specifications are estimated; all eight Gaussian fits and their simulation results are reused unchanged. No AR extension, broader search, holdout analysis or Part III calculation is performed.

## Estimation and comparable likelihoods

All models use the same saved training observations, constant mean, fixed training backcast, decimal-return likelihood convention and previously specified diagnostic horizons. Internally y=100*r; log L_r=log L_y+n*log(100). Means divide by 100, linear variance intercepts by 10000. EGARCH omega_r=omega_y-2*(1-beta)*log(100), with the full cross-beta covariance Jacobian. Student nu is estimated jointly and uses arch's numerical bounds [2.05,500], which enforce nu>2; proximity to a bound is reported. Student-t is standardized to unit variance, with scale sqrt((nu-2)/nu) relative to an ordinary t random variable. All criteria count nu as a free parameter. Exact IGARCH-t uses beta=1-alpha, four free parameters including mean and nu, and the same GARCH engine/backcast as its unrestricted parent. Its covariance is estimated in the restricted free parameterization; reported beta is derived. Weekly likelihood nesting is explicitly verified. Multiple deterministic starts concern numerical reliability within the prescribed models, not additional specification search.

Gaussian fits are Gaussian QML with their previously reported sandwich covariance. Student fits are conditional maximum likelihood under the maintained standardized-t density, otherwise pseudo-ML. The reported robust sandwich uses Student likelihood scores and curvature. It does not import Gaussian QML's conditional-variance consistency: under density misspecification, Student pseudo-ML can estimate a different scale/dynamics, and sandwich covariance does not repair inconsistency, filter invertibility, nonstandard integrated/boundary inference or failed regularity. Normal Wald p-values are conventional approximations. No zero-null Wald p-value is reported for nu, since zero is inadmissible; Gaussianity is the nu=infinity limit. AIC/BIC are conventional likelihood comparisons, not calibrated proof of model truth or boundary-aware selection.

EGARCH deliberately retains arch's Gaussian centering constant c_N=sqrt(2/pi) in estimation, initialization, NICs and simulations. This is a documented alternative parameterization, not an assumption that E_t|Z| equals c_N. For standardized t, c_t=sqrt(nu-2)*Gamma((nu-1)/2)/(sqrt(pi)*Gamma(nu/2)). The equivalent t-centered intercept is omega_tcenter=omega_arch+alpha*(c_t-c_N). Its estimate and robust delta-method SE include alpha/nu cross-covariances and are saved in models.json. The identical likelihood/paths are obtained with a centered recursion and the corresponding presample centering correction; blindly changing c_N without the intercept/presample adjustment would change the fit.

## Strict stationarity and distribution-specific moments

For GARCH/GJR under symmetric unit-variance t innovations, positivity requires omega>0, beta>=0, alpha>=0, alpha+gamma>=0. A(Z)=beta+(alpha+gamma*I(Z<0))*Z^2. Strict causal stationarity uses E log A<0 (quadrature under the fitted t law). Finite variance uses p=alpha+beta+gamma/2<1 and equals omega/(1-p). If nu>4, kappa_Z=3*(nu-2)/(nu-4); a finite fourth return moment further requires q=beta^2+2*beta*(alpha+gamma/2)+kappa_Z*(alpha^2+alpha*gamma+gamma^2/2)<1. Then return kurtosis is kappa_Z*(1-p^2)/(1-q). Nu<=4 precludes a finite fourth return moment even if variance exists. Exact IGARCH can be strictly stationary while its stationary unconditional variance is infinite; kurtosis is then undefined.

EGARCH-t log variance can be strictly stationary when |beta|<1 since nu>2 ensures the relevant log-shock moment. Return moments additionally require exponential moments: E[h^s]=exp(s*omega/(1-beta))*product_j E exp(s*beta^j*g(Z)), g(Z)=alpha*(|Z|-c_N)+gamma*Z. Student polynomial tails make each exponential expectation divergent whenever s*beta^j*(alpha+gamma)>0 or s*beta^j*(alpha-gamma)>0. For nonnegative beta, alpha+|gamma|>0 therefore makes all positive h moments infinite, despite unit-variance Z and strict stationarity. Negative beta also requires checking alternating signs. The code checks these tail slopes explicitly, rather than substituting Gaussian moment formulas. With infinite E h, unconditional return variance is infinite, kurtosis/covariance ACFs are undefined, and finite simulation statistics cannot validate finite population moments. Exceptional bounded-shock/constant-log-variance cases are handled separately. All conditions concern fitted maintained-law point estimates, not proven Safran moments.

## Comparable diagnostics, NICs and simulations

Keep daily Ljung-Box/ARCH horizons 5/10/20 and weekly 4/8/12, ACF lags 40/26, and the previous conventional Engle-Ng regressions. All these fitted-residual p-values are preliminary: filter estimation, moment/dependence requirements, heavy tails and multiplicity are not calibrated by a sandwich parameter covariance. Distribution Q-Q plots compare Student standardized residuals with their own fitted standardized-t law. PIT KS/CvM distances, empirical/fitted quantiles and 1% tail counts are descriptive; no ordinary KS/CvM p-value is reported with estimated parameters. A good-looking t Q-Q plot does not establish iid innovations or validate the variance recursion.

Reuse original empirical NIC points, baseline-centered innovations, bin boundaries/counts, all pairs and three widths, with the same baseline-median reference variance. Fixed-state curves and fitted varying-state bin averages are shown separately. Distance is sum(n_bin/N)*(empirical_bin-average_fitted_h_bin)^2, plus an unweighted occupied-bin mean. Empty bins have zero weight; sparse occupied bins remain. A mean-centering sensitivity adds (mu_model-mu_baseline)^2 to model bin means. No loss uses the fixed-state curve. Conventional empirical +/-2 SE bars ignore dependence, estimated parameters, bin bias and heavy-tail issues. Distances are descriptive in-sample losses, not uncertainty-calibrated rankings.

Student simulations use 500 paths and 3000 warmup observations by default, sample-matched lengths, common finite initial baseline-median variance and common uniforms obtained from the earlier seeded Gaussian draws (20261221/20261222). Each fitted t inverse CDF supplies that model's innovations, without truncation. All paths are retained; any numerical non-finiteness raises an explicit failure, never a silently clipped/deleted path. All Gaussian simulation outputs are reused. Finite-start/warmup summaries are labeled separately from population targets whenever second/fourth moments fail. Quantile ranges describe fixed-parameter Monte Carlo behavior, not fit-test p-values or parameter-uncertainty intervals. Raw returns include each fitted mean; sample variance/kurtosis and linear ACF center internally, while absolute/squared-return ACF and leverage correlation use raw returns. Moment-target flags conservatively require finite fourth moments for squared-return ACF/kurtosis/leverage correlations.

## Weekly lag-one conditional-mean investigation

Test zero lag-one covariance using centered adjacent products g_t=(r_t-rbar)*(r_(t-1)-rbar). Estimate the long-run variance of g with Bartlett HAC, primary bandwidth floor(4*(m/100)^(2/9)) and sensitivities 0/4/8/12, m=n-1. Bandwidth zero is heteroskedasticity-only robust; positive bandwidths also allow dependence in the products. The sample ACF uses the same full-sample centered denominator as before. Under H0 the denominator's estimation has no first-order contribution, and mean estimation has zero population derivative. The normal statistic tests a covariance moment without estimating an AR(1) mean equation. Validity still requires a suitable CLT, finite adjacent-product variance and sufficiently weak dependence; heavy tails/structural changes can invalidate it. Apply the same screens to every weekly fitted z; those additionally ignore filter-parameter estimation, so they are preliminary. No multiplicity correction or automatic AR decision is claimed.

## Daily: comprehensive comparative table

Training: 3685 returns, 2005-05-12 through 2019-10-09. Residual horizon shown: 20. Parameter parentheses are robust SEs. nu='--' denotes Gaussian. Finite-law moment values are decimal return squared; statuses distinguish infinite from missing.

| Quantity / criterion | GARCH | IGARCH | GJR | EGARCH | GJR-t | EGARCH-t |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| mu | 0.0011026 (0.000271) | 0.0011002 (0.000272) | 0.00085539 (0.000266) | 0.00075057 (0.00026) | 0.00074386 (0.000236) | 0.00066669 (0.000235) |
| omega | 1.6766e-06 (8.4e-07) | 8.6239e-07 (4.41e-07) | 2.1552e-06 (9.62e-07) | -0.05117 (0.0208) | 2.9649e-06 (1.23e-06) | -0.07494 (0.0287) |
| alpha[1] | 0.035692 (0.00882) | 0.036807 (0.00947) | 0.011218 (0.0062) | 0.069373 (0.0168) | 0.018133 (0.00662) | 0.10686 (0.02) |
| gamma[1] | -- | -- | 0.051372 (0.0151) | -0.052876 (0.0105) | 0.079193 (0.0216) | -0.073135 (0.0135) |
| beta[1] | 0.96011 (0.00981) | 0.96319 (0.00947) | 0.95784 (0.0107) | 0.99324 (0.00262) | 0.93823 (0.0133) | 0.98996 (0.00365) |
| nu | -- | -- | -- | -- | 5.5304 (0.495) | 5.6598 (0.522) |
| Log likelihood | 9584.2907 | 9581.2672 | 9605.0722 | 9619.9917 | 9715.5382 | 9727.9479 |
| 1. AIC | -19160.5814 | -19156.5343 | -19200.1445 | -19229.9834 | -19419.0765 | -19443.8958 |
| 2. BIC | -19135.7333 | -19137.8982 | -19169.0844 | -19198.9233 | -19381.8043 | -19406.6236 |
| Persistence (model-specific) | 0.995799 | 1.000000 | 0.994740 | 0.993244 | 0.995958 | 0.989963 |
| Strict stationarity | True | True | True | True | True | True |
| Covariance stationarity | True | False | True | True | True | False |
| Finite fourth moment | True | False | True | True | False | False |
| Unconditional variance | 0.000399101 | -- | 0.00040977 | 0.000610463 | 0.000733591 | -- |
| Variance status | finite | infinite | finite | finite | finite | infinite |
| Unconditional Pearson kurtosis | 4.3097 | -- | 5.4375 | 4.3239 | -- | -- |
| Kurtosis status | finite | undefined_infinite_variance | finite | finite | infinite_fourth_moment | undefined_infinite_variance |
| 3. LB z p | 0.09563 | 0.1044 | 0.06118 | 0.05086 | 0.05131 | 0.04099 |
| 3. LB squared z p | 0.9948 | 0.9926 | 0.978 | 0.9746 | 0.8364 | 0.9296 |
| 3. LB absolute z p | 0.2201 | 0.213 | 0.5105 | 0.4381 | 0.7831 | 0.7131 |
| 3. ARCH-LM p | 0.9947 | 0.993 | 0.9749 | 0.9701 | 0.7648 | 0.917 |
| 3. Engle-Ng joint p | 0.1316 | 0.1447 | 0.7885 | 0.8797 | 0.8239 | 0.9569 |
| 3. Fitted-law PIT KS distance | 0.04396 | 0.04584 | 0.03718 | 0.03602 | 0.01531 | 0.01251 |
| 4. NIC weighted MSE | 9.0836e-09 | 1.0036e-08 | 9.5713e-09 | 8.0615e-09 | 1.427e-08 | 9.3808e-09 |
| 4. NIC unweighted MSE | 3.4335e-07 | 3.9343e-07 | 5.1252e-07 | 2.7428e-07 | 9.0948e-07 | 4.0565e-07 |
| 5. Model leverage response | False | False | True | True | True | True |
| Converged | True | True | True | True | True | True |
| 5. max_abs_return_acf; observed 0.0423 | 0.03943 [0.0261,0.0601] | 0.04596 [0.0286,0.0759] | 0.04124 [0.026,0.072] | 0.04147 [0.026,0.0656] | 0.05449 [0.0325,0.113] | 0.04597 [0.0297,0.086] |
| 5. abs_return_acf_1; observed 0.1764 | 0.107 [0.042,0.213] | 0.2056 [0.0743,0.425] | 0.1303 [0.0578,0.261] | 0.1345 [0.0653,0.226] | 0.2229 [0.11,0.431] | 0.163 [0.0864,0.257] |
| 5. sample_pearson_kurtosis; observed 7.739 | 3.652 [3.15,5.43] | 4.684 [3.38,9.96] | 3.951 [3.26,6.87] | 3.978 [3.39,5.66] | 11.09 [6.1,39.6] | 8.529 [5.83,23.8] |
| 5. leverage_correlation_1; observed -0.04068 | -0.0015 [-0.0488,0.0372] | -0.002377 [-0.0615,0.0484] | -0.02294 [-0.0743,0.02] | -0.03304 [-0.0779,0.00676] | -0.02302 [-0.102,0.0371] | -0.03218 [-0.0918,0.0174] |
| 5. abs_return_acf_horizon; observed 0.1339 | 0.09233 [0.0347,0.209] | 0.1901 [0.0679,0.409] | 0.1096 [0.0414,0.241] | 0.1104 [0.0531,0.202] | 0.1802 [0.074,0.395] | 0.1222 [0.0594,0.215] |

Simulation cells are median [2.5%,97.5%]; undefined population targets remain finite-sample descriptions. Full quantiles, target flags, parameters/p-values/covariances and every diagnostic horizon are saved in CSV/JSON. EGARCH omega uses arch's Gaussian-centering convention; equivalent Student-centered intercepts and SEs are in models.json. Derived IGARCH beta does not add a free parameter.

## Weekly: comprehensive comparative table

Training: 751 returns, 2005-05-20 through 2019-10-04. Residual horizon shown: 12. Parameter parentheses are robust SEs. nu='--' denotes Gaussian. Finite-law moment values are decimal return squared; statuses distinguish infinite from missing.

| Quantity / criterion | GARCH | IGARCH | GJR | EGARCH | GARCH-t | IGARCH-t | GJR-t | EGARCH-t |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| mu | 0.004371 (0.00131) | 0.0043617 (0.00131) | 0.0034665 (0.00133) | 0.0033986 (0.00132) | 0.005049 (0.00126) | 0.0050922 (0.00126) | 0.0041631 (0.0013) | 0.0040816 (0.00105) |
| omega | 1.9238e-05 (1.34e-05) | 9.7281e-06 (6.42e-06) | 2.243e-05 (1.55e-05) | -0.093421 (0.0928) | 2.9478e-05 (1.44e-05) | 1.6308e-05 (8.39e-06) | 3.6332e-05 (1.75e-05) | -0.18492 (0.092) |
| alpha[1] | 0.064374 (0.0206) | 0.069887 (0.0226) | 0.020098 (0.0144) | 0.10682 (0.0576) | 0.075876 (0.0189) | 0.086943 (0.0201) | 0.01164 (0.0158) | 0.14667 (0.0402) |
| gamma[1] | -- | -- | 0.072235 (0.0371) | -0.074156 (0.0318) | -- | -- | 0.11528 (0.0409) | -0.1093 (0.0329) |
| beta[1] | 0.92599 (0.0248) | 0.93011 (0.0226) | 0.92981 (0.0238) | 0.9852 (0.0144) | 0.90874 (0.0216) | 0.91306 (0.0201) | 0.90766 (0.0231) | 0.97123 (0.0142) |
| nu | -- | -- | -- | -- | 8.7981 (2.6) | 7.9782 (2.32) | 8.4243 (2.39) | 8.2881 (2.32) |
| Log likelihood | 1355.1789 | 1354.4079 | 1359.4211 | 1358.2803 | 1364.5423 | 1363.5414 | 1370.6494 | 1370.6013 |
| 1. AIC | -2702.3578 | -2702.8157 | -2708.8422 | -2706.5605 | -2719.0845 | -2719.0828 | -2729.2988 | -2729.2027 |
| 2. BIC | -2683.8722 | -2688.9515 | -2685.7352 | -2683.4535 | -2695.9775 | -2700.5972 | -2701.5704 | -2701.4742 |
| Persistence (model-specific) | 0.990368 | 1.000000 | 0.986030 | 0.985200 | 0.984617 | 1.000000 | 0.976944 | 0.971226 |
| Strict stationarity | True | True | True | True | True | True | True | True |
| Covariance stationarity | True | False | True | True | True | False | True | False |
| Finite fourth moment | True | False | True | True | True | False | True | False |
| Unconditional variance | 0.00199727 | -- | 0.00160564 | 0.00215175 | 0.00191626 | -- | 0.00157582 | -- |
| Variance status | finite | infinite | finite | finite | finite | infinite | finite | infinite |
| Unconditional Pearson kurtosis | 5.2846 | -- | 4.7533 | 4.3411 | 10.982 | -- | 13.24 | -- |
| Kurtosis status | finite | undefined_infinite_variance | finite | finite | finite | undefined_infinite_variance | finite | undefined_infinite_variance |
| 3. LB z p | 0.1279 | 0.146 | 0.09036 | 0.09781 | 0.1259 | 0.1521 | 0.0597 | 0.06603 |
| 3. LB squared z p | 0.06497 | 0.1284 | 0.04108 | 0.0007396 | 0.06548 | 0.1432 | 0.0181 | 0.0009391 |
| 3. LB absolute z p | 0.2958 | 0.3659 | 0.1873 | 0.1033 | 0.2931 | 0.3833 | 0.1136 | 0.06416 |
| 3. ARCH-LM p | 0.05884 | 0.1119 | 0.03157 | 0.0005845 | 0.06096 | 0.1326 | 0.01357 | 0.0005979 |
| 3. Engle-Ng joint p | 0.08763 | 0.08785 | 0.2779 | 0.4889 | 0.1123 | 0.1152 | 0.5785 | 0.7734 |
| 3. Fitted-law PIT KS distance | 0.03251 | 0.0345 | 0.03736 | 0.03917 | 0.02681 | 0.02906 | 0.02524 | 0.02962 |
| 4. NIC weighted MSE | 6.0323e-07 | 6.7852e-07 | 5.8966e-07 | 4.3247e-07 | 6.2693e-07 | 7.663e-07 | 6.7532e-07 | 4.6147e-07 |
| 4. NIC unweighted MSE | 4.608e-06 | 6.0678e-06 | 5.7492e-06 | 3.5928e-06 | 5.2833e-06 | 7.9295e-06 | 8.4245e-06 | 5.2387e-06 |
| 5. Model leverage response | False | False | True | True | False | False | True | True |
| Converged | True | True | True | True | True | True | True | True |
| 5. max_abs_return_acf; observed 0.09715 | 0.07871 [0.0451,0.138] | 0.08665 [0.0461,0.147] | 0.07716 [0.0468,0.135] | 0.07752 [0.0468,0.135] | 0.08225 [0.0472,0.149] | 0.09391 [0.0494,0.175] | 0.08183 [0.0469,0.149] | 0.08174 [0.0495,0.144] |
| 5. abs_return_acf_1; observed 0.1792 | 0.1217 [0.0184,0.286] | 0.1861 [0.0491,0.418] | 0.112 [0.00892,0.276] | 0.124 [0.0188,0.272] | 0.1386 [0.0284,0.304] | 0.2221 [0.0666,0.435] | 0.1346 [0.0195,0.315] | 0.1425 [0.0322,0.276] |
| 5. sample_pearson_kurtosis; observed 6.006 | 3.585 [2.88,5.6] | 4.128 [3.01,9.46] | 3.58 [2.9,6.01] | 3.795 [3.01,5.76] | 4.944 [3.54,10.5] | 6.152 [3.87,17.4] | 5.286 [3.66,14.1] | 5.484 [3.9,11.3] |
| 5. leverage_correlation_1; observed -0.1271 | -0.004081 [-0.103,0.0904] | -0.001337 [-0.117,0.102] | -0.0337 [-0.134,0.0591] | -0.04643 [-0.154,0.0437] | -0.00457 [-0.117,0.0945] | -0.003155 [-0.127,0.113] | -0.04643 [-0.153,0.0544] | -0.05879 [-0.164,0.0391] |
| 5. abs_return_acf_horizon; observed 0.214 | 0.09815 [-0.0114,0.255] | 0.1639 [0.0206,0.4] | 0.08427 [-0.0223,0.238] | 0.09852 [-0.00265,0.227] | 0.09902 [-0.0113,0.263] | 0.1875 [0.0305,0.405] | 0.0876 [-0.0223,0.255] | 0.08962 [-0.00995,0.209] |

Simulation cells are median [2.5%,97.5%]; undefined population targets remain finite-sample descriptions. Full quantiles, target flags, parameters/p-values/covariances and every diagnostic horizon are saved in CSV/JSON. EGARCH omega uses arch's Gaussian-centering convention; equivalent Student-centered intercepts and SEs are in models.json. Derived IGARCH beta does not add a free parameter.

Weekly Student likelihood nesting: `{"IGARCH_t_minus_GARCH_t": -1.0008552474855605, "tolerance": 2.0939405493513313e-05, "GARCH_t_minus_GJR_t": -6.107133188470925}`.

## References

- [arch standardized Student distribution and likelihood](https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.StudentsT.html)
- [arch distribution source and bounds](https://arch.readthedocs.io/en/stable/_modules/arch/univariate/distribution.html)
- [Malmsten (2004), chapter 1, moment structure of EGARCH](https://ex.hhs.se/dissertations/221229-FULLTEXT01.pdf)
- [statsmodels Bartlett HAC convention](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html)

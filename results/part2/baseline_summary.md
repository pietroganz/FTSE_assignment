# Part II: baseline GARCH(1,1)

Training-only Gaussian QML with a constant conditional mean and robust Bollerslev-Wooldridge covariance. All reported dimensional quantities, log-likelihoods and information criteria use decimal returns. No holdout returns enter estimation or diagnostics.

r_t = mu + epsilon_t; epsilon_t = sqrt(h_t) z_t; h_t = omega + alpha epsilon_(t-1)^2 + beta h_(t-1). For weekly observations substitute the course's r(t,t+k).

## Daily

Training: 2005-05-12 to 2019-10-09 (3,685 returns). Holdout reserved: 1,843 returns, 2019-10-10 to 2026-12-18.

| Parameter | Estimate | Robust SE | Wald z | Approx. two-sided p |
| --- | ---: | ---: | ---: | ---: |
| mu | 0.001102622 | 0.000270594448 | 4.07481 | 4.60512e-05 |
| omega | 1.67657488e-06 | 8.40234694e-07 | 1.99536 | 0.0460031 |
| alpha[1] | 0.0356922262 | 0.00881737596 | 4.04794 | 5.167e-05 |
| beta[1] | 0.960106892 | 0.00981089686 | 97.86128 | <1e-300 |

Log-likelihood: 9584.290689; AIC: -19160.581378; BIC: -19135.733274 (4 estimated parameters).
Persistence alpha+beta: 0.995799118; positivity satisfied: True; covariance-stationarity satisfied: True.
Unconditional variance: 0.0003991007044; unconditional standard deviation: 0.019977505 per daily observation.
Optimizer: SLSQP; success=True; status=0; Optimization terminated successfully (16 iterations).
Numerical issues: A normal-tail p-value underflows to zero; its finite natural log is saved in parameters.csv.; Persistence exceeds 0.99; the unconditional variance is sensitive to small parameter changes.

| Preliminary test | Series | Lags | Statistic | Approx. p |
| --- | --- | ---: | ---: | ---: |
| Ljung-Box | z_t | 5 | 10.387044 | 0.0649825 |
| Ljung-Box | z_t | 10 | 13.857604 | 0.179586 |
| Ljung-Box | z_t | 20 | 28.614446 | 0.0956333 |
| Ljung-Box | z_t_squared | 5 | 1.633768 | 0.897136 |
| Ljung-Box | z_t_squared | 10 | 2.165432 | 0.994908 |
| Ljung-Box | z_t_squared | 20 | 7.478452 | 0.994794 |
| Ljung-Box | abs_z_t | 5 | 13.223552 | 0.0213715 |
| Ljung-Box | abs_z_t | 10 | 14.407414 | 0.155206 |
| Ljung-Box | abs_z_t | 20 | 24.528837 | 0.220054 |
| ARCH-LM | z_t | 5 | 1.618473 | 0.899006 |
| ARCH-LM | z_t | 10 | 2.143067 | 0.995121 |
| ARCH-LM | z_t | 20 | 7.501037 | 0.994688 |

## Weekly

Training: 2005-05-20 to 2019-10-04 (751 returns). Holdout reserved: 376 returns, 2019-10-11 to 2026-12-18.

Dates above are calendar week-ending labels. The first return interval starts at the close on 2005-05-13; the last actual endpoint is 2019-10-04.

| Parameter | Estimate | Robust SE | Wald z | Approx. two-sided p |
| --- | ---: | ---: | ---: | ---: |
| mu | 0.00437097581 | 0.00130900757 | 3.33915 | 0.000840344 |
| omega | 1.92376097e-05 | 1.33580101e-05 | 1.44016 | 0.149823 |
| alpha[1] | 0.0643739404 | 0.0205921432 | 3.12614 | 0.00177117 |
| beta[1] | 0.925994087 | 0.0247918127 | 37.35080 | 2.46056e-305 |

Log-likelihood: 1355.178913; AIC: -2702.357826; BIC: -2683.872203 (4 estimated parameters).
Persistence alpha+beta: 0.990368027; positivity satisfied: True; covariance-stationarity satisfied: True.
Unconditional variance: 0.001997265721; unconditional standard deviation: 0.0446907789 per weekly observation.
Optimizer: SLSQP; success=True; status=0; Optimization terminated successfully (17 iterations).
Numerical issues: Persistence exceeds 0.99; the unconditional variance is sensitive to small parameter changes.

| Preliminary test | Series | Lags | Statistic | Approx. p |
| --- | --- | ---: | ---: | ---: |
| Ljung-Box | z_t | 4 | 7.086783 | 0.131373 |
| Ljung-Box | z_t | 8 | 10.136938 | 0.255546 |
| Ljung-Box | z_t | 12 | 17.615333 | 0.127879 |
| Ljung-Box | z_t_squared | 4 | 0.775694 | 0.941677 |
| Ljung-Box | z_t_squared | 8 | 12.829070 | 0.117868 |
| Ljung-Box | z_t_squared | 12 | 20.113260 | 0.0649736 |
| Ljung-Box | abs_z_t | 4 | 1.579037 | 0.812555 |
| Ljung-Box | abs_z_t | 8 | 7.839452 | 0.449308 |
| Ljung-Box | abs_z_t | 12 | 14.076718 | 0.295836 |
| ARCH-LM | z_t | 4 | 0.728965 | 0.947709 |
| ARCH-LM | z_t | 8 | 12.694709 | 0.122794 |
| ARCH-LM | z_t | 12 | 20.461682 | 0.0588412 |

## Interpretation and limitations

Bollerslev-Wooldridge sandwich standard errors use numerical derivatives and regularity/moment conditions. Normal Wald statistics test each parameter=0; zero is a boundary for variance parameters, so those two-sided p-values are descriptive approximations, not boundary-corrected tests. Robust covariance does not repair an incorrect conditional mean/variance or guarantee valid inference under arbitrary heavy tails or dependence.

Ljung-Box tests zero autocorrelations through the stated lag in z_t, z_t^2 or |z_t|; ARCH-LM regresses z_t^2 on an intercept and its own lags. Reported chi-square p-values use lag degrees of freedom (model_df=0 and ddof=0); they are conventional screening approximations, without a correction for estimating the GARCH filter. Subtracting the GARCH parameter count is not a general calibration. Standard references rely on suitable weak dependence and finite moments; tests on squares can require fourth and higher moments. Heavy tails, remaining conditional heteroskedasticity and parameter estimation can distort size. These tests are not made robust by the parameter sandwich covariance. No bootstrap or multiplicity correction is applied; lag horizons are fixed before estimation. Nonrejection does not establish independence, the martingale-difference property, normality or model adequacy. ACF bands are pointwise iid reference bands only.

Gaussian density is a working quasi-likelihood; a normal Q–Q plot examines the stronger Gaussian-innovation assumption, which QML does not require for consistency under appropriate conditions. The Q–Q reference is N(0,1), without refitting a normal distribution to the standardized residuals.

Positivity requires omega>0, alpha>=0, beta>=0; finite unconditional variance also requires alpha+beta<1 with E[z_t^2|past]=1. These are point-estimate checks, not confidence statements or tests of stationarity in the data. The library constrains alpha+beta<=1; strict covariance stationarity is checked separately. The two frequencies use their own floor(2*n/3) cutoffs, hence slightly different ending dates. ICs across frequencies are not directly comparable.

Initialization: the fixed backcast is the weighted mean of the first min(75,n) squared training returns centered by the training sample mean, weights proportional to 0.94^j. Both presample squared innovation and variance equal this backcast, so h_1=omega+(alpha+beta)*backcast. Later values use the fitted mean and observed lagged innovations. This is an in-sample fitted filter with estimated parameters and initialization, not an out-of-sample forecast or a real-time volatility estimate. The independent unbounded recursion must agree with arch; the script stops if its variance safeguards materially alter that recursion.

Internal units: y=100*r; mu=mu_y/100, omega=omega_y/10000, h=h_y/10000, sigma=sigma_y/100; alpha, beta and standardized residuals are unchanged. Covariance is transformed by the corresponding diagonal Jacobian. log L_r=log L_y+n*log(100); AIC_r=AIC_y-2*n*log(100), and likewise for BIC. No annualization is applied. Convergence is local numerical evidence, not proof of a global optimum. No alternative specification or final model is selected.

## Library documentation

- [arch_fit](https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html)
- [arch_initialization](https://arch.readthedocs.io/en/stable/_modules/arch/univariate/volatility.html)
- [ljung_box](https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.acorr_ljungbox.html)
- [arch_lm](https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.het_arch.html)

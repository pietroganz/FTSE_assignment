# Part II: final weekly recommendation after the AR(1) check

Recommend **AR(1)-GJR-GARCH(1,1) with standardized Student-t innovations for weekly returns**, pending review. Retain the **constant-mean GJR-t for daily returns**, as requested. The weekly AR term addresses the specific mean-dependence deficiency with one extra parameter; it does not eliminate remaining variance/distributional deficiencies. No further candidate or Part III analysis is introduced.

Both weekly models use **751 training returns, 2005-05-20 to 2019-10-04**, and the same 750 original NIC pairs. No holdout observation was accessed. The [generated comparative table](comparison.md) reports all five criteria, robust parameter SEs and simulation ranges; detailed CSV/JSON outputs preserve every diagnostic horizon and bin width.

## AR estimate and economic interpretation

The model is `r_t=c+phi*r_(t-1)+epsilon_t`, with the existing signed-shock GJR variance equation and unit-variance t innovations. Estimated **phi=-0.112726**, robust **SE=0.036502**, Wald **z=-3.08824**, conventional two-sided **p=0.002013**. This indicates short-run reversal in weekly returns, alongside persistent conditional volatility. It is not a causal explanation for the reversal.

The intercept is **c=0.00493317 (SE 0.00133180)**. It differs from the long-run mean **c/(1-phi)=0.00443341 (delta-method SE 0.00117208)**; the SE includes the intercept/AR covariance. Other parameters, all in decimal units where dimensional, are omega=3.62362e-5, alpha=0.0153068, gamma=0.108788, beta=0.906299 and nu=8.15343. Gamma remains positive (robust p=0.00529), supporting predictive innovation-sign asymmetry after allowing for the mean dynamics.

## The five criteria

| Criterion / key diagnostic | Constant-mean GJR-t | AR(1)-GJR-t |
| --- | ---: | ---: |
| 1. AIC | -2729.2988 | **-2736.6513** |
| 2. BIC | -2701.5704 | **-2704.3015** |
| 3. Standardized-residual ACF(1) | -0.082208 | 0.021081 |
| 3. Preliminary residual HAC p | 0.0157 | 0.5372 |
| 3. LB standardized residual p, lag 12 | 0.0597 | 0.2356 |
| 3. ARCH-LM statistic / p, lag 12 | 25.2755 / 0.0136 | 24.0770 / 0.0199 |
| 3. Fitted-t PIT KS distance | 0.02524 | 0.02787 |
| 4. Original NIC weighted MSE | **6.7532e-7** | 6.8367e-7 |
| 4. Original NIC unweighted MSE | **8.4245e-6** | 8.6161e-6 |
| 4. Mean-adjusted second-moment weighted MSE | **6.7533e-7** | 7.4007e-7 |
| 5. Simulated median return ACF(1) | -0.00130 | -0.11311 |

**Information criteria and mean diagnostics favor AR.** Log likelihood increases from 1370.6494 to 1375.3257. AIC falls by **7.3525** and BIC by **2.7311**, after counting seven rather than six free parameters. Residual lag-one dependence is greatly reduced, and standardized-residual Ljung-Box p-values rise at all predefined horizons 4/8/12 (AR values 0.5855/0.5494/0.2356). These preliminary screens do not establish residual independence.

**Remaining ARCH is only slightly reduced.** At lag 12 the LM statistic falls, but its p=0.0199 and squared-residual LB p=0.0219 still flag variance dependence. There is no uniform improvement across horizons: lag-8 ARCH results are essentially unchanged. Joint Engle-Ng p changes from 0.5785 to 0.3457, with neither suggesting a joint sign/size rejection at conventional levels. These are uncalibrated fitted-filter diagnostics, not grounds for mechanical p-value ranking.

**Distributional and NIC fit do not improve uniformly.** Fitted t degrees of freedom remain similar (8.4243 versus 8.1534), with broadly similar Q-Q plots and persistent left-tail departures. The AR model has slightly worse PIT KS/CvM distances; 1% left/right tail counts are 8/5 versus 8/6, against 7.51 each expected. No ordinary fitted-parameter KS/CvM p-value is claimed. Jarque-Bera references in the detailed output test normality, not adequacy of the fitted t law.

At the primary NIC width 0.02 the AR model's variance-only weighted distance worsens about **1.24%**; unweighted distance also worsens. The finer width 0.01 slightly favors AR on the original loss, whereas width 0.03 favors the constant mean. With the proper time-varying mean correction, the AR second-moment distance is worse at every width. This is a material cost of the recommendation, rather than evidence that adding AR improved the variance equation.

**Stylized-fact replication supports the specific AR addition.** Observed weekly ACF(1)=-0.09612 lies inside the AR model's simulated 95% reference range [-0.19521,-0.02322], versus outside the constant-mean range [-0.08539,0.09009]. Both models broadly encompass the observed variance, absolute/squared-return clustering, sample kurtosis and leverage correlation. AR simulated sample-kurtosis median is 5.2414 with range [3.6500,13.9273], versus observed 6.0061; this is a sample-statistic reference, not an exact population kurtosis estimate. Population linear autocorrelation under the stable AR model is phi at lag one. Mean reversal and GJR variance persistence are separate dynamics and should not be added together.

## Stationarity, moments and comparable initialization

At the fitted Student law, positivity holds, `E log A(Z)=-0.0339563<0` for `A=beta+(alpha+gamma*I(Z<0))*Z^2`, and `|phi|=0.112726<1`. Both the innovation process and its causal AR return filter are strictly stationary under the maintained assumptions. GJR persistence is **alpha+beta+gamma/2=0.975999**. Innovation unconditional variance is **0.00150980**; return variance is **0.00152923**, after dividing by **1-phi^2**. These two variances must not be confused.

Nu exceeds four and the Student-specific fourth-moment coefficient is **0.982459<1**. The stable AR filter preserves a finite fourth moment: Minkowski's inequality bounds the fourth-moment norm by the innovation norm times `1/(1-|phi|)`. Conversely, innovations are a finite difference of returns, giving the reverse moment-existence implication. Innovation Pearson kurtosis is 12.0169, which is **not** the AR return kurtosis; no iid-innovation AR kurtosis formula is used for dependent, asymmetric GJR errors. Exact AR return kurtosis is not calculated. These are point-estimate moment checks, sensitive to parameter uncertainty, not proven Safran moments.

To retain all 751 observations, the likelihood conditions on a fixed **presample return r_0=0** and the same saved training variance backcast. The return lag is supplied to `arch.ARX` as a target-aligned predetermined regressor, avoiding the library's automatic first-row deletion; there is no extra external predictor. No zero is inserted into the datasets. Setting phi=0 recovers the saved constant-mean variance paths and likelihood to numerical tolerance, so AIC/BIC use identical observations/units. This is an initialized conditional likelihood, not a full stationary initial-density likelihood; alternative presample return assumptions were not fitted.

Student estimation retains the previous ML/pseudo-ML distinction and robust sandwich covariance, with nu jointly estimated and no invalid nu=0 Wald test. Residual tests, NIC bars and Monte Carlo ranges retain their earlier estimation/dependence/heavy-tail limitations. Robust parameter SEs do not calibrate those screens or repair Student density misspecification.

NIC points/bins remain centered by the original baseline Gaussian mean. The original variance-only distance is retained for comparability; the additional like-for-like conditional second-moment target is **h_t+(m_t-mu_reference)^2**, averaged over each unchanged bin. A constant shift based on the unconditional AR mean would be incorrect. The fixed-state NIC uses hypothetical innovations and is distinct from both varying-state targets.

All four starts converged without captured warnings. Simulations retain 500 joint AR/GJR paths with 3000 warmup updates, the same frequency seed/common-uniform convention and finite reference initial variance. No innovations are truncated or paths discarded. Previous outputs and the daily selection are preserved. Tests, export checks and rendering records accompany the results. The student subsequently authorized publication of this work, as recorded in the cumulative logs. Publication does not establish independent verification or authorize Part III; the weekly specification remains a recommendation pending review.

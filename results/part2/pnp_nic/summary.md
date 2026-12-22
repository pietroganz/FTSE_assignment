# Part II: fixed-state partially nonparametric news impact curves

Exactly two main figures are produced, one per frequency, with PNG companions. The only continuous curve in each is the unchanged selected-model NIC. PNP points are black, isolated, and evaluated at 0 and +/-1,2,3,4 innovation sample SDs. Open points flag local n<20; these points have no displayed bar.

## Estimation and comparison

Use selected-model innovations: daily epsilon=r-mu_hat; weekly epsilon=r-c_hat-phi_hat*r_lag. Let s be their training sample SD (ddof=1), u=epsilon/s and q=h/s^2. Estimate q_t=f(u_(t-1))+beta*q_(t-1) by conditional Gaussian QML on n-1 training pairs. f is a continuous piecewise-linear spline with unrestricted node values at -4,...,4 and separate outward tail slopes where observed. This is the recursive linear-spline PNP construction of Engle-Ng, with sample SD for the unknown innovation scale. All pairs, including shocks outside +/-4 SD, enter estimation. No return is clipped. The first saved selected variance initializes the filter. Three deterministic starts check numerical stability; no smoothing penalty or information criterion is used to select a spline/model.

At each requested x, PNP(x)=s^2*f(x/s)+beta_PNP*h*. The selected GJR curve is omega+(alpha+gamma*1{x<0})*x^2+beta_GJR*h*. Both use the SAME h*, retained from the original baseline training-variance median for continuity with earlier NICs. AR dynamics are removed in the weekly innovations; the NIC concerns conditional innovation variance, not the conditional second moment of raw returns. These fixed-state objects differ from E[epsilon_t^2 | epsilon_(t-1)=x] averaged over variance states. Local bin means and bin-averaged selected h_t remain in CSVs for reference only; they are not substituted for the PNP points.

The observed Hessian and Bartlett-HAC covariance of analytic Gaussian-QML scores give pointwise delta-method SEs. Bandwidth=floor(4*(n_pairs/100)^(2/9)). The NIC derivative holds h* fixed; it must not propagate h* through the recursion. Unlagged Bollerslev-Wooldridge and half/double HAC bandwidths are saved as sensitivities. A coarser five-node PNP (-4,-2,0,2,4 SD) is also evaluated at the same nine shocks, without an additional figure. This is reference-estimation sensitivity, not a new GARCH candidate. Local support counts are recalculated for widths .75/1/1.25 SD.

## Daily

Training: 2005-05-12 to 2019-10-09; 3685 returns, 3684 pairs. s=0.0202819175; h*=0.0003069354. PNP beta=0.962094; HAC bandwidth=8. All three starts converged: True. Constraints interior: True; Hessian condition=2.44e+06. Bars shown at 7/9 points.

| Shock / s | Local n | PNP variance | Robust HAC SE | Selected-model variance | Bar shown |
|---:|---:|---:|---:|---:|:---:|
| -4 | 12 | 0.00037969 | 0.00014497 | 0.00093151 | False |
| -3 | 40 | 0.00037933 | 0.00007260 | 0.00065126 | True |
| -2 | 146 | 0.00043494 | 0.00003685 | 0.00045108 | True |
| -1 | 703 | 0.00032546 | 0.00000696 | 0.00033098 | True |
| 0 | 1861 | 0.00029778 | 0.00000364 | 0.00029094 | True |
| 1 | 710 | 0.00028400 | 0.00000846 | 0.00029840 | True |
| 2 | 154 | 0.00028773 | 0.00002345 | 0.00032078 | True |
| 3 | 39 | 0.00039885 | 0.00006153 | 0.00035807 | True |
| 4 | 8 | 0.00080098 | 0.00024702 | 0.00041029 | False |

At zero news, PNP/model variance ratio=1.024. The following paired contrasts are descriptive and have no formal asymmetry-test p-values:

- At +/-1 SD: PNP negative-minus-positive=0.00004146; selected model=0.00003258; local counts 703/710.
- At +/-2 SD: PNP negative-minus-positive=0.00014721; selected model=0.00013031; local counts 146/154.
- At +/-3 SD: PNP negative-minus-positive=-0.00001952; selected model=0.00029319; local counts 40/39.
- At +/-4 SD: PNP negative-minus-positive=-0.00042129; selected model=0.00052123; local counts 12/8.

Central three-point second difference (PNP/model)=0.00001391/0.00004749 in variance units per one-SD grid step squared. Maximum absolute five-node versus nine-node PNP change=0.00024234. A linear spline has piecewise constant slopes; these are discrete curvature comparisons, not spline second derivatives.

## Weekly

Training: 2005-05-20 to 2019-10-04; 751 returns, 750 pairs. s=0.0439840488; h*=0.0013588316. PNP beta=0.936542; HAC bandwidth=6. All three starts converged: True. Constraints interior: True; Hessian condition=1.104e+06. Bars shown at 5/9 points.

| Shock / s | Local n | PNP variance | Robust HAC SE | Selected-model variance | Bar shown |
|---:|---:|---:|---:|---:|:---:|
| -4 | 4 | 0.00386958 | 0.00205136 | 0.00510890 | False |
| -3 | 8 | 0.00223449 | 0.00114203 | 0.00342840 | False |
| -2 | 35 | 0.00196531 | 0.00026626 | 0.00222803 | True |
| -1 | 152 | 0.00148926 | 0.00007298 | 0.00150782 | True |
| 0 | 350 | 0.00134278 | 0.00004677 | 0.00126774 | True |
| 1 | 169 | 0.00109849 | 0.00011044 | 0.00129736 | True |
| 2 | 21 | 0.00152372 | 0.00033213 | 0.00138619 | True |
| 3 | 9 | 0.00219754 | 0.00188428 | 0.00153426 | False |
| 4 | 1 | 0.00494387 | 0.00934210 | 0.00174154 | False |

At zero news, PNP/model variance ratio=1.059. The following paired contrasts are descriptive and have no formal asymmetry-test p-values:

- At +/-1 SD: PNP negative-minus-positive=0.00039077; selected model=0.00021046; local counts 152/169.
- At +/-2 SD: PNP negative-minus-positive=0.00044159; selected model=0.00084184; local counts 35/21.
- At +/-3 SD: PNP negative-minus-positive=0.00003696; selected model=0.00189414; local counts 8/9.
- At +/-4 SD: PNP negative-minus-positive=-0.00107430; selected model=0.00336736; local counts 4/1.

Central three-point second difference (PNP/model)=-0.00009782/0.00026969 in variance units per one-SD grid step squared. Maximum absolute five-node versus nine-node PNP change=0.00105410. A linear spline has piecewise constant slopes; these are discrete curvature comparisons, not spline second derivatives.

## Interpretation

Daily: the zero-news PNP variance is about 2.4% above the selected model; the central magnitude is close. The PNP minimum among the nine points is at +1 SD, and central discrete curvature is flatter than the two GJR half-parabolas. Negative-minus-positive impacts at 1 and 2 SD agree in sign and broadly in magnitude with GJR. At -3 SD the selected curve is 0.000272 above the PNP point, exceeding its displayed conditional +/-2 SE range; this is a local descriptive discrepancy, not a calibrated model rejection. At +/-4 SD the direction reverses, with only 12/8 local observations and appreciable knot sensitivity. Weekly: the zero-news PNP variance is about 5.9% above the selected model. The PNP minimum is again at +1 SD, with a negative central second difference, unlike the selected model's convex shape. At +/-1 and +/-2 SD the PNP negative-minus-positive contrast remains positive, but its magnitudes differ from the selected curve. Outer positive points rise more sharply, yet local counts at +/-3 SD are 8/9 and at +/-4 SD only 4/1. Those tails cannot establish a reliable asymmetry reversal. Weekly knot sensitivity changes +2 SD by about 0.000404 and +4 SD by about 0.001054; the tail shape is weakly identified. Consequently the curves support the asymmetric benchmark as a useful broad description, with local shape departures and weak tail identification; they do not establish its full adequacy or justify a further candidate search.

## Assumptions and limitations

The fixed-knot PNP is a finite-dimensional conditional Gaussian-QML reference, not a nonparametrically consistent estimator without further sieve arguments. Gaussian QML does not require Gaussian innovations, but needs a correct variance approximation, identification and suitable normalized-score moments/dependence. HAC allows score serial dependence, not arbitrary dependence or infinite score variance. All bars condition on the selected estimated mean, innovation sample SD, reference variance, initial variance and fixed knots; no first-stage uncertainty, spline bias, bootstrap, simultaneous coverage or post-selection correction is included. Daily selected GJR-t has infinite unconditional fourth return moment; a finite innovation fourth moment does not prove PNP score regularity. Squared-return bin averages/SEs are especially vulnerable. Weekly tails are sparse. Counts >=20 are a display heuristic, not evidence that asymptotic inference is valid. The recursive reference is constrained positive on its observed training path and displayed fixed-state nodes only; its news component can be negative, so positivity at all unobserved states and stationarity are NOT guaranteed. It is not a forecast model or an additional candidate. Stable beta alone does not establish PNP stationarity. Asymmetry is predictive and descriptive; these plots do not identify causal leverage.

Raw squared-return bin means mix variance states, have smoothing/binning bias, and their conventional SD/sqrt(n) SEs ignore dependence. PNP HAC bars instead use conditional likelihood scores but still need regularity. A width-based count does not measure all information in a global recursive fit. Positivity is enforced only on the fitted path and requested fixed-state nodes; inference is reported only when those constraints and beta bounds are numerically interior and the observed Hessian is positive definite with condition number below 1e8. These checks do not prove asymptotic validity. Full conditional covariance estimates are exported even for sparse points, for audit; their bars are deliberately omitted from the figures.

## Sources

- [Engle and Ng (1993), section III, PNP recursive linear spline](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x)
- [Cavaliere lecture, slides 30 and 41, graphical presentation only](https://drive.google.com/file/d/1ZZ1spmeoI7KWznHfz5flwD4Q1lMjnuBM/view)
- [Bartlett HAC bandwidth convention](https://www.statsmodels.org/stable/generated/statsmodels.stats.sandwich_covariance.cov_hac.html)

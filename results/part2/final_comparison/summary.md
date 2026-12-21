# Part II: final recommendations within the prescribed candidate set

Recommend a **constant-mean GJR-GARCH(1,1) with standardized Student-t innovations at both frequencies**, subject to student review. The daily decision deliberately trades some likelihood fit for a finite unconditional variance. The weekly decision has stronger agreement across information criteria, but the constant-mean assumption remains questionable. These are final recommendations within this bounded comparison, not claims that all specification deficiencies have disappeared.

Daily training is **3,685 returns, 2005-05-12 to 2019-10-09**; weekly training is **751 returns, 2005-05-20 to 2019-10-04**. Only saved training artifacts were opened. Eight Gaussian fits were reused without re-estimation; exactly the six requested Student-t specifications were added. Holdout observations were unused. Full comparative tables, robust parameter SEs, methods and limitations are in [numerical_report.md](numerical_report.md); each frequency's `model_comparison.csv` combines all five criteria.

| Recommended model | Daily GJR-t | Weekly GJR-t |
| --- | ---: | ---: |
| Constant mean mu (robust SE) | 0.000743858 (0.000235819) | 0.00416310 (0.00129742) |
| Variance intercept omega (robust SE) | 2.96488e-6 (1.23285e-6) | 3.63317e-5 (1.74761e-5) |
| Alpha (robust SE) | 0.0181331 (0.00662496) | 0.0116401 (0.0157878) |
| Gamma (robust SE) | 0.0791932 (0.0215776) | 0.115283 (0.0408976) |
| Beta (robust SE) | 0.938229 (0.0133034) | 0.907663 (0.0231046) |
| nu (robust SE) | 5.53036 (0.494611) | 8.42429 (2.38954) |
| Persistence alpha+beta+gamma/2 | 0.995958 | 0.976944 |
| Log likelihood | 9715.5382 | 1370.6494 |
| AIC / BIC | -19419.0765 / -19381.8043 | -2729.2988 / -2701.5704 |
| Unconditional variance under fitted law | 0.000733591 | 0.00157582 |
| Unconditional Pearson kurtosis | Infinite | 13.2396 |

## Daily trade-off

**AIC and BIC favor EGARCH-t**, whose AIC/BIC are -19443.8958/-19406.6236, 24.8193 below GJR-t. Both Student candidates improve substantially over the best Gaussian EGARCH (-19229.9834/-19198.9233). GJR-t therefore gives up some conditional-density fit but still improves AIC by 189.09 relative to that Gaussian benchmark.

**Distribution diagnostics favor the t laws.** GJR-t's fitted-law PIT KS distance is 0.0153 versus Gaussian EGARCH's 0.0360; 1% left/right tail counts are 37/40 against 36.85 each expected, versus 53/61 for Gaussian EGARCH. The t Q-Q plots are much closer to their target distribution, without establishing iid innovations. GJR-t's preliminary lag-20 LB z, squared-z and ARCH-LM p-values are 0.0513, 0.8364 and 0.7648; joint Engle-Ng is 0.8239. EGARCH-t retains a marginal linear-residual screen (LB p=0.0410).

**NIC distance favors Gaussian EGARCH**, not either t model: primary weighted MSE is 8.0615e-9, versus EGARCH-t 9.3808e-9 and GJR-t 1.4270e-8. GJR-t is worst among daily candidates on both primary losses; its unweighted MSE is 9.0948e-7 versus Gaussian EGARCH's 2.7428e-7. The Gaussian EGARCH lead survives both alternative widths and the mean-centering correction. This is a material weakness of the recommendation, not an improvement to conceal. Better density fit does not ensure better bin-level conditional second moments; Student pseudo-ML's variance interpretation remains distribution-dependent.

**Moment compatibility breaks the remaining tie in favor of GJR-t.** Its fitted t innovations have a finite fourth moment, but volatility dynamics make the unconditional fourth moment infinite: the fourth-moment coefficient is 1.02252>1. Variance remains finite because persistence is below one. This can accommodate persistent clustering, strong leverage responses and heavy tails without sacrificing finite return variance. Simulated sample kurtosis includes the observed 7.7395, but cannot estimate a finite population kurtosis that does not exist. Infinite fourth moments also limit covariance-based squared-return diagnostics.

Both fitted EGARCH-t tail slopes are positive, so their required exponential moments diverge. In the stationary generative model they have **infinite unconditional variance and even infinite absolute first return moment**, although their conditional distributions have finite variance almost surely. Log-variance stationarity and attractive finite simulations do not resolve that incompatibility with a finite-variance interpretation of return autocorrelations and volatility. EGARCH-t remains a strong conditional-density competitor; it is not rejected merely for having a lower diagnostic p-value. Gaussian EGARCH remains a useful finite-moment/NIC benchmark.

## Weekly trade-off and conditional mean

**GJR-t narrowly wins both AIC and BIC** over EGARCH-t by only 0.0961, effectively a tie in fit. It improves AIC by 20.4566 relative to Gaussian GJR. IGARCH-t is a close parsimonious BIC competitor (-2700.5972, only 0.9732 above GJR-t), with exact unit persistence and infinite unconditional variance. The Student likelihood-nesting check passes: restricted IGARCH-t is 1.000855 below unrestricted GARCH-t.

GJR-t supplies a finite-variance asymmetric interpretation; its gamma has conventional robust p=0.00482, versus Gaussian GJR's borderline p=0.0518. Fitted-law tail counts are 8/6 against 7.51 each expected. Its simulations encompass training variance, clustering, sample kurtosis and negative leverage correlation; unlike symmetric GARCH-t, they accommodate the observed leverage correlation -0.1271. Finite fourth moments hold at the point estimate (coefficient 0.98500<1), but the implied kurtosis is high and parameter uncertainty can change these moment conclusions.

The deficiencies are material. GJR-t's lag-12 squared-residual LB/ARCH-LM p-values are **0.0181/0.0136**; t innovations improve tail fit without removing remaining ARCH. EGARCH-t is worse on these screens (0.000939/0.000598) and has infinite unconditional variance. Gaussian EGARCH again wins NIC weighted/unweighted distances; GJR-t's weighted loss 6.7532e-7 exceeds Gaussian EGARCH's 4.3247e-7 and Gaussian GJR's 5.8966e-7. Its unweighted loss 8.4245e-6 is the worst among weekly candidates. The recommendation balances those losses against distribution fit, leverage and finite moments; it uses no composite score or claim that NIC agreement improved.

**There is evidence justifying an AR(1) check, so constant-mean adequacy cannot be certified.** Raw weekly lag-one ACF is -0.096115. The primary Bartlett-HAC moment test gives SE 0.048590, z=-1.9781, p=0.0479; bandwidth sensitivities give p=0.0329-0.0490. GJR-t standardized residual ACF is -0.082208, with preliminary HAC p=0.0157 (0.0165-0.0189 across positive sensitivity bandwidths). The raw-return test is borderline, while the residual pattern reinforces concern; fitted-filter uncertainty and post-selection/multiple-screen effects prevent treating residual p-values as calibrated evidence. No AR model was estimated, as instructed. The weekly GJR-t recommendation is therefore conditional on the required constant-mean scope; an unqualified claim that the final conditional mean is adequate would be unsupported.

## Scope and reproducibility

Compatibility with Part I concerns clustering, persistent volatility, leverage-type predictive asymmetry, heavy tails and approximately weak linear dependence. This branch contains no Part I tail-index/leverage diagnostic report to verify numerically; compatibility is assessed using training-sample versions of those facts, without importing full-sample/holdout evidence. Finite sample kurtosis does not prove a finite population fourth moment, and the weekly mean evidence qualifies the weak-linear-dependence claim.

Student fits are ML under the maintained t law, otherwise pseudo-ML; Gaussian QML robustness does not automatically transfer. Robust SEs do not repair distribution misspecification, nonstandard integrated inference or EGARCH filter problems. Nu=0 is inadmissible, so no zero-null nu p-value is reported. EGARCH estimation retains arch's Gaussian centering constant; equivalent t-centered intercepts and full-covariance SEs are explicitly supplied. All moment statements are point-estimate implications of the fitted law, not verified Safran moments.

All 26 deterministic t-optimizer attempts converged without captured warnings. All simulations retained 500 paths per new fit, with 3000 warmup observations, common seeded uniforms and no innovation truncation/path deletion; undefined population targets are flagged. The 26-test suite passed, likelihoods/recursions and common-bin distances were independently checked, and all eight final PDFs were rendered and visually inspected. The runtime guard blocked original-data opens and previous-result writes; all 122 pre-existing tracked files were unchanged during execution. See [execution_audit.json](execution_audit.json) and [validation.json](validation.json). No broader search, five-largest-loss calculation or Part III work was performed. The student subsequently authorized publication of these outputs, as recorded in the cumulative logs. This does not establish independent verification or approval of the recommended specifications for Part III.

# Part II: parametric-bootstrap residual diagnostics

The four original fitted models are reused as generating nulls. Each replication simulates a complete training-length return path under iid unit-variance Student-t innovations, re-estimates all mean/variance/nu parameters of that same specification and recomputes the diagnostics. Saved original optimizer starts plus the generating parameters are tried; the highest finite converged likelihood is retained. No additional candidate is fitted.

This is a **conditional finite-start bootstrap**: keep each frequency's original saved backcast fixed in simulation and refitting; initialize the first variance with the original library rule. Weekly AR uses r_0=0 and all 751 observations. Daily uses 3685. No warmup or unconditional-variance draw is used. This isolates conditional sampling calibration given the original initialization; it does not include uncertainty in a data-estimated backcast or approximate an unconditional stationary start. EGARCH-t's infinite unconditional variance is therefore neither ignored nor used to initialize simulation.

Estimation retains 100*r, disabled automatic rescaling, robust cov_type, Student nu bounds [2.05,500], SLSQP maxiter 3000/ftol 1e-10, and the original mean/variance equations. Robust parameter covariances are not needed for these diagnostic statistics. The library residual filter is independently reconstructed; a non-finite or materially different unbounded recursion is explicitly a failed replication. No innovation/path is clipped and no failed draw is replaced. Original diagnostic definitions are preserved: LB uses df=lag (model_df=0); Engle-Ng is (n-1)*R^2 from z_t^2 on a constant, negative-news dummy and negative/positive lagged raw-innovation size terms.

For B completed replications with K statistics >= observed, p_boot=(1+K)/(B+1). With 999 replications its resolution is 0.001. The plus-one convention avoids zero p-values but does not make this estimated composite-null bootstrap an exact test. MC SE is the plug-in sqrt(p_boot*(1-p_boot)/B); the interval is an exact binomial Clopper-Pearson tail-probability interval mapped through the plus-one formula. It describes simulation uncertainty conditional on fitted parameters, not parameter uncertainty in the true null. No multiplicity correction is made. Reject strictly when p<0.05; an interval crossing 0.05 flags Monte Carlo-sensitive decisions.

Failed draws remain in the denominator of worst-case p bounds: [(K+1)/(B+1),(K+F+1)/(B+1)]. With failures the primary point p is missing, the successful-only estimate is separately labeled in CSV, and the MC interval envelopes complete-B binomial intervals for every possible missing exceedance count from 0 to F. MC SE is the largest plug-in SE over the failure p bounds. Thus neither failures nor their outcome dependence are silently ignored.

| Frequency | Model | Diagnostic | Lag | Conventional p | Bootstrap p | MC SE | 95% MC interval | 5% decision |
|---|---|---|---:|---:|---:|---:|---|---|
| daily | GJR-t | LB(z) | 5 | 0.1178 | [0.126,0.127] (failures) | 0.0105 | [0.106, 0.149] | NR -> NR |
| daily | GJR-t | LB(z) | 10 | 0.2022 | [0.207,0.208] (failures) | 0.0128 | [0.182, 0.234] | NR -> NR |
| daily | GJR-t | LB(z) | 20 | 0.0513 | [0.046,0.047] (failures) | 0.0067 | [0.034, 0.062] | **NR -> R** (MC-sensitive) |
| daily | GJR-t | LB(z^2) | 5 | 0.8004 | [0.655,0.656] (failures) | 0.0150 | [0.625, 0.685] | NR -> NR |
| daily | GJR-t | LB(z^2) | 10 | 0.8835 | [0.722,0.723] (failures) | 0.0142 | [0.693, 0.751] | NR -> NR |
| daily | GJR-t | LB(z^2) | 20 | 0.8364 | [0.662,0.663] (failures) | 0.0150 | [0.632, 0.692] | NR -> NR |
| daily | GJR-t | Engle-Ng joint | 1 | 0.8239 | [0.757,0.758] (failures) | 0.0136 | [0.729, 0.784] | NR -> NR |
| daily | EGARCH-t | LB(z) | 5 | 0.1493 | 0.144 | 0.0111 | [0.123, 0.167] | NR -> NR |
| daily | EGARCH-t | LB(z) | 10 | 0.1963 | 0.195 | 0.0125 | [0.171, 0.221] | NR -> NR |
| daily | EGARCH-t | LB(z) | 20 | 0.0410 | 0.051 | 0.0070 | [0.038, 0.066] | **R -> NR** (MC-sensitive) |
| daily | EGARCH-t | LB(z^2) | 5 | 0.7010 | 0.547 | 0.0157 | [0.516, 0.578] | NR -> NR |
| daily | EGARCH-t | LB(z^2) | 10 | 0.9145 | 0.781 | 0.0131 | [0.754, 0.806] | NR -> NR |
| daily | EGARCH-t | LB(z^2) | 20 | 0.9296 | 0.753 | 0.0136 | [0.725, 0.779] | NR -> NR |
| daily | EGARCH-t | Engle-Ng joint | 1 | 0.9569 | 0.950 | 0.0069 | [0.935, 0.963] | NR -> NR |
| weekly | GJR-t | LB(z) | 4 | 0.0557 | 0.048 | 0.0068 | [0.036, 0.063] | **NR -> R** (MC-sensitive) |
| weekly | GJR-t | LB(z) | 8 | 0.1197 | 0.112 | 0.0100 | [0.093, 0.133] | NR -> NR |
| weekly | GJR-t | LB(z) | 12 | 0.0597 | 0.052 | 0.0070 | [0.039, 0.068] | NR -> NR (MC-sensitive) |
| weekly | GJR-t | LB(z^2) | 4 | 0.9577 | 0.927 | 0.0082 | [0.909, 0.942] | NR -> NR |
| weekly | GJR-t | LB(z^2) | 8 | 0.0614 | 0.057 | 0.0073 | [0.044, 0.073] | NR -> NR (MC-sensitive) |
| weekly | GJR-t | LB(z^2) | 12 | 0.0181 | 0.021 | 0.0045 | [0.013, 0.032] | R -> R |
| weekly | GJR-t | Engle-Ng joint | 1 | 0.5785 | 0.528 | 0.0158 | [0.497, 0.559] | NR -> NR |
| weekly | AR1-GJR-t | LB(z) | 4 | 0.5855 | 0.439 | 0.0157 | [0.408, 0.470] | NR -> NR |
| weekly | AR1-GJR-t | LB(z) | 8 | 0.5494 | 0.456 | 0.0158 | [0.425, 0.487] | NR -> NR |
| weekly | AR1-GJR-t | LB(z) | 12 | 0.2356 | 0.196 | 0.0126 | [0.172, 0.222] | NR -> NR |
| weekly | AR1-GJR-t | LB(z^2) | 4 | 0.9316 | 0.878 | 0.0104 | [0.856, 0.898] | NR -> NR |
| weekly | AR1-GJR-t | LB(z^2) | 8 | 0.0581 | 0.053 | 0.0071 | [0.040, 0.069] | NR -> NR (MC-sensitive) |
| weekly | AR1-GJR-t | LB(z^2) | 12 | 0.0219 | 0.037 | 0.0060 | [0.026, 0.050] | R -> R (MC-sensitive) |
| weekly | AR1-GJR-t | Engle-Ng joint | 1 | 0.3457 | 0.267 | 0.0140 | [0.240, 0.296] | NR -> NR |

R=reject; NR=do not reject. Bold marks changed point/bounded decisions, not a ranking of models.

## Computation and failures

```text
frequency     model  requested  valid  simulation_failures  refit_failures  numerical_filter_failures  diagnostic_failures  optimizer_attempts  unsuccessful_attempts  attempts_with_warnings  nu_at_lower_bound  nu_at_upper_bound
    daily     GJR-t        999    998                    0               1                          0                    0                4995                     34                      34                  0                  0
    daily  EGARCH-t        999    999                    0               0                          0                    0                4995                      0                       0                  0                  0
   weekly     GJR-t        999    999                    0               0                          0                    0                5994                      3                       3                  0                  0
   weekly AR1-GJR-t        999    999                    0               0                          0                    0                4995                      0                       0                  0                  0
```

Every replication and every optimizer attempt is retained in each model's compressed JSONL. An unsuccessful start is not a failed replication if another start yields an acceptable fit. Seeds use SeedSequence([master_seed,case_id,replication_id]); parallel scheduling does not alter a draw. Fingerprint-checked resume retains failures and never redraws them.

## Interpretation limits

Calibration is model-based under each fitted Student-t law and its conditional dynamics. It incorporates refitting rather than treating filtered residuals as directly observed iid data. It is not robustness to arbitrary innovation distributions, dependence, changing parameters or model misspecification. Heavy tails, near-boundary persistence, initialization and composite-null/bootstrap regularity still matter; no general validity theorem is claimed for these four finite-sample calibrations. In particular simulated finite paths do not establish finite population moments for EGARCH-t. Nonrejection does not establish iid innovations or an adequate variance specification. The mean lag-one HAC and ARCH-LM tests are not recalibrated here, and NIC, distribution, IC and moment evidence are unchanged. The effect on the approved model selection is discussed separately in assessment.md.

## Sources

- [arch fit, SLSQP, backcast and robust covariance](https://arch.readthedocs.io/en/stable/univariate/generated/generated/arch.univariate.base.ARCHModel.fit.html)
- [Engle and Ng (1993), joint sign/size bias statistic](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1993.tb05127.x)
- [Monte Carlo plus-one convention; not an exact composite-null guarantee](https://arxiv.org/abs/1603.05766)

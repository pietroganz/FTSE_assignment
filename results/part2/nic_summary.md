# Part II: empirical news impact curves

No model is re-estimated. All quantities use decimal returns or decimal returns squared.

## Construction and graphical reference

For each training pair (epsilon_(t-1), epsilon_t^2), use symmetric, equally spaced bins with a bin centered at zero. Bins are left-closed, right-open, except the final bin includes its right endpoint. All pairs are assigned, including extremes; empty bins remain in CSVs. The empirical point is the mean of epsilon_t^2, displayed at the bin midpoint without interpolation or smoothing. SE=sample_SD(epsilon_t^2,ddof=1)/sqrt(n_bin) when n_bin>=2, with bars mean+/-2*SE. A singleton has a mean but no SE; empty bins have neither. Bins with n_bin<20 are flagged; 20 is a display heuristic, not a validity threshold. Black filled points have n>=20 and black open points have 1<=n<20. Lower error-bar endpoints are not clipped at zero: these are descriptive bars, not constrained variance estimates.

Graphical source: Cavaliere, *Financial and Time Series Econometrics, Part I*, [FTSE-p1-beamer.pdf](https://drive.google.com/file/d/1ZZ1spmeoI7KWznHfz5flwD4Q1lMjnuBM/view), slides 30 and 41 (of 66). Both source slides were read and visually inspected. Their black binned points and two-SE bars are followed; the slides use percent news, whereas this assignment retains decimal units. The source illustrates ARCH and GJR; only the previously fitted symmetric GARCH benchmark is evaluated here. Exact source data and binning code are not reproduced.

Bin widths: daily 0.005/0.01/0.015, weekly 0.01/0.02/0.03, with primary widths 0.01 and 0.02. Larger weekly bins balance its larger innovation scale and smaller sample. The two surrounding grids assess the resolution/count trade-off without choosing a volatility model. Fixed widths and the sparse threshold were set before interpreting bin averages. Bins are centered at zero and paired symmetrically. No trimming, winsorization, smoothing or empirical interpolation is applied.

## What is compared

Empirical bins estimate E[epsilon_t^2 | epsilon_(t-1) in B], a finite-bin approximation to E[epsilon_t^2 | epsilon_(t-1)=x]. The fixed-state NIC omega+alpha*x^2+beta*h_star instead fixes h_(t-1). They need not agree. Under the maintained conditional mean/variance model, iterated expectations give E[epsilon_t^2 | epsilon_(t-1)=x] = omega+alpha*x^2 +beta*E[h_(t-1) | epsilon_(t-1)=x]. For a comparable fitted bin average, average omega+alpha*epsilon_(t-1)^2+beta*h_(t-1) over that bin's actual training pairs. This also accounts for within-bin variation in squared news; evaluating only at the midpoint would not. These fitted averages can differ between negative and positive bins even for symmetric GARCH, because lagged variance states and news magnitudes within bins differ. The paths use in-sample fitted parameters and initialization, so these are descriptive fitted comparisons, not out-of-sample validation.

h_star is the median of all fitted training variances, rather than the sensitive near-unit-persistence unconditional variance. The median is a descriptive common state, not an estimate of E[h_(t-1)|epsilon_(t-1)=x]. The fixed curve is evaluated on a dense symmetric grid; its bin-midpoint value and its within-bin average are both saved. The difference between the varying-state bin mean and the fixed midpoint curve is exactly alpha*(mean(x^2)-midpoint^2)+beta*(mean(h_lag)-h_star).

## Daily

Training return endpoints: 2005-05-12 to 2019-10-09; 3,685 returns give 3,684 consecutive pairs. The last target innovation is dated 2019-10-09; no training/holdout boundary pair is formed.

Median fitted variance h_star=0.0003069354037. Primary bin width=0.01. The central panels include bin midpoints with |midpoint|<=0.05; full-range panels and CSVs retain every tail pair.

| Width | Nonempty bins | Bins n>=20 | Sparse occupied bins | Pairs in sparse bins | Model within two-SE bars, n>=20 | Negative higher / matched bins n>=20 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.005 | 44 | 18 | 26 | 149 | 18/18 | 5/8 |
| 0.01 | 24 | 11 | 13 | 83 | 10/11 | 4/5 |
| 0.015 | 17 | 9 | 8 | 40 | 8/9 | 3/4 |

These are descriptive counts, not a joint specification or asymmetry test.

Primary-width mirrored bins with at least 20 pairs on both sides:

| Absolute news midpoint | n negative / positive | Empirical negative | Empirical positive | Negative minus positive | Model negative minus positive |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.01 | 705/662 | 0.00040929665 | 0.00036637135 | 4.2925294e-05 | 3.161938e-06 |
| 0.02 | 360/325 | 0.00042944461 | 0.00033233977 | 9.7104841e-05 | -2.9489331e-05 |
| 0.03 | 159/156 | 0.00055801345 | 0.00044604166 | 0.00011197179 | 6.7591499e-06 |
| 0.04 | 63/66 | 0.00089225471 | 0.00059968227 | 0.00029257244 | -1.7296373e-05 |
| 0.05 | 29/37 | 0.00060178217 | 0.00093607888 | -0.0003342967 | 0.00014358896 |

At the primary width, negative news precedes higher average squared innovations in 4 of 5 well-populated mirrored comparisons. For 4 of these 4 positive empirical gaps, the varying-state GARCH bin averages predict a smaller negative-minus-positive gap.
This is suggestive of leverage-type predictive asymmetry. The ordering is not uniform across shock magnitudes.
The fitted bin means lie inside the empirical two-SE bars in 10 of 11 well-populated bins. Thus the varying-state benchmark approximates many bin levels, while some directional differences remain. The sensitivity table shows how the sign comparisons and sparse-bin counts change with width. These results neither establish full adequacy nor constitute a rejection of symmetric GARCH: the bars are uncalibrated, and fixed-state structural asymmetry cannot be identified from these bins that average over lagged variance states alone.

## Weekly

Training return endpoints: 2005-05-20 to 2019-10-04; 751 returns give 750 consecutive pairs. The last target innovation is dated 2019-10-04; no training/holdout boundary pair is formed.

Median fitted variance h_star=0.001358831575. Primary bin width=0.02. The central panels include bin midpoints with |midpoint|<=0.06; full-range panels and CSVs retain every tail pair.

| Width | Nonempty bins | Bins n>=20 | Sparse occupied bins | Pairs in sparse bins | Model within two-SE bars, n>=20 | Negative higher / matched bins n>=20 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.01 | 34 | 13 | 21 | 88 | 12/13 | 5/6 |
| 0.02 | 19 | 7 | 12 | 68 | 6/7 | 3/3 |
| 0.03 | 14 | 6 | 8 | 32 | 5/6 | 2/2 |

These are descriptive counts, not a joint specification or asymmetry test.

Primary-width mirrored bins with at least 20 pairs on both sides:

| Absolute news midpoint | n negative / positive | Empirical negative | Empirical positive | Negative minus positive | Model negative minus positive |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.02 | 132/144 | 0.0023702821 | 0.0013276405 | 0.0010426416 | 0.00018506755 |
| 0.04 | 71/79 | 0.0026817298 | 0.0014524532 | 0.0012292766 | -6.3692667e-05 |
| 0.06 | 43/45 | 0.0033570269 | 0.0024320069 | 0.00092502 | -0.00029768765 |

At the primary width, negative news precedes higher average squared innovations in 3 of 3 well-populated mirrored comparisons. For 3 of these 3 positive empirical gaps, the varying-state GARCH bin averages predict a smaller negative-minus-positive gap.
This is suggestive of leverage-type predictive asymmetry. The ordering is consistent across the populated primary-width comparisons.
The fitted bin means lie inside the empirical two-SE bars in 6 of 7 well-populated bins. Thus the varying-state benchmark approximates many bin levels, while some directional differences remain. The sensitivity table shows how the sign comparisons and sparse-bin counts change with width. These results neither establish full adequacy nor constitute a rejection of symmetric GARCH: the bars are uncalibrated, and fixed-state structural asymmetry cannot be identified from these bins that average over lagged variance states alone.

## Reading asymmetry and model adequacy

A negative-minus-positive empirical difference compares shocks of similar magnitude and is suggestive of a leverage-type predictive pattern when positive. Mirror bins do not exactly match the news magnitudes or lagged variance states within them. Volatility clustering and differing regimes can therefore affect these differences. They do not identify a causal financial leverage mechanism. Compare each row with its model difference and examine sensitivity to width; the model's fixed-state curve is necessarily symmetric, while its varying-state bin averages need not be. No alternate GARCH is fitted or selected.

If the constant-mean equation is misspecified, the conditional second moment also includes a squared conditional mean error. An empirical sign pattern need not originate solely in the variance dynamics.

The fixed-state curve alone cannot assess the GARCH conditional variance specification against the empirical points: its conditioning set differs. The varying-state bin averages supply the more comparable fitted check, but a good fit of a few bins is not evidence of full adequacy, and a point outside two conventional SEs is not a calibrated rejection. Both empirical averages and apparent departures in the tails can be driven by very few observations.

## Error-bar limitations

Conventional SEs ignore time dependence within and across bins, overlapping consecutive pairs, estimated-mean and GARCH-parameter uncertainty, and binning bias. The variance of squared innovations requires a finite fourth moment conditional on the bin; heavy tails can make it unstable or nonexistent. Time-series CLTs additionally need suitable dependence conditions. Bars are descriptive approximations, not calibrated 95% or simultaneous confidence intervals. Small counts are particularly unreliable, but n>=20 does not ensure valid inference. No bootstrap, HAC adjustment, formal asymmetry test or multiplicity correction is performed.

## Files

Each frequency's results/part2/<frequency>/nic directory contains pairs.csv, bins.csv (all three widths, including empty bins), mirrored_bins.csv, bin_width_summary.csv, fixed_nic_grid.csv and summary.json. figures/part2/<frequency>/nic contains empirical_nic and nic_bin_width_sensitivity in PDF and PNG format. nic_manifest.json records script/input hashes and package versions. The existing baseline artifacts and original data are unchanged.

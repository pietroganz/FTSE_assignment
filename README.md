# FTSE – Take-home assignment

Progetto per il corso di Financial and Time Series Econometrics, Università di Bologna, a.a. 2026–27. La Parte I analizza i prezzi e i rendimenti dell'azione Safran SA (`SAF.PA`).

## Analisi prevista

- Raccogliere almeno dieci anni di prezzi giornalieri da una fonte gratuita, calcolare i rendimenti giornalieri e aggregarli su base settimanale.
- Esaminare graficamente i prezzi e le distribuzioni dei rendimenti e studiarne le proprietà statistiche alle due frequenze.
- Verificare l’autocorrelazione con test robusti all’eteroschedasticità condizionale, valutare l’effetto leva e stimare l’indice di coda per discutere quali momenti dei rendimenti esistono.
- Individuare le cinque maggiori perdite giornaliere e stimare quanto spesso si verificherebbero perdite di quella entità assumendo rendimenti gaussiani.

## Materiali per la consegna

- Relazione di massimo 15 pagine in formato A4, con carattere da 12 punti.
- Breve documento sull’uso dell’IA, con i prompt utilizzati quando disponibili.
- Codice per replicare i risultati e dati ove possibile. Per la replica, documentare fonte, ticker, periodo del campione e istruzioni di esecuzione.

La traccia richiede un archivio ZIP denominato con i cognomi dei partecipanti, da consegnare entro le 12:00 del 16 dicembre 2026.

## Stato del repository

Il commit iniziale contiene il README e le regole di esclusione di Git. La cartella `data/raw/` è riservata alle copie locali dei dati originali.

## Part I: Safran data and returns

- **Instrument:** Safran SA, Yahoo Finance ticker `SAF.PA`, Euronext Paris, EUR.
- **Source:** [Yahoo Finance historical prices](https://finance.yahoo.com/quote/SAF.PA/history/); daily chart data retrieved on 21 December 2026, from 3 January 2000 to 18 December 2026 (last completed week). The raw JSON and its SHA-256 digest are documented in the metadata file.
- **Sample:** from 11 May 2005, Safran's formation date, to 18 December 2026. Pre-merger observations are retained only in the original raw snapshot and are not used in the analysis.

| File in `data/processed/` | Contents |
| --- | --- |
| `safran_daily.csv` | 5,529 daily prices, 5,528 daily returns |
| `safran_weekly.csv` | 1,127 weekly returns |
| `safran_metadata.json` | Source URL, digest, excluded stale zero-volume dates, sample summary and validation results |

Use the course notation: `P_t` is the adjusted closing price, `p_t = log(P_t)`, `r_t = p_t - p_{t-1}` is the daily log return, and `R_t = P_t/P_{t-1} - 1` is the alternative simple return. The log returns are in decimal units. In the weekly files, `r_t_t_plus_k` represents `r(t,t+k) = sum_{j=1}^k r_{t+j}`, from `date_t` (previous week's final trading date) to `date_t_plus_k` (current week's final trading date), with `k` trading sessions. `week_ending` is the calendar Friday. `R_t_t_plus_k` is the auxiliary compounded simple return. The first daily row is a price baseline (returns blank); the first week is omitted from weekly returns because the preceding week's close is not available in the sample.

### Reproduce the datasets

Python 3.10+; no external packages are required. From the repository root:

```bash
python scripts/prepare_safran_returns.py
```

This uses the original snapshot at `data/raw/safran_yahoo_daily.json` and regenerates the two CSVs and metadata. To fetch the same date range again, run `python scripts/prepare_safran_returns.py --download`. Yahoo may revise historical adjustments or refuse automated downloads, so for exact replication preserve the original raw file. If necessary, open the exact `source_url` in the metadata in a browser and save the JSON at the raw path. Do not silently substitute monthly data.

See `DECISIONS.md` for the cleaning policy and analytical reasoning, and `USE_OF_AI.md` for the implementation and verification record.

### Part I: graphical and statistical analysis

After preparing the datasets, run the complete analysis from the repository root:

```bash
python -m pip install numpy matplotlib scipy statsmodels
python scripts/analyze_safran_part1.py
```

Tested with Python 3.14.6 and NumPy 2.4.6, SciPy 1.18.0, Matplotlib 3.11.0 and statsmodels 0.14.6. The script produces the following six figures in `figures/`, each as a vector PDF for LaTeX and a 300-dpi PNG preview:

| Figure | Panels |
| --- | --- |
| `figure_1_prices` | Daily adjusted stock price `P_t` and log-price `p_t` over time |
| `figure_2_returns` | Daily and weekly log-return time series on a common scale |
| `figure_3_autocorrelations` | ACFs of returns, absolute returns and squared returns; conventional and HAC-robust pointwise null bands for returns |
| `figure_4_leverage` | Return–future-volatility-proxy cross-correlations, with pointwise HAC null bands |
| `figure_5_distributions` | Standardized return histograms, Gaussian kernel density estimates, standard normal densities and Normal Q-Q plots |
| `figure_6_tails` | Left and right empirical log survival curves and Hill estimates versus the number of upper order statistics |

Return units are decimals except for explicitly labeled percentage losses. The distribution plots standardize by the sample mean and sample standard deviation at each frequency and compare with `N(0,1)`. To regenerate only the introductory price/return figures and the distribution figure, use `python scripts/plot_safran.py`.

Numerical outputs and a concise interpretation are in [`results/part1/`](results/part1/README.md). All CSVs are generated by the analysis script; the README in that directory explains test assumptions, bandwidths, tail thresholds, and important limitations. See `DECISIONS.md` and `USE_OF_AI.md` for the cumulative documentation. No change was made to the data cutoff: the last observation is 18 December 2026, which is later than the submission date in the assignment PDF; confirm that this cutoff is permitted before submission.

## Part II: baseline GARCH(1,1)

The current paper presents all Part II material in five pages. Sections below document its successive implementation stages.

`scripts/fit_part2_garch.py` estimates separate constant-mean GARCH(1,1) models for daily `r_t` and weekly `r_t_t_plus_k`, using Gaussian quasi-maximum likelihood and Bollerslev-Wooldridge robust standard errors from `arch`. It reads the existing processed CSVs without regenerating or modifying Part I data.

| Frequency | Available returns | Training returns | First training return end | Last training return end | Reserved holdout |
| --- | ---: | ---: | --- | --- | ---: |
| Daily | 5,528 | 3,685 | 2005-05-12 | 2019-10-09 | 1,843 |
| Weekly | 1,127 | 751 | 2005-05-20 | 2019-10-04 | 376 |

The first missing daily return (the price baseline dated 2005-05-11) is excluded **before** computing `floor(2*n/3)`. Each frequency has its own chronological split. Weekly dates are calendar Friday labels; the first weekly return runs from the close on 2005-05-13 to 2005-05-20, and the final training return ends on 2019-10-04. Holdout returns are not converted to numeric values, fitted, plotted or used for diagnostics or model selection. Only their counts and date boundaries are reported.

### Reproduce Part II

Use Python 3.11+ (tested with Python 3.14.5). The direct dependencies are pinned in `requirements-part2.txt`; installed versions and input/script SHA-256 digests are recorded in the run manifest. From the repository root on macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-part2.txt
.venv/bin/python scripts/fit_part2_garch.py
.venv/bin/python -m unittest discover -s tests -v
```

On Windows, use `python -m venv .venv` and replace `.venv/bin/python` with `.venv\Scripts\python.exe`. The script can also run from another working directory and supports `--data-dir`, `--results-dir` and `--figures-dir`; output directories must be separate from the input directory. Repeated runs overwrite only the dedicated Part II outputs. No download or random simulation is needed. Small numerical differences across library/platform versions are possible.

### Outputs and conventions

- `results/part2/baseline_summary.md`: readable report with all parameter estimates, robust SEs, Wald statistics and p-values, fit statistics, stationarity checks, convergence, diagnostic tests and limitations.
- `results/part2/sample_split.csv`, `model_statistics.csv` and `run_manifest.json`: sample boundaries, model statistics and replication metadata.
- `results/part2/daily/` and `results/part2/weekly/`: `parameters.csv`, `robust_covariance.csv`, `model_summary.json`, `training_fitted.csv` (returns, fitted mean, innovations, `h_t`, `sigma_t`, `z_t`), `diagnostic_tests.csv` and `acf.csv`.
- `figures/part2/daily/` and `figures/part2/weekly/`: conditional volatility, standardized residuals, three residual ACFs and a normal Q-Q plot, each saved as PDF and PNG.

Estimation uses `y=100*r` and disables automatic rescaling. Reported means and SEs are converted back by 100, variance intercepts by 10,000, conditional variances by 10,000 and conditional standard deviations by 100. Alpha, beta and standardized residuals are unchanged. The full robust covariance uses the corresponding Jacobian. Likelihoods include the change-of-units adjustment `log L_r=log L_y+n*log(100)`, and AIC/BIC use that decimal-return likelihood with four estimated parameters. Nothing is annualized; criteria across frequencies are not directly comparable. Very small parameter p-values can underflow to zero in CSV numeric fields; the natural-log p-value is also saved, and the readable report displays `<1e-300` for underflow.

The filter starts from the same fixed, training-only backcast as the library: normalized weights `0.94^j` on the first `min(75,n)` squared returns centered by the training sample mean. Set both presample squared innovation and variance to this value; hence `h_1=omega+(alpha+beta)*backcast`. The script independently reconstructs the variance recursion and Gaussian likelihood and checks agreement with `arch`, including unit transformations. Fitted variances are in-sample quantities, not forecasts.

Ljung-Box tests are reported for `z_t`, `z_t^2` and `|z_t|`, together with ARCH-LM tests on `z_t`, at fixed horizons 5/10/20 daily observations and 4/8/12 weekly observations. ACFs show 40 daily or 26 weekly lags. The conventional test p-values and pointwise iid ACF bands are preliminary: they ignore GARCH-filter estimation and rely on moment/dependence assumptions, may be distorted by heavy tails, and have no bootstrap or multiple-testing correction. Robust parameter SEs do not make these residual tests robust. Nonrejection does not establish independence or the MDS property. Normal Wald p-values for variance parameters also have boundary limitations. Full assumptions and sources are in the generated report and `DECISIONS.md`.

Both fitted persistence estimates are close to one; finite unconditional variances are reported only when positivity and `alpha+beta<1` hold. This is the Part II baseline, with no alternative specification, final-model selection or holdout analysis.

## Part II: empirical news impact curves

Run the NIC analysis using the **existing** baseline artifacts and the same environment:

```bash
.venv/bin/python scripts/part2_news_impact.py
.venv/bin/python -m unittest discover -s tests -v
```

The script reads only saved training paths, parameters and baseline metadata under `results/part2/`; it never opens the processed CSVs or any holdout return. It recovers `epsilon_t=r_t-mu_hat`, verifies the saved mean/innovations and variance recursion, and forms 3,684 daily / 750 weekly consecutive training pairs `(epsilon_(t-1), epsilon_t^2)`. It does not re-estimate any model. The last target dates remain 2019-10-09 daily and 2019-10-04 weekly.

The black points and vertical `+/-2 SE` bars follow Cavaliere's [FTSE-p1-beamer.pdf, slides 30 and 41](https://drive.google.com/file/d/1ZZ1spmeoI7KWznHfz5flwD4Q1lMjnuBM/view), which were inspected through connected Drive. The empirical points are not connected, interpolated or smoothed. This adapts the graphical approach to Safran and decimal units; it does not reproduce the lecture's DJIA data or fit an ARCH/GJR model.

- Symmetric equal-width bins have a bin centered at zero. Primary widths are 0.01 daily and 0.02 weekly, with sensitivity widths 0.005/0.015 and 0.01/0.03 respectively. These are decimal-return widths (one/two percentage points for the primary grids), not a change of reporting units.
- Every pair is retained, including extremes; empty bins remain in CSVs. The conventional SE is the sample SD of subsequent squared innovations divided by `sqrt(n_bin)`, using `ddof=1`. Singleton-bin means have no SE; empty-bin means and SEs are missing. Black open points flag occupied bins with fewer than 20 pairs; this count is a display heuristic.
- The fixed-state GARCH curve uses `h_star=median(fitted training h_t)`: approximately 0.0003069354 daily and 0.0013588316 weekly. Orange triangles show the average of `omega_hat+alpha_hat*epsilon_(t-1)^2+beta_hat*h_(t-1)` over the actual pairs in each bin. This allows both squared news and lagged fitted variance to vary within bins.
- Empirical bins estimate `E[epsilon_t^2 | epsilon_(t-1) in B]`; fixing `h_(t-1)` gives a different object. Even symmetric GARCH can have asymmetric fitted bin averages because the variance states and within-bin news magnitudes differ. Mirrored-bin comparisons are descriptive evidence about predictive asymmetry, not a causal leverage finding or a formal specification test.

Outputs are separated from the baseline artifacts:

- `results/part2/nic_summary.md` and `nic_manifest.json`: methods, source reference, findings, sensitivity comparisons, assumptions and provenance.
- `results/part2/daily/nic/` and `results/part2/weekly/nic/`: `pairs.csv`, `bins.csv` (all three widths with boundaries, counts, flags, means, SEs, bars and model values), `mirrored_bins.csv`, `bin_width_summary.csv`, `fixed_nic_grid.csv` and `summary.json`.
- `figures/part2/daily/nic/` and `figures/part2/weekly/nic/`: `empirical_nic` and `nic_bin_width_sensitivity`, each in PDF and PNG format. Full-range panels retain all tail bins; central panels improve legibility without discarding observations from the analysis. Sensitivity panels use common scales across widths within each view.

The script accepts `--baseline-dir`, `--results-dir` and `--figures-dir`; it refuses output roots within or above the repository's original data, scripts or tests. Existing baseline artifacts are checked for consistency and left unchanged.

The conventional bars ignore serial dependence, overlapping pairs, parameter estimation and binning bias; they require suitable moment and dependence conditions and may be unreliable under heavy tails. Negative lower endpoints are displayed without clipping. There is no bootstrap/HAC calibration, simultaneous coverage claim, formal asymmetry test or alternative GARCH estimation. See the NIC report for the daily/weekly interpretation and limits of benchmark adequacy.

## Part II: comparison of GARCH, IGARCH, GJR and EGARCH

With the existing baseline and empirical NIC artifacts present, run:

```bash
.venv/bin/python scripts/compare_part2_models.py
.venv/bin/python -m unittest discover -s tests -v
```

The comparison reads only the previously saved training results/NIC files. It does not open `data/`, use holdout returns or overwrite the baseline/NIC artifacts. The training dates and counts remain those above. `scripts/part2_volatility_models.py` supplies the exact IGARCH restriction, full covariance/unit transformations, independent variance recursions and model-specific Gaussian-law moment calculations. No additional dependencies are required. Optional `--simulations` (default 500) and `--burn-in` (default 3000) control the descriptive simulation comparison; fixed seeds and common Gaussian draws make the default run reproducible.

- `results/part2/comparison/summary.md`: interpretation and provisional recommendations, written from the completed results; rerunning the script preserves this narrative.
- `results/part2/comparison/numerical_report.md`: generated daily/weekly comparative tables, methods, assumptions and simulation ranges.
- `results/part2/comparison/{daily,weekly}/`: `model_comparison.csv` combines all five criteria; detailed parameter, fitted-path, residual-test, Engle-Ng, ACF, NIC and simulation tables accompany model/covariance, optimizer-attempt and verification JSON files.
- `results/part2/comparison/manifest.json`: training-input and code digests, package versions, settings and references. `execution_audit.json` and `validation.json` record the separately performed guarded run and export/render checks; they are verification records, not regenerated by the ordinary analysis command.
- `figures/part2/comparison/{daily,weekly}/`: four comparative figures (NIC, residual ACFs, normal Q-Q plots and fitted conditional volatility), each in PDF and PNG format.

All candidates retain a constant conditional mean, Gaussian QML and robust parameter SEs. IGARCH substitutes `beta=1-alpha` into the same GARCH likelihood, has three free parameters including the mean, and uses the same fixed backcast as the unrestricted parent. Deterministic multistart optimization includes the restricted optimum as an unrestricted GARCH start; a likelihood-nesting check is enforced. GJR and EGARCH add one asymmetric shock coefficient. Estimation still uses `100*r`, but reported quantities remain in decimal units. EGARCH requires the intercept transformation `omega_decimal=omega_scaled-2*(1-beta)*log(100)`, with its full covariance Jacobian; simply dividing this log-variance intercept by 10000 would be incorrect.

The five comparisons are conventional AIC/BIC, preliminary standardized-residual diagnostics, observation-weighted/unweighted NIC bin distances, and model/simulation replication of stylized facts. The NIC uses the unchanged empirical bins and common baseline median variance. Distances compare varying-state fitted bin averages, with an additional correction for different fitted means; they do not compare empirical points with a fixed-state curve. Stationarity/moment results and simulations explicitly assume the working Gaussian innovation law. Exact IGARCH can be strictly stationary with infinite unconditional variance, so its simulated sample moments are only finite-start descriptions. Residual diagnostic p-values, NIC bars and Monte Carlo reference ranges are descriptive approximations with the limitations documented in the report; no p-value ranking or composite score is used.

The provisional preferences are daily EGARCH and weekly GJR. Weekly BIC favors IGARCH, NIC distances favor EGARCH, and GJR retains preliminary ARCH evidence, so the weekly choice is uncertain. All candidates leave distributional deficiencies. This comparison does not select a final model or estimate Student-t, FIGARCH, APARCH or AR extensions.

## Part II: final bounded comparison with Student-t innovations

Run the final round after the baseline, NIC and Gaussian comparison artifacts exist:

```bash
.venv/bin/python scripts/finalize_part2_models.py
.venv/bin/python -m unittest discover -s tests -v
```

This estimates exactly two daily models (GJR-t, EGARCH-t) and four weekly models (GARCH-t, exact IGARCH-t, GJR-t, EGARCH-t), all with constant means. Here GJR abbreviates GJR-GARCH(1,1). The eight saved Gaussian fits and simulations are reused, preserving the earlier outputs. `scripts/part2_student_models.py` handles standardized Student likelihoods, joint nu estimation, robust covariance transformations and distribution-specific stationarity/moment checks. No extra dependency is required. The same 3,685/751 training observations, dates, fixed backcasts, diagnostic horizons, empirical NIC bins/reference states and distance definitions apply. A runtime audit guard blocks all `data/` opens and previous Part II result/figure writes.

- `results/part2/final_comparison/summary.md`: final recommendations and economic/econometric trade-offs, including the unresolved weekly mean issue; this interpretive narrative is preserved by reruns.
- `results/part2/final_comparison/numerical_report.md`: generated comprehensive daily/weekly tables and detailed methods/limitations. Each frequency also has `model_comparison.csv` including all five criteria, parameter/diagnostic/distribution/NIC tables and `models.json` with full covariances and moment-status explanations.
- New-only fitted paths, optimizer histories and simulation-replicate statistics avoid duplicating Gaussian paths/replicates. Combined stylized-fact summaries reuse the existing Gaussian summaries. Weekly `lag_one_robust_tests.csv` reports the raw-return and all fitted-residual HAC screens.
- `figures/part2/final_comparison/{daily,weekly}/`: comparative fitted volatility, residual ACFs, distribution-specific Q-Q plots and NICs in PDF/PNG.
- The manifest records source/code hashes, versions and settings. `execution_audit.json`/`validation.json` document the separately performed preservation/export/render checks; they are not generated by an ordinary rerun. `selection.json` records recommendations pending student review, not approved models for Part III.

The unit-variance t density estimates nu within the library's numerical bounds [2.05,500]. Student estimation is conditional ML under that density, otherwise pseudo-ML; its sandwich covariance does not import Gaussian QML's robustness to variance-scale inconsistency under misspecification. Nu's robust SE is reported without a zero-null p-value. EGARCH keeps arch's `sqrt(2/pi)` centering convention; the equivalent intercept centered at the actual Student `E|Z|`, its full-covariance SE and the presample adjustment are documented. Fitted-law t Q-Q plots/PIT distances/tail counts assess conditional tail fit descriptively.

Moment conditions use the fitted innovation law. Daily GJR-t has finite variance but infinite fourth moment; weekly GJR-t has both at its point estimate. Both fitted EGARCH-t models are log-variance stationary yet have infinite unconditional return variance (and absolute first moment) because Student polynomial tails lack the required positive exponential moments. Finite simulations cannot establish finite population moments. Simulations retain 500 paths, 3000 warmup observations, common uniforms and the previous seeds, without clipping innovations or deleting paths; the original Gaussian simulation configuration is required.

The final recommendations within the prescribed set are GJR-t at both frequencies. Daily EGARCH-t wins AIC/BIC but has the above moment implications; Gaussian EGARCH remains the NIC winner at both frequencies. Weekly GJR-t narrowly wins AIC/BIC, but retains ARCH effects and negative standardized-residual autocorrelation. The weekly Bartlett-HAC lag-one covariance test is borderline for raw returns (p about 0.048), with stronger preliminary residual evidence; an AR(1) check is justified, while no AR extension is estimated in this round. The constant-mean weekly recommendation therefore carries an unresolved mean-adequacy caveat. No broader search, holdout selection, largest-standardized-loss calculation or Part III analysis is performed.

## Part II: requested weekly AR(1) extension

The subsequent, specifically authorized mean check adds only weekly **AR(1)-GJR-GARCH(1,1)-t**. Run:

```bash
.venv/bin/python scripts/part2_weekly_ar_gjr.py
.venv/bin/python -m unittest discover -s tests -v
```

The script reuses the saved constant-mean weekly GJR-t, helpers and training artifacts; the **daily constant-mean GJR-t remains selected and unchanged**. To retain all 751 weekly observations and comparable likelihoods, it conditions on the fixed presample return `r_0=0`, supplying actual lagged training returns as a target-aligned mean regressor in `arch.ARX` with no automatic holdback. This is the AR(1) equation, with no external predictor. No dataset is imputed or modified. The same saved variance backcast, scaling, Student density, robust covariance and diagnostic horizons apply. The phi=0 restriction reproduces the saved benchmark likelihood; ICs count seven versus six parameters. The runtime guard blocks original-data/holdout opens and previous result/figure writes.

- `results/part2/weekly_ar_comparison/comparison.md` and `model_comparison.csv`: generated two-model tables with all five criteria; detailed parameters/covariance, fitted paths, residual/HAC/Engle-Ng tests, distribution comparisons, original-bin NIC values and simulations accompany them.
- `results/part2/weekly_ar_comparison/summary.md` and `selection.json`: interpretation and current recommendation metadata, retaining daily GJR-t and recommending weekly AR(1)-GJR-t pending review. These narrative/selection files are preserved by ordinary reruns, as are separately performed audit/validation records.
- `figures/part2/weekly_ar_comparison/`: comparative mean/volatility, residual ACF, fitted-t Q-Q and three-object NIC figures, each in PDF and PNG.

The weekly recommendation changes to AR(1)-GJR-t: phi=-0.112726 (robust SE 0.036502, conventional p=0.00201), improved AIC/BIC and greatly reduced residual lag-one dependence. Remaining ARCH effects persist; NIC and descriptive distribution distances are slightly worse, so full adequacy is not asserted. Strict stationarity checks include both the GJR condition and `|phi|<1`. Return variance is innovation variance divided by `1-phi^2`; finite fourth moments also require the Student/GJR condition and a stable AR filter. Innovation kurtosis is not mislabeled as AR return kurtosis.

The original empirical NIC points/bins/reference variance and variance-only distances remain unchanged in definition. A supplemental second-moment comparison averages `h_t+(m_t-mu_reference)^2` within each bin, accounting for the AR model's time-varying conditional mean. Joint simulations update both the AR return and GJR innovation states through 3000 warmup observations, using 500 paths and the previous weekly seed/common uniforms without clipping/deletion. No further candidate, holdout analysis, standardized-loss ranking or Part III calculation is performed.

## Part II: two fixed-state partially nonparametric NIC figures

```bash
.venv/bin/python scripts/part2_pnp_nic.py
.venv/bin/python -m unittest discover -s tests -v
```

The dedicated script produces exactly **two main figures**, `figures/part2/pnp_nic/daily_nic` and `weekly_nic`, each in PDF and PNG. Black, unconnected PNP points appear at 0 and +/-1,2,3,4 training innovation sample standard deviations. The only continuous curve is the selected daily constant-mean GJR-GARCH-t or weekly AR(1)-GJR-GARCH-t NIC. Both objects use the same fixed previous variance within each frequency, retaining the original baseline median (`0.0003069354` daily, `0.0013588316` weekly). Axes report decimal log-return news and decimal-return-squared variance; the top axis supplies the SD scale.

This adds a recursive linear-spline Gaussian-QML reference following Engle-Ng's PNP construction; the spline is an estimation device and is never drawn as a curve. It uses innovations from the selected mean equations, including the weekly AR term, and all 3,684 daily / 750 weekly training pairs. The 3,685/751 training returns and dates remain unchanged. No original data/holdout file is opened, no selected fit is re-estimated, and previous outputs are preserved. The Gaussian working likelihood is for the flexible reference, not a change to the selected models' Student innovation distributions.

Pointwise +/-2 Bartlett-HAC score-sandwich SE bars appear at seven daily and five weekly points. Open circles, annotated with local counts, flag fewer than 20 lagged innovations within +/-0.5 sample SD; these points retain numerical SEs in CSV but have no displayed bar. Counts are support heuristics, not inferential guarantees. Bars condition on estimated means, scale, initial/reference variance and knots; finite score moments, dependence and variance approximation assumptions remain necessary. They are descriptive approximations, without calibrated 95%/simultaneous coverage or bootstrap correction. Daily infinite unconditional fourth return moments particularly limit raw squared-return bin summaries. The PNP reference is positive on the observed path and displayed nodes, but global positivity/stationarity is not established, so it is not a forecast model.

`results/part2/pnp_nic/summary.md` discusses magnitude, discrete curvature and asymmetry. Separate daily/weekly directories contain nine-point tables with boundaries/counts, conditional robust SEs and selected-model values; local raw squared-innovation means and bin-averaged fitted variances; all training pairs; optimizer, parameter, full covariance/Hessian and numerical details; HAC bandwidth, support-width and coarser-knot sensitivities; and the theoretical curve grid. Sensitivities remain numerical and add no figures. The manifest records inputs, code and package versions; `validation.json` records separately performed verification rather than being regenerated by an ordinary run.

Central variance magnitudes are close (PNP/model ratios at zero: 1.024 daily, 1.059 weekly), with negative-news effects at 1-2 SD. The flexible shape has a positive-side minimum and differs from the imposed convex half-parabolas. Daily -3 SD shows a visible discrepancy; sparse weekly tails cannot establish an asymmetry reversal. Neither plot demonstrates full selected-model adequacy or causal leverage. The selected daily/weekly specifications and previous five-criterion comparisons remain unchanged; Part III is not started.

## Part II: refitted parametric-bootstrap residual diagnostics

```bash
.venv/bin/python scripts/part2_bootstrap_diagnostics.py --replications 999 --seed 20261222 --workers 4 --resume
.venv/bin/python -m unittest discover -s tests -v
```

This evaluates exactly four existing fits: daily GJR-t/EGARCH-t and weekly constant-mean GJR-t/AR(1)-GJR-t. Each of the 999 fixed replication IDs per model receives a fresh unit-variance Student-t return path; all mean, variance and nu parameters are then re-estimated before recomputing Ljung-Box on `z_t`/`z_t^2` and joint Engle-Ng sign/size bias. Daily LB horizons remain 5/10/20, weekly 4/8/12; the original `model_df=0` and `(n-1)*R^2` definitions are preserved. No other specification is estimated. The four saved observed statistics, fitted parameters and training dates/counts are checked and reused; original data and holdout files are blocked at runtime in the parent and worker processes.

The bootstrap is conditional on the original fixed saved backcast, used in both simulation and refitting, with no warmup or unconditional-variance initialization. This reproduces the saved first-variance likelihood convention and retains all 3,685 daily / 751 weekly observations, including weekly AR's fixed `r_0=0`. It conditions on that initialization rather than including uncertainty from estimating a backcast. EGARCH retains the library's `sqrt(2/pi)` centering and correct log-intercept unit transformation. Re-estimation retains `100*r`, Student nu bounds, SLSQP options and robust `cov_type`. Numerical multistarts reuse each model's saved original starts plus its generating parameters; Gaussian or nested models are not fitted to bootstrap data.

`results/part2/bootstrap_diagnostics/comparison.md` and `comparison.csv` contain all 28 comparisons with conventional/bootstrap p-values, 5% decision changes, Monte Carlo SEs and 95% binomial Monte Carlo intervals. `convergence.csv` separates failed optimization starts from failed replications. Model subdirectories retain every replication, statistic and complete optimizer-attempt record in CSV/compressed JSONL. `run_settings.json` and `manifest.json` record original inputs, code, seed streams, estimation settings and versions. `assessment.md` discusses the implications for the already approved daily/weekly choices; `validation.json` records separately performed verification.

With all replications valid, the upper-tail estimate is `(1+exceedances)/1000`, so resolution is 0.001. Any failed slot is retained without replacement; worst-case p-value bounds include it in the denominator, and the primary point p-value is left missing rather than silently reporting only successful fits. Monte Carlo intervals flag decisions sensitive to 999-replication simulation noise. These are fitted-model Student-t calibrations with re-estimation, not protection against arbitrary distributional/dynamic misspecification, exact composite-null tests, simultaneous tests or proof of residual independence. The bootstrap does not change AIC/BIC, NICs, population-moment implications, previous results or the student-approved model selection record.

`--resume` validates code/input/settings fingerprints and completes only missing replication IDs; it never redraws a failed ID. An already complete compatible run can regenerate its tables without refitting. Optional small replication counts/output directories are for implementation checks, not the reported 999-replication analysis. Existing artifacts are preserved; use a separate output directory for a different configuration.

The completed run has 3,996 slots and 3,995 valid replications. Daily GJR-t slot 510 failed all five SLSQP starts; it remains in the archived records and full-denominator bounds. Three 5% decisions change (daily residual LB at 20 for both models, weekly constant-mean residual LB at 4), but all three have MC intervals spanning 5%. The approved daily GJR-t / weekly AR(1)-GJR-t selection is retained; weekly AR squared-residual LB(12) remains a point rejection at bootstrap p=0.037, with MC interval [0.0263,0.0505]. Final checks: 54 tests passed and independent numerical/archive/preservation checks are recorded in `validation.json`. A reporting-only revision makes failed-slot MC intervals conservative over every unknown outcome; `postprocessing_revision.json` and the archived `execution_source.py.gz` preserve its provenance, with all simulation/refit/statistic functions and raw records unchanged.

## Part II: archived-bootstrap ACF bands in the paper

```bash
.venv/bin/python scripts/part2_bootstrap_acf_bands.py
.venv/bin/python -m unittest tests.test_part2_bootstrap_acf_bands -v
```

This replay-only step reads the committed PART-2 bootstrap archives, verifies original return hashes and diagnostics, and replaces the selected daily GJR-t and weekly AR(1)-GJR-t z/z-squared shadings with **95% pointwise parametric bootstrap reference bands with model re-estimation**. No parameter optimization is repeated. Bands use 998 valid daily and 999 valid weekly replications; failed daily ID 510 is explicitly retained in the audit and omitted from quantiles without replacement. Layout, observed bars/scales and Q-Q plots are preserved; other comparison panels retain their original iid reference shading. `results/part2/bootstrap_acf_bands/` holds band tables, ACF matrices and reconstruction/validation records. Rebuild the paper from `paper/` using `latexmk -pdf -synctex=1 -interaction=nonstopmode -halt-on-error main.tex` after this step. Earlier numerical outputs, selected models and historical verification records remain unchanged; `paper/bootstrap_acf_verification.json` records this graphical revision.

## Part II: fixed-parameter out-of-sample forecasts

```bash
.venv/bin/python scripts/part2_forecasts.py
.venv/bin/python -m unittest tests.test_part2_forecasts -v
```

Forecasting belongs to **Part II**; this exercise does not start Part III. The subsequent forecasting request authorizes using the reserved holdouts for evaluation, with the selected **daily GJR-t** and **weekly AR(1)-GJR-t** parameters fixed. Earlier statements about untouched holdouts and pending recommendations describe their historical stage. No additional estimation, simulation or model selection is performed. The script reuses the saved terminal training states and recursion helpers, verifies the training samples, and updates conditional variances using only returns observed by each forecast origin.

Daily outputs include one-step and five-step single-session variance forecasts (1,843 and 1,839 observable targets respectively). Weekly one-step forecasts are compared with sums of same-origin daily h.1 through h.k against realized variance, the sum of raw squared daily log returns. The common comparison covers **375 weeks from 2019-10-18 to 2026-12-18**, with actual 3/4/5-session intervals accounting for holidays. The first weekly holdout is explicitly excluded from the comparison because its origin precedes the daily training cutoff; its weekly forecast remains saved. Aggregating daily forecasts improves weekly MSE by 16.8% and QLIKE by 0.05847 in this sample, without changing model selection.

`results/part2/forecasts/summary.md` explains the single comparison table, methods, interpretation and limitations. CSVs expose forecasts, origins/targets, causal filter updates, realized proxies, per-observation losses and exclusions. MSE uses decimal-return fourth-power units; QLIKE is `log(f)+y/f`, omitting target-only constants and retaining zero daily proxies. Only same-target weekly rows compare the two models. `figures/part2/forecasts/` contains exactly two compact PDF/PNG figure pairs. The manifest and validation record document fixed estimates, input/code hashes, alignment and actual checks. The forecasting subsections continue Part II in `paper/main.tex`; its first eight pages and all earlier numerical results remain unchanged. Build the paper with the latexmk command above. Proxy noise/bias, heavy tails, structural change and omitted parameter uncertainty limit interpretation; no formal significance claim is made.

## Part II: one-step VaR and coverage backtests

```bash
.venv/bin/python scripts/part2_var.py
.venv/bin/python -m unittest tests.test_part2_var -v
```

VaR and variance forecasting both belong to Part II. Reuse its saved means/variances with fixed standardized Student-t or training-residual FHS quantiles. No refitting, rolling quantiles or simulations. All 1,843 daily and 376 weekly targets are retained.

`results/part2/var/summary.md` gives the compact table and interpretation. Forecast CSVs, `backtests.csv` and `fixed_quantiles.csv` preserve every numerical result, likelihood, transition count and sparse/boundary/non-computable flag. `figures/part2/var/` contains the two PDF/PNG figures. The entire Part II occupies **five pages**, including model selection, diagnostics/NICs, variance forecasts and VaR; Part I is unchanged. Full implementation conventions remain in the manifest, script and cumulative logs.

Daily conditional coverage rejects at both levels. Weekly nonrejections, particularly borderline 1% UC, are qualified by sparse tail and transition information. Asymptotic calibration, training uncertainty and multiplicity limit interpretation; selections remain unchanged.

## Part III: bootstrap confidence interval for the one-step VaR

```bash
.venv/bin/python scripts/part3_bootstrap_var.py                       # main method, about 1 minute
.venv/bin/python scripts/part3_figure.py                              # Figure 13, from the saved results
.venv/bin/python scripts/part3_compare_bootstraps.py apply            # fixed, subsample, heavy-tail, block on Safran
.venv/bin/python scripts/part3_compare_bootstraps.py simulate --samples 400 --reps 199   # Table 14, about 85 minutes
.venv/bin/python scripts/part3_text_checks.py                         # leverage t, Hill estimates, bias check; under 1 minute
.venv/bin/python -m unittest tests.test_part3_bootstrap_var tests.test_part3_compare_bootstraps -v
```

Fixed-design residual bootstrap for a zero-mean GARCH(1,1) estimated by Gaussian QML, with the empirical residual quantile, applied to all 5,528 daily returns. The script uses 9,999 replications and a fixed seed. `--sample train` uses the first two thirds, `--demean` subtracts the sample mean first, and `--reps`, `--seed`, `--results-dir` and `--figures-dir` can be changed; send check runs to another directory, because the default one is overwritten.

`results/part3/bootstrap_var/` contains `intervals.csv` (basic and reversed-tails intervals at 90% and 95%, in percent log returns), `draws.csv` (all replications) and `summary.json`. The main script also draws a diagnostic figure, `figures/part3/bootstrap_var.pdf` (and PNG), which the paper does not use. The paper's Figure 13 is `figures/part3/bootstrap_var_interval.pdf`, drawn by `part3_figure.py`.

`part3_compare_bootstraps.py` (method descriptions in its docstring) writes to `results/part3/comparison/`: `safran_intervals.csv` (Table 13), `coverage.csv` and `coverage_samples.csv.gz` (Table 14), and the settings with code hashes in `apply_settings.json` and `simulate_settings.json`. Changing either Part III script invalidates these hashes. `other_seeds/seed_1`–`seed_5` repeat `apply` with seeds 1–5 (`--seed k --results-dir results/part3/comparison/other_seeds/seed_k`); the paper quotes them for the instability of the subsample interval.

`part3_text_checks.py` writes `results/part3/text_checks.json`: the residual leverage correlation with its robust t-statistic, the Hill estimates at 1%, 2.5% and 5%, and the bias of the VaR estimate and of the bootstrap when gains have a much heavier tail.

Some diagnostics quoted in the Part III text are still computed ad hoc, not by a saved script: the Ljung–Box and Christoffersen independence tests on the residuals, residual skewness, the Gaussian-quantile VaR and the Part 2 GJR-t VaR for the same day.

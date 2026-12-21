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

## Part II: baseline GARCH(1,1)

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

Both fitted persistence estimates are close to one; finite unconditional variances are reported only when positivity and `alpha+beta<1` hold. This is a baseline implementation awaiting review, with no alternative specification, final-model selection or holdout analysis.

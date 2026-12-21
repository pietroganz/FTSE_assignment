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

Tested with Python 3.14.6 and NumPy 2.4.6, SciPy 1.18.0, Matplotlib 3.11.0 and statsmodels 0.14.6. The script produces the following seven figures in `figures/`, each as a vector PDF for LaTeX and a 300-dpi PNG preview:

| Figure | Panels |
| --- | --- |
| `figure_1_prices` | Daily adjusted stock price `P_t` and log-price `p_t` over time |
| `figure_2_returns` | Daily and weekly log-return time series on a common scale |
| `figure_3_autocorrelations` | ACFs of returns, absolute returns and squared returns; conventional and HAC-robust pointwise null bands for returns |
| `figure_4_multiperiod` | Overlapping OLS long-horizon slopes (1–10 years), without inferential bands |
| `figure_5_leverage` | Return–future-volatility-proxy cross-correlations, with pointwise HAC null bands |
| `figure_6_distributions` | Standardized return histograms, Gaussian kernel density estimates, standard normal densities and Normal Q-Q plots |
| `figure_7_tails` | Left and right empirical log survival curves and Hill estimates versus the number of upper order statistics |

Return units are decimals except for explicitly labeled percentage losses. The distribution plots standardize by the sample mean and sample standard deviation at each frequency and compare with `N(0,1)`. To regenerate only the introductory price/return figures and the distribution figure, use `python scripts/plot_safran.py`.

Numerical outputs and a concise interpretation are in [`results/part1/`](results/part1/README.md). All CSVs are generated by the analysis script; the README in that directory explains test assumptions, bandwidths, tail thresholds, and important limitations. See `DECISIONS.md` and `USE_OF_AI.md` for the cumulative documentation. No change was made to the data cutoff: the last observation is 18 December 2026, which is later than the submission date in the assignment PDF; confirm that this cutoff is permitted before submission.

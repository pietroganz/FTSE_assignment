# Financial and Time Series Econometrics: take-home assignment

Pietro Ganzerli, Pietro Menci and Gianluca Tisci. University of Bologna, A.Y. 2026/27.

We study the daily and weekly returns of Safran SA (`SAF.PA`) from 11 May 2005 to 18 December 2026: their empirical properties (Part 1), GARCH models with volatility and Value-at-Risk forecasts (Part 2), and a bootstrap confidence interval for the VaR (Part 3).

- **[Paper](paper/Ganzerli_Menci_Tisci_Assignment.pdf)**
- **[Use of AI](paper/Ganzerli_Menci_Tisci_Use_of_AI.pdf)**, with the [full log](USE_OF_AI.md)
- [Reasons for our choices](DECISIONS.md)

## Replicate the results

You need git and Python 3.14 (some pinned packages do not install on 3.15).

```bash
git clone https://github.com/pietroganz/FTSE_assignment.git
cd FTSE_assignment
python3.14 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-part2.txt
python -m unittest discover -s tests
```

Then run the scripts in this order:

```bash
# Part 1
python scripts/plot_safran.py
python scripts/analyze_safran_part1.py

# Part 2: estimation
python scripts/fit_part2_garch.py
python scripts/part2_news_impact.py
python scripts/compare_part2_models.py
python scripts/finalize_part2_models.py
python scripts/part2_weekly_ar_gjr.py
python scripts/part2_pnp_nic.py
python scripts/part2_bootstrap_diagnostics.py --output-dir bootstrap_check
python scripts/part2_bootstrap_acf_bands.py

# Part 2: forecasts and VaR, from the saved estimates
git restore results
python scripts/part2_forecasts.py
python scripts/part2_var.py
python scripts/part2_extreme_losses.py

# Part 3
python scripts/part3_bootstrap_var.py
python scripts/part3_figure.py
python scripts/part3_compare_bootstraps.py apply
python scripts/part3_compare_bootstraps.py simulate --samples 400 --reps 199   # about 85 minutes
python scripts/part3_text_checks.py
```

Apart from the long simulation, each script takes from a few seconds to about two minutes.

- **Compare with our numbers:** run `git diff results` before `git restore results`. Re-estimated values can differ slightly in the last digits.
- **Why `git restore results`:** the forecast and extreme-loss scripts check that their inputs match the saved estimates almost exactly, and stop if they do not.
- **From the submitted zip:** skip `git clone` and work in the `code` folder. Replace `git restore results` with a fresh copy of `results/` from the zip. `part2_bootstrap_acf_bands.py` (Figure 8) and its tests read the git history, so they need the clone: from the zip, expect one test error. The zip has the figures only as PDF.
- **One script only:** all intermediate results are saved, so any script also runs on its own in a fresh clone.

The prices are in `data/processed/`. `prepare_safran_returns.py --download` built them from Yahoo Finance; do not rerun it to replicate our numbers, because Yahoo can revise past prices.

## How the code works

Each script reads the data or the saved results of earlier scripts, and writes numbers to `results/` and figures to `figures/`. Random seeds are fixed.

| Script | What it does | In the paper |
| --- | --- | --- |
| `prepare_safran_returns.py` | Cleans the prices and computes daily and weekly log-returns | Data |
| `plot_safran.py` | Plots prices, returns and distributions | Figures 1, 2, 6 |
| `analyze_safran_part1.py` | Unit-root, autocorrelation, normality and tail analysis | Tables 1–4, Figures 3–5, 7 |
| `fit_part2_garch.py` | Fits GARCH(1,1) on the first two thirds of the sample | Starting point of Part 2 |
| `part2_news_impact.py` | First, binned news impact curves | Not shown |
| `compare_part2_models.py` | Compares GARCH, IGARCH, GJR and EGARCH with Gaussian innovations | Input to Table 5 |
| `finalize_part2_models.py` | Adds the Student-t versions and compares all models | Tables 5, 6, 8 |
| `part2_weekly_ar_gjr.py` | Fits the weekly AR(1)-GJR-t model | Tables 5, 6, 8 |
| `part2_pnp_nic.py` | Engle–Ng news impact curves | Figure 9 |
| `part2_bootstrap_diagnostics.py` | Bootstrap p-values for the residual tests | Table 7 |
| `part2_bootstrap_acf_bands.py` | Bootstrap bands for the residual autocorrelations | Figure 8 |
| `part2_forecasts.py` | Out-of-sample variance forecasts | Table 10, Figures 10, 11 |
| `part2_var.py` | VaR forecasts and backtests | Table 11, Figure 12 |
| `part2_extreme_losses.py` | Largest losses, standardized by conditional volatility | Table 9 |
| `part3_bootstrap_var.py` | Fixed-design residual bootstrap for the VaR | Table 13 |
| `part3_figure.py` | Plots the bootstrap distribution | Figure 13 |
| `part3_compare_bootstraps.py` | Compares bootstrap methods on Safran (`apply`) and on simulated data (`simulate`) | Tables 13, 14 |
| `part3_text_checks.py` | Computes other numbers quoted in the Part 3 text | Text |

`part2_volatility_models.py` and `part2_student_models.py` hold functions used by the Part 2 scripts. More detail on each script is in [docs/replication.md](docs/replication.md).

# Financial and Time Series Econometrics: take-home assignment

Pietro Ganzerli, Pietro Menci and Gianluca Tisci. University of Bologna, A.Y. 2026/27.

We study the returns of Safran SA (`SAF.PA`, Euronext Paris) from 11 May 2005 to 18 December 2026, at daily and weekly frequency: their empirical properties (Part 1), GARCH models with volatility and Value-at-Risk forecasts (Part 2), and a bootstrap confidence interval for the one-step VaR (Part 3).

## Start here

| Document | What it is |
| --- | --- |
| [Paper](paper/main.pdf) | The assignment, 15 pages |
| [Use of AI](paper/use_of_ai.pdf) | Short document on how we used AI |
| [USE_OF_AI.md](USE_OF_AI.md) | Full log of prompts, AI tasks and checks |
| [DECISIONS.md](DECISIONS.md) | Full log of our choices, with reasons and limitations |
| [Replication details](docs/replication.md) | Commands, outputs and conventions, script by script |

## Folders

| Folder | Contents |
| --- | --- |
| [`data/processed/`](data/processed) | Daily and weekly prices and returns, with source and cleaning notes |
| [`scripts/`](scripts) | All the Python code (`part2_volatility_models.py` and `part2_student_models.py` are helpers used by other scripts) |
| [`results/`](results) | Saved numbers, by part (`part1`, `part2`, `part3`) |
| [`figures/`](figures) | Figures: Part 1 at the top level, then `part2/` and `part3/` |
| [`paper/`](paper) | LaTeX sources and PDFs; `verification/` holds records of past checks on the paper |
| [`tests/`](tests) | Unit tests for Parts 2 and 3 |
| [`docs/`](docs) | Replication details |

## Where each table and figure comes from

Scripts are in `scripts/`, results in `results/`.

| Paper | Script | Saved results |
| --- | --- | --- |
| Figures 1, 2, 6 | `plot_safran.py` | from `data/processed/` |
| Figures 3, 4, 5, 7 | `analyze_safran_part1.py` | `part1/` |
| Tables 1–4 | `analyze_safran_part1.py` | `part1/unit_root_tests.csv`, `dependence_tests.csv`, `distribution_statistics.csv`, `five_largest_daily_losses.csv` |
| Tables 5, 6, 8 | `finalize_part2_models.py`; `part2_weekly_ar_gjr.py` for the weekly AR(1) model | `part2/final_comparison/`, `part2/weekly_ar_comparison/` |
| Table 7 | `part2_bootstrap_diagnostics.py` | `part2/bootstrap_diagnostics/comparison.csv` |
| Figure 8 | `part2_bootstrap_acf_bands.py` | `part2/bootstrap_acf_bands/` |
| Figure 9 | `part2_pnp_nic.py` | `part2/pnp_nic/` |
| Table 9 | `part2_extreme_losses.py` | `part2/extreme_losses/` |
| Table 10, Figures 10, 11 | `part2_forecasts.py` | `part2/forecasts/` |
| Table 11, Figure 12 | `part2_var.py` | `part2/var/` |
| Table 12 | written by hand (list of methods) | |
| Table 13 | `part3_bootstrap_var.py`, `part3_compare_bootstraps.py apply` | `part3/bootstrap_var/`, `part3/comparison/safran_intervals.csv` |
| Figure 13 | `part3_figure.py` | `part3/bootstrap_var/` |
| Table 14 | `part3_compare_bootstraps.py simulate` | `part3/comparison/coverage.csv` |

## Run the code

Python 3.11 or later, from the repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-part2.txt   # used for all parts
.venv/bin/python -m unittest discover -s tests              # checks the code, a few seconds
```

The scripts run in this order. Each reads the saved results of the earlier ones, so a single step can also be rerun alone.

1. **Data:** `prepare_safran_returns.py --download`
2. **Part 1:** `analyze_safran_part1.py`
3. **Part 2, models:** `fit_part2_garch.py`, `part2_news_impact.py`, `compare_part2_models.py`, `finalize_part2_models.py`, `part2_weekly_ar_gjr.py`, `part2_pnp_nic.py`
4. **Part 2, diagnostics:** `part2_bootstrap_diagnostics.py`, `part2_bootstrap_acf_bands.py`
5. **Part 2, forecasts and VaR:** `part2_forecasts.py`, `part2_var.py`, `part2_extreme_losses.py`
6. **Part 3:** `part3_bootstrap_var.py`, `part3_figure.py`, `part3_compare_bootstraps.py apply`, `part3_compare_bootstraps.py simulate`, `part3_text_checks.py`

Three things to know:

- The original Yahoo Finance file is not in the repository. A new download may differ slightly if Yahoo revises past prices, so to replicate our numbers skip step 1 and use `data/processed/`.
- `part2_bootstrap_acf_bands.py` reads its input from the Git history, so it needs a clone of the repository, not a ZIP download.
- The Table 14 simulation takes about 85 minutes.

To rebuild the paper: `cd paper && latexmk -pdf main.tex`.

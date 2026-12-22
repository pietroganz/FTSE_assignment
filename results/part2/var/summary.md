# Part II: one-step VaR

Use the selected models' saved one-step means and variances. Student-t quantiles are standardized to unit variance; FHS quantiles come only from training standardized residuals. Parameters and quantiles remain fixed. A breach is `r < return_threshold`; loss VaR is minus that threshold.

```bash
.venv/bin/python scripts/part2_var.py
.venv/bin/python -m unittest tests.test_part2_var -v
```

| Frequency/method | Tail | Expected | Observed | Rate | UC p | IND p | CC p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Daily t/FHS | 1% | 18.43 | 28 | 1.52% | **0.0374** | 0.0725 | **0.0227** |
| Daily t/FHS | 5% | 92.15 | 94 | 5.10% | 0.8437 | **0.0093** | **0.0334** |
| Weekly t/FHS (sparse) | 1% | 3.76 | 8 | 2.13% | 0.0561 | 0.5548 | 0.1339 |
| Weekly t | 5% | 18.80 | 19 | 5.05% | 0.9623 | 0.0720 | 0.1979 |
| Weekly FHS | 5% | 18.80 | 16 | 4.26% | 0.4970 | 0.1677 | 0.3090 |

Combined rows have identical breach sequences. N=1,843 daily and 376 weekly; bold p-values reject at 5%.

Daily conditional coverage rejects at both levels: too many 1% breaches and 5% clustering. Weekly 1% UC is borderline and sparse. FHS reduces weekly 5% breaches from 19 to 16.

UC is Kupiec on all N hits; Christoffersen IND/CC condition on the first hit. All actual tests are computable. Small expected transition cells weaken asymptotic calibration; nonrejection does not establish accuracy. Detailed conventions, sparse/boundary/NC flags and unchanged numerical results remain in the script, manifest, CSVs and DECISIONS.md.

VaR, variance forecasting, diagnostics and model selection all belong to Part II, which occupies five pages in total. No estimation or simulation is repeated for this editorial revision.

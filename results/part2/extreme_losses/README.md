# Part II: full-sample extreme losses

```bash
.venv/bin/python scripts/part2_extreme_losses.py
.venv/bin/python -m unittest tests.test_part2_extreme_losses -v
```

Rank the five most negative raw log returns separately over all 5,528 daily and 1,127 weekly observations. Concatenate saved selected-model training paths and all out-of-sample one-step paths, preserving fixed parameters and their original initialization. Use the saved pre-return variance, not its post-shock update: `sigma=sqrt(h)` and `z=(r-m)/sigma`. Weekly means include the AR term.

`extreme_losses.csv` records ranks, dates, actual closes, last information dates, returns, means, variances, conditional SDs, both standardizations and training/holdout status. Weekly dates are the original Friday labels; actual closes are retained separately. `table.tex` supplies the compact paper table.

The unconditional comparator is Part I's descriptive full-sample mean and sample SD (ddof=1), not the model-implied stationary variance. It is not used in the conditional filter. Conditional magnitudes shrink for all ten losses, but residuals as large as -5.44 daily and -4.81 weekly remain among these raw-return extremes. Training entries are retrospective fitted filters under the fixed training estimates/backcast, not genuine historical out-of-sample forecasts.

No model fitting, simulation or previous-output modification occurs. The manifest records lagged-recursion checks and fingerprints; the separate validation record includes independent processed-data rankings and variance forecasts using only observations preceding each loss. The paper remains ten pages, with all Part II on pages 6--10.

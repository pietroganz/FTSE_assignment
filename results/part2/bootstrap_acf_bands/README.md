# Selected-model bootstrap ACF reference bands

These are **95% pointwise parametric bootstrap reference bands with model re-estimation** for daily GJR-t and weekly AR(1)-GJR-t. They replace only the four paper-displayed z/z-squared shadings in the original comparison figures. Observed bars, layout, scales, styles, other candidate panels and absolute-residual rows are preserved. The comparison headers distinguish the remaining iid reference panels. Q-Q files and paper Q-Q panels are unchanged.

Reproduce from the repository root:

```bash
.venv/bin/python scripts/part2_bootstrap_acf_bands.py
.venv/bin/python -m unittest tests.test_part2_bootstrap_acf_bands -v
```

The script reads committed archives at `1845006711ff04a3118e58a0ada70e50fe879e74` directly through Git, even when working on main. It loads only the archived pure draw, simulation and diagnostic function definitions, never the optimization function or module body. Each original seed reconstructs its original return path; archived refitted decimal parameters reconstruct its residual filter. Both arch conditional-model fitting and scipy minimization are blocked during execution, with zero calls. Closed-form auxiliary regressions are used only to verify saved Engle-Ng statistics.

All 1,998 original return hashes match, including the failed daily slot. All 13,979 saved diagnostic statistics for the 1,997 valid fits match exactly. Daily ID 510 has no accepted refit; it remains in `reconstruction_checks.csv` and is not imputed or replaced. Quantiles therefore use **998 valid daily and 999 valid weekly** paths. Daily quantiles condition on successful refits, with the single unknown failure outcome disclosed.

For every lag 1--40 daily and 1--26 weekly, the bands are the raw empirical 0.025/0.975 quantiles of refitted standardized-residual and squared-standardized-residual ACFs. Lag zero is excluded; values are not recentered, symmetrized or shifted around the observed ACF. NumPy's explicit `method="linear"` (interpolated order statistics) is used. Connecting adjacent integer-lag endpoints only draws the shaded area.

Each frequency directory contains `bands.csv` (observed ACF, endpoints and counts), `acf_samples.npz` (numeric ACF matrices and original valid replication IDs) and `reconstruction_checks.csv` (all assigned IDs, hash checks and diagnostic errors). The manifest records source/input hashes, software, optimizer-call counts and unchanged axes. Independent order-statistic, C-filter/direct-ACF and pixel checks are in `validation.json`; paper preservation checks are in `paper/verification/bootstrap_acf_verification.json`.

These are finite-replication, fitted-model reference envelopes. They incorporate the model re-estimation already performed in the archived bootstrap; they are not simultaneous confidence bands or protection against arbitrary heteroskedasticity, dependence or innovation-law misspecification. Multiple displayed lags can exceed pointwise bands without a corresponding global rejection. Existing Ljung-Box/Engle-Ng statistics, p-values, parameter estimates and model selection remain unchanged. No optimization, original-data/holdout access or new bootstrap draw IDs are used.

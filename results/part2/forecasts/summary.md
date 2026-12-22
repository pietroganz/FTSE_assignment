# Part II: fixed-parameter out-of-sample variance forecasts

Run from the repository root:

```bash
.venv/bin/python scripts/part2_forecasts.py
.venv/bin/python -m unittest tests.test_part2_forecasts -v
```

The selected daily constant-mean GJR-t and weekly AR(1)-GJR-t parameters are reused exactly. Daily estimation ends on 2019-10-09 (3,685 returns), weekly estimation on 2019-10-04 (751 returns). No estimation, simulation, model search, tuning, parameter update or original-data change is performed. The current request explicitly authorizes first use of the reserved holdouts for forecast evaluation; earlier selection JSON files remain historical records.

Starting from the last saved training innovation/variance, compute the next variance before observing its return. After observation, update the innovation using daily `epsilon=r-mu`, or weekly `epsilon=r-c-phi*r_previous`, then continue. Weekly one-step return variance equals innovation variance because its AR mean is known at the origin; do not divide it by `1-phi^2` or add an AR unconditional variance term.

Daily horizons use `h(origin,1)=omega+(alpha+gamma*1{epsilon_origin<0})*epsilon_origin^2+beta*h_origin`. For subsequent horizons use `h(origin,j)=omega+(alpha+beta+gamma/2)*h(origin,j-1)`, since standardized Student innovations are symmetric with unit variance. Daily h.5 forecasts the variance of the fifth future daily return, **not** five-day cumulative variance. Outputs retain h.1 through h.5, origin and target dates. All 1,843 one-step targets and 1,839 observable fifth-session targets are evaluated; the final four five-step targets lie beyond the dataset and remain explicitly unscored. The 24 zero daily squared returns are retained.

For each out-of-sample weekly interval `(date_t,date_t_plus_k]`, verify that the actual daily observations number k and their log-return sum reproduces the saved weekly return. Realized variance is the requested raw `RV=sum(r_daily^2)`, not the squared weekly return. At the common preceding trading close, sum **the same-origin** daily h.1 through h.k. Do not sum successively updated one-step forecasts, multiply h.1 by five, insert zero returns for holidays or add conditional means squared to a variance forecast. Under the daily model's constant mean and martingale-difference innovations, conditional cross-covariances vanish, so this sum is the model-implied variance of the aggregated return.

The week ending 2019-10-11 has origin 2019-10-04, before the daily estimation cutoff. Keep its weekly forecast in the CSV and flag it as excluded from the common comparison. Both filters still update through it. The comparison uses **375 weeks, 2019-10-18 to 2026-12-18**: 345 five-session weeks, 26 four-session weeks and four three-session weeks. Actual preceding closes, including Thursday holiday closes, determine origins. Only the known session calendar determines the horizon; target returns enter solely as realized outcomes and later state updates.

| Forecast | Target | N | MSE | QLIKE |
| --- | --- | ---: | ---: | ---: |
| Daily GJR-t, h.1 | Daily squared return | 1,843 | 5.306472e-6 | -7.009432 |
| Daily GJR-t, h.5 | Daily squared return | 1,839 | 6.297941e-6 | -6.911433 |
| Daily GJR-t, sum h.1:h.k | Weekly realized variance | 375 | 5.283748e-5 | -5.385497 |
| Weekly AR(1)-GJR-t, h.1 | Weekly realized variance | 375 | 6.348096e-5 | -5.327024 |

MSE is `mean((RV-f)^2)` in decimal-return fourth-power units. QLIKE is `mean(log(f)+RV/f)`, omitting target-only constants; negative values are valid and lower is better. This form keeps zero daily proxies without flooring, deleting or replacing them. Within a strictly positive common target set its ranking equals that of `RV/f-log(RV/f)-1`. Only the last two rows compare models at the same frequency, target, origins and dates. Daily horizon rows use their own observable targets; cross-frequency loss levels should not be ranked.

Aggregating daily forecasts reduces weekly MSE by **16.8%** and QLIKE by **0.05847** relative to the weekly model in this sample. Both respond to the 2020 volatility episode but miss the onset of the largest shocks; the five-step daily response arrives later when plotted by target date. This is a descriptive forecast comparison, not a significance claim or a reason to revise the Part II selections.

Raw squared daily returns are a noisy, low-frequency proxy, not intraday realized variance or latent variance. Nonzero predictable means and within-week return dependence can separate this proxy's expectation from weekly conditional return variance, particularly under a different-frequency AR model. Proxy-robust loss rankings require conditional unbiasedness and suitable moments, which are not guaranteed here. Daily fitted infinite fourth return moments also limit population-MSE/inference arguments; QLIKE is less dominated by absolute variance errors but has its own regularity requirements. Parameter uncertainty, structural change and formal equal-predictive-accuracy tests are outside this fixed-parameter exercise. No annualization, uncertainty bands, additional candidates or further analysis is added.

`forecast_comparison.csv` is the single numerical comparison table. `daily_forecasts.csv` and `weekly_forecasts.csv` contain origins, targets, forecasts, realized proxies, per-observation losses and exclusion flags. `daily_updated_filter.csv` and `weekly_updated_filter.csv` expose the causal state updates. Exactly two PDF/PNG figure pairs are saved under `figures/part2/forecasts/`. The manifest records fixed parameters, fingerprints, software, alignment, zero optimizer/simulation calls and references; `validation.json` records actual independent checks. Rerunning the numerical script preserves this narrative and the separate validation record. Forecasting is part of Part II; this exercise does not start Part III.

Sources consulted: [arch analytical forecasting and alignment](https://arch.readthedocs.io/en/stable/univariate/forecasting.html), installed arch 9.0.0 analytic GARCH source, and [Patton (2011)](https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf) on imperfect-proxy evaluation. The online arch stable page identifies version 7.2.0; the installed engine was checked separately.

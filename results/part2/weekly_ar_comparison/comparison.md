# Weekly AR extension: numerical comparison

751 training returns, 2005-05-20 to 2019-10-04; fixed presample return r_0=0. Parameter parentheses are robust SEs. All dimensional quantities use decimal returns. Diagnostic p-values are preliminary; simulation cells are median [2.5%,97.5%] with parameters fixed.

| Quantity / criterion | Constant-mean GJR-t | AR(1)-GJR-t |
| --- | ---: | ---: |
| c | 0.004163097 (0.0013) | 0.004933174 (0.00133) |
| phi | 0 (imposed) | -0.1127259 (0.0365) |
| omega | 3.633166e-05 (1.75e-05) | 3.62362e-05 (1.74e-05) |
| alpha[1] | 0.01164006 (0.0158) | 0.01530682 (0.0148) |
| gamma[1] | 0.1152834 (0.0409) | 0.1087876 (0.039) |
| beta[1] | 0.9076625 (0.0231) | 0.9062988 (0.0234) |
| nu | 8.424287 (2.39) | 8.153433 (2.25) |
| Long-run mean | 0.004163097 | 0.004433413 (SE 0.00117) |
| Log likelihood | 1370.6493935 | 1375.3256615 |
| 1. AIC | -2729.298787 | -2736.651323 |
| 2. BIC | -2701.570353 | -2704.301483 |
| AR robust normal p-value | -- | 0.0020134 |
| GJR persistence | 0.9769443 | 0.9759994 |
| Unconditional RETURN variance | 0.001575819 | 0.001529234 |
| Finite fourth RETURN moment | True | True |
| 3. LB standardized residual p at 12 | 0.0597 | 0.23559 |
| 3. LB squared residual p at 12 | 0.018101 | 0.021893 |
| 3. ARCH-LM p at 12 | 0.01357 | 0.019856 |
| 3. Engle-Ng joint p | 0.57848 | 0.34565 |
| 3. Standardized residual ACF(1) | -0.082208 | 0.021081 |
| 3. Residual lag-one HAC p | 0.015657 | 0.53721 |
| 3. Fitted-t PIT KS distance | 0.025237 | 0.027868 |
| 4. Original NIC weighted MSE | 6.753222e-07 | 6.836734e-07 |
| 4. Original NIC unweighted MSE | 8.424461e-06 | 8.616097e-06 |
| 4. Mean-adjusted second-moment weighted MSE | 6.753259e-07 | 7.40068e-07 |
| 4. Mean-adjusted second-moment unweighted MSE | 8.424594e-06 | 1.002702e-05 |
| Optimizer converged | True | True |
| 5. return_acf_1; observed -0.096115 | -0.0013019 [-0.085386,0.090094] | -0.11311 [-0.19521,-0.023221] |
| 5. max_abs_return_acf; observed 0.097149 | 0.081834 [0.046946,0.14897] | 0.11943 [0.069743,0.19848] |
| 5. abs_return_acf_1; observed 0.17923 | 0.13458 [0.019459,0.31487] | 0.13551 [0.030715,0.31125] |
| 5. sample_pearson_kurtosis; observed 6.0061 | 5.2856 [3.6611,14.085] | 5.2414 [3.65,13.927] |
| 5. leverage_correlation_1; observed -0.1271 | -0.046425 [-0.1527,0.054377] | -0.053183 [-0.15422,0.046207] |
| 5. abs_return_acf_horizon; observed 0.21399 | 0.087598 [-0.022311,0.2554] | 0.084602 [-0.018747,0.24409] |

The AR intercept c is not the long-run mean c/(1-phi). Innovation variance/kurtosis are stored separately from return moments; return kurtosis is not calculated using an iid AR formula. Conventional nu=0 Wald tests are omitted. Fixed-state NIC curves are not used in either loss. Mean-adjusted bin values average h_t+(m_t-mu_reference)^2 over the unchanged original bins.

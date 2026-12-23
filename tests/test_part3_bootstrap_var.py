"""Variance filter, QML fit, fixed-design resampling and interval definitions."""

import unittest

import numpy as np
from arch import arch_model
from scipy.optimize import approx_fprime

from scripts.part3_bootstrap_var import (
    LEVELS,
    bootstrap,
    bootstrap_draw,
    empirical_quantile,
    estimate,
    initial_variance,
    intervals,
    load_returns,
    objective,
    variance_path,
)


def simulate(n, seed, theta=(0.05, 0.08, 0.90)):
    rng = np.random.default_rng(seed)
    omega, alpha, beta = theta
    x, h = np.empty(n), omega / (1 - alpha - beta)
    for t in range(n):
        x[t] = np.sqrt(h) * rng.standard_normal()
        h = omega + alpha * x[t] ** 2 + beta * h
    return x


class PartIIIBootstrapTests(unittest.TestCase):
    def test_variance_path_matches_explicit_recursion(self):
        x, theta, start = simulate(200, 1), (0.03, 0.1, 0.85), 0.7
        h = [theta[0] + (theta[1] + theta[2]) * start]
        for value in x:
            h.append(theta[0] + theta[1] * value**2 + theta[2] * h[-1])
        np.testing.assert_allclose(variance_path(theta, x**2, start), h, rtol=1e-12)

    def test_gradient_matches_finite_differences_with_distinct_numerator(self):
        x, y = simulate(400, 2), simulate(400, 3)
        theta = np.array([0.04, 0.07, 0.88])
        args = (y**2, x**2, 0.9)
        numeric = approx_fprime(theta, lambda t: objective(t, *args)[0], 1e-7)
        np.testing.assert_allclose(
            objective(theta, *args)[1], numeric, rtol=1e-4, atol=1e-5
        )

    def test_safran_fit_and_forecast_match_arch(self):
        _, _, x, _ = load_returns()
        est = estimate(x)
        fit = arch_model(x, mean="Zero", vol="GARCH", rescale=False).fit(
            disp="off",
            backcast=initial_variance(x),
            options={"ftol": 1e-12, "maxiter": 2000},
        )
        np.testing.assert_allclose(est["theta"], fit.params, rtol=1e-3)
        forecast = np.sqrt(fit.forecast(horizon=1).variance.iloc[-1, 0])
        self.assertAlmostEqual(est["sigma_next"], forecast, places=3)
        self.assertAlmostEqual(np.mean(est["z"] ** 2), 1, places=3)

    def test_empirical_quantile_is_an_order_statistic(self):
        z = np.random.default_rng(4).permutation(np.arange(1.0, 201.0))
        np.testing.assert_array_equal(empirical_quantile(z), [2.0, 10.0])

    def test_draw_keeps_observed_volatility_path(self):
        """With z* = z in the original order, theta* and VaR* must equal the estimates."""
        x = simulate(1500, 5)
        est = estimate(x)

        class Identity:
            def choice(self, z, size, replace):
                assert replace and size == len(z)
                return z

        draw = bootstrap_draw(Identity(), x**2, est)
        np.testing.assert_allclose(draw[:3], est["theta"], rtol=1e-3)
        np.testing.assert_allclose(draw[-len(LEVELS) :], est["var"], rtol=1e-3)

    def test_draws_are_reproducible_and_var_is_minus_sigma_times_quantile(self):
        x = simulate(1000, 6)
        est = estimate(x)
        first, failed = bootstrap(x, est, 8, 1)
        second, _ = bootstrap(x, est, 8, 1)
        np.testing.assert_array_equal(first, second)
        self.assertEqual(len(first) + failed, 8)
        for p in LEVELS:
            np.testing.assert_allclose(
                first[f"var_{p:g}"], -first.sigma_next * first[f"xi_{p:g}"]
            )

    def test_interval_definitions_on_a_skewed_sample(self):
        draws = np.arange(101.0)
        result = intervals(30.0, draws, 0.90)
        np.testing.assert_allclose(result["reversed_tails"], (5, 95))
        np.testing.assert_allclose(result["basic"], (-35, 55))

    def test_samples(self):
        first, last, x, mean = load_returns()
        self.assertEqual(
            (first, last, len(x), mean), ("2005-05-12", "2026-12-18", 5528, 0.0)
        )
        _, last, x, mean = load_returns("train", demean=True)
        self.assertEqual((last, len(x)), ("2019-10-09", 3685))
        self.assertAlmostEqual(x.mean(), 0)
        self.assertNotEqual(mean, 0)


if __name__ == "__main__":
    unittest.main()

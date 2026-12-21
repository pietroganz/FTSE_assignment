"""Meaningful restriction, unit, moment, timing and NIC-weight checks."""

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy import integrate

from scripts.compare_part2_models import compare_nic, simulate_paths
from scripts.part2_volatility_models import (
    IGARCH11, NORMAL_ABS_MEAN, decimal_parameters, fixed_nic,
    gaussian_properties, log_mgf_egarch,
)


class ComparisonTests(unittest.TestCase):
    def test_exact_igarch_restriction_and_hand_calculated_recursion(self):
        process = IGARCH11()
        self.assertEqual(process.num_params, 2)
        self.assertEqual(process.parameter_names(), ["omega", "alpha[1]"])
        h = np.empty(3)
        process.compute_variance(np.array([.1, .1]), np.array([.2, -.3, .1]), h,
                                 1., np.tile([1e-12, 1e12], (3, 1)))
        np.testing.assert_allclose(h, [1.1, 1.094, 1.0936], atol=1e-14)

    def test_restricted_covariance_has_no_independent_beta(self):
        fit = SimpleNamespace(params=pd.Series([.1, .02, .1], index=["mu", "omega", "alpha[1]"]),
                              param_cov=pd.DataFrame(np.diag([.04, .01, .003])))
        p, table, info = decimal_parameters("IGARCH", fit)
        self.assertEqual(p["alpha[1]"] + p["beta[1]"], 1.)
        cov = np.asarray(info["reported_covariance_decimal"])
        self.assertAlmostEqual(cov[2, 2] + cov[3, 3] + 2 * cov[2, 3], 0.)
        self.assertEqual(len(info["free_parameter_names"]), 3)
        self.assertTrue(table.loc[table.parameter == "beta[1]", "derived_parameter"].iloc[0])

    def test_egarch_unit_conversion_and_covariance_cross_term(self):
        scaled = {"mu": .1, "omega": .02, "alpha[1]": .15, "gamma[1]": -.05, "beta[1]": .92}
        fit = SimpleNamespace(params=pd.Series(scaled), param_cov=pd.DataFrame(np.eye(5) * .01))
        decimal, _, info = decimal_parameters("EGARCH", fit)
        cov = np.asarray(info["reported_covariance_decimal"])
        derivative = 2 * np.log(100.)
        self.assertAlmostEqual(cov[1, 1], .01 * (1 + derivative**2))
        self.assertAlmostEqual(cov[1, 4], .01 * derivative)
        x = np.array([-.02, 0., .03])
        np.testing.assert_allclose(fixed_nic("EGARCH", decimal, x, .0004),
                                   fixed_nic("EGARCH", scaled, 100 * x, 4.) / 10000,
                                   rtol=1e-13)

    def test_igarch_strict_stationarity_does_not_imply_finite_variance(self):
        p = {"mu": 0., "omega": 1e-6, "alpha[1]": .1, "beta[1]": .9}
        properties = gaussian_properties("IGARCH", p)
        self.assertTrue(properties["strict_stationarity_gaussian"])
        self.assertFalse(properties["covariance_stationarity_gaussian"])
        self.assertFalse(properties["fourth_moment_gaussian"])
        self.assertIsNone(properties["unconditional_variance_gaussian"])

    def test_asymmetric_moment_formula_hand_calculation(self):
        p = {"mu": 0., "omega": .00003, "alpha[1]": 0., "gamma[1]": .2, "beta[1]": .6}
        properties = gaussian_properties("GJR", p)
        self.assertAlmostEqual(properties["persistence_measure"], .7)
        self.assertAlmostEqual(properties["fourth_moment_coefficient_gaussian"], .54)
        self.assertAlmostEqual(properties["unconditional_variance_gaussian"], .0001)
        self.assertAlmostEqual(properties["unconditional_pearson_kurtosis_gaussian"], 3 * .51 / .46)

    def test_egarch_constant_variance_special_case_and_mgf(self):
        p = {"mu": 0., "omega": -.2, "alpha[1]": 0., "gamma[1]": 0., "beta[1]": .8}
        properties = gaussian_properties("EGARCH", p)
        self.assertAlmostEqual(properties["unconditional_variance_gaussian"], np.exp(-1.))
        self.assertAlmostEqual(properties["unconditional_pearson_kurtosis_gaussian"], 3.)
        for t in [-2., 1.3, 1e-7]:
            def integrand(z):
                return np.exp(t * (.2 * (abs(z) - NORMAL_ABS_MEAN) - .1 * z) - .5 * z**2) / np.sqrt(2 * np.pi)
            expected = integrate.quad(integrand, -np.inf, np.inf, epsabs=1e-12)[0]
            self.assertAlmostEqual(log_mgf_egarch(t, .2, -.1), np.log(expected), places=11)

    def test_nic_uses_same_pairs_count_weights_and_fitted_bin_means(self):
        pairs = pd.DataFrame({"epsilon_lag": [-.2, .2, 1.2]})
        bins = pd.DataFrame({"bin_width": [1., 1.], "bin_id": [0, 1], "bin_left": [-.5, .5],
                             "bin_right": [.5, 1.5], "right_endpoint_inclusive": [False, True],
                             "bin_midpoint": [0., 1.], "n_obs": [2, 1],
                             "empirical_mean_epsilon_t_squared": [2., 4.], "conventional_se": [.2, np.nan]})
        p = {"mu": .1, "omega": .01, "alpha[1]": .1, "beta[1]": .8}
        averages, distances = compare_nic("GARCH", p, np.array([.2, 1., 3., 6.]), 0., pairs, bins, 1.)
        np.testing.assert_array_equal(averages.model_bin_average, [2., 6.])
        self.assertAlmostEqual(distances.weighted_mse.iloc[0], 4 / 3)
        self.assertAlmostEqual(distances.unweighted_mse.iloc[0], 2.)
        np.testing.assert_allclose(averages.common_center_second_moment_bin_average, [2.01, 6.01])

    def test_simulation_uses_lagged_shock_and_explicit_initial_variance(self):
        z = np.array([[1., -1.], [2., 0.], [0., .5]])
        p = {"mu": .1, "omega": .1, "alpha[1]": .1, "beta[1]": .8}
        paths = simulate_paths("GARCH", p, z, 1., burn=0)
        np.testing.assert_allclose(paths, [[1., -1.], [2., 0.], [0., .5 * np.sqrt(.9)]], rtol=1e-13)
        np.testing.assert_allclose(simulate_paths("GARCH", p, z, 1., burn=1), paths[1:])


if __name__ == "__main__":
    unittest.main()

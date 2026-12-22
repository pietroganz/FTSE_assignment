"""NIC boundary, standard-error, model-average and saved-sample safeguards."""

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.part2_news_impact import ROOT, bin_pairs, mirrored_bins, read_baseline


class NewsImpactTests(unittest.TestCase):
    def setUp(self):
        self.params = {"mu": 0.0, "omega": 0.1, "alpha[1]": 0.2, "beta[1]": 0.5}
        x = np.array([-2.5, -1.5, -0.5, 0.0, 0.5, 1.5, 2.5])
        h_lag = np.arange(1.0, 8.0)
        self.pairs = pd.DataFrame({
            "epsilon_lag": x, "epsilon_t_squared": [4., 9., 1., 3., 5., 2., 8.],
            "h_lag": h_lag, "model_conditional_variance": 0.1 + 0.2 * x**2 + 0.5 * h_lag,
        })

    def test_symmetric_bins_and_exact_boundary_allocation(self):
        bins = bin_pairs(self.pairs, self.params, 2.0, 1.0, minimum_count=2)
        np.testing.assert_array_equal(bins.bin_id, [-2, -1, 0, 1, 2])
        np.testing.assert_array_equal(bins.n_obs, [1, 1, 2, 1, 2])
        np.testing.assert_allclose(bins.bin_left, -bins.bin_right.iloc[::-1].to_numpy())
        self.assertEqual(int(bins.n_obs.sum()), 7)
        self.assertTrue(bins.right_endpoint_inclusive.iloc[-1])
        self.assertFalse(bins.right_endpoint_inclusive.iloc[:-1].any())

    def test_sample_se_two_se_bars_and_singletons(self):
        bins = bin_pairs(self.pairs, self.params, 2.0, 1.0, minimum_count=2).set_index("bin_id")
        # The zero bin contains squared innovations 1 and 3: mean=2, SE=1.
        self.assertEqual(bins.loc[0, "empirical_mean_epsilon_t_squared"], 2.0)
        self.assertAlmostEqual(bins.loc[0, "conventional_se"], 1.0)
        self.assertAlmostEqual(bins.loc[0, "error_bar_lower"], 0.0)
        self.assertAlmostEqual(bins.loc[0, "error_bar_upper"], 4.0)
        self.assertTrue(np.isnan(bins.loc[-2, "conventional_se"]))
        self.assertEqual(bins.loc[-2, "flag"], "singleton_no_se")
        empty = bin_pairs(self.pairs.iloc[[0, -1]], self.params, 2.0, 1.0)
        self.assertEqual(int((empty.n_obs == 0).sum()), 3)
        self.assertTrue(empty.loc[empty.n_obs == 0, "empirical_mean_epsilon_t_squared"].isna().all())

    def test_bin_average_uses_observed_squared_news_and_lagged_states(self):
        bins = bin_pairs(self.pairs, self.params, 2.0, 1.0).set_index("bin_id")
        # Last bin: x=1.5,2.5; mean(x^2)=4.25, mean(h_lag)=6.5.
        self.assertAlmostEqual(bins.loc[2, "fixed_h_nic_at_midpoint"], 1.9)
        self.assertAlmostEqual(bins.loc[2, "fixed_h_nic_bin_average"], 1.95)
        self.assertAlmostEqual(bins.loc[2, "model_bin_average"], 4.2)
        self.assertAlmostEqual(bins.loc[2, "within_bin_curvature_effect"], 0.05)
        self.assertAlmostEqual(bins.loc[2, "lag_variance_state_effect"], 2.25)

    def test_mirrored_bins_compare_matching_magnitudes(self):
        bins = bin_pairs(self.pairs, self.params, 2.0, 1.0, minimum_count=2)
        mirrors = mirrored_bins(bins)
        np.testing.assert_array_equal(mirrors.absolute_midpoint, [1., 2.])
        np.testing.assert_array_equal(mirrors.negative_n, [1, 1])
        np.testing.assert_array_equal(mirrors.positive_n, [1, 2])
        np.testing.assert_array_equal(mirrors.empirical_negative_minus_positive, [4., -1.])

    def test_saved_training_alignment_and_no_boundary_pair(self):
        for frequency, n, first_target, last_target in [
            ("daily", 3684, "2005-05-13", "2019-10-09"),
            ("weekly", 750, "2005-05-27", "2019-10-04"),
        ]:
            with self.subTest(frequency=frequency):
                pairs, params, h_star, summary = read_baseline(ROOT / "results" / "part2" / frequency, frequency)
                self.assertEqual(len(pairs), n)
                self.assertEqual(pairs.date.iloc[0], first_target)
                self.assertEqual(pairs.date.iloc[-1], last_target)
                self.assertEqual(len(pairs), summary["n_train"] - 1)
                self.assertGreater(h_star, 0)

    def test_extra_saved_observation_and_stale_parameters_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary)
            for name in ("parameters.csv", "model_summary.json", "training_fitted.csv"):
                shutil.copyfile(ROOT / "results" / "part2" / "daily" / name, destination / name)
            fitted = pd.read_csv(destination / "training_fitted.csv", float_precision="round_trip")
            pd.concat([fitted, fitted.iloc[[-1]]]).to_csv(destination / "training_fitted.csv", index=False)
            with self.assertRaisesRegex(ValueError, "training sample"):
                read_baseline(destination, "daily")
            fitted.to_csv(destination / "training_fitted.csv", index=False)
            parameters = pd.read_csv(destination / "parameters.csv", float_precision="round_trip")
            parameters.loc[parameters.parameter == "mu", "estimate"] += 0.001
            parameters.to_csv(destination / "parameters.csv", index=False)
            with self.assertRaises(AssertionError):
                read_baseline(destination, "daily")


if __name__ == "__main__":
    unittest.main()

"""Resampling schemes used in the Part III bootstrap comparison."""

import unittest

import numpy as np

from scripts import part3_bootstrap_var as core
from scripts.part3_compare_bootstraps import (
    INNOVATIONS, SAFRAN_METHODS, bootstrap_var, draw_blocks, draw_tail, innovation_law,
    interval_score, method_intervals, pareto_tail_law, recursive_returns, subsample_length, tail_quantile,
)


class PartIIIComparisonTests(unittest.TestCase):
    def test_recursive_design_rebuilds_the_original_returns(self):
        """Feeding the residuals back in order must return the observed data."""
        _, _, x, _ = core.load_returns()
        est = core.estimate(x)
        rebuilt = recursive_returns(est["z"][:, None], est["theta"], est["start"])
        np.testing.assert_allclose(rebuilt[:, 0], x, rtol=1e-9, atol=1e-10)

    def test_blocks_are_consecutive_and_circular(self):
        z = np.arange(1000)
        out = draw_blocks(z, np.random.default_rng(1), 3, length=10)
        self.assertEqual(out.shape, (1000, 3))
        steps = np.diff(out.reshape(100, 10, 3), axis=1) % 1000
        self.assertTrue((steps == 1).all())

    def test_tail_law_quantiles_and_unit_variance(self):
        rng = np.random.default_rng(2)
        law = pareto_tail_law(rng.standard_t(8, 5000) * np.sqrt(6 / 8))
        sample = draw_tail(law, rng, 4_000_000)
        self.assertAlmostEqual(np.mean(sample**2), 1, delta=0.01)
        for p in core.LEVELS:
            self.assertAlmostEqual(np.quantile(sample, p), tail_quantile(law, p), delta=0.01)

    def test_methods_run_and_bootstrap_truth_equals_estimate_except_for_tail(self):
        x = np.random.default_rng(3).standard_t(6, 1200)
        est = core.estimate(x)
        for method in SAFRAN_METHODS:
            draws, truth, failed = bootstrap_var(method, x, est, 6, np.random.default_rng(4))
            self.assertEqual(draws.shape, (6 - failed, 2))
            if method != "tail":
                np.testing.assert_array_equal(truth, est["var"])
            for result in method_intervals(method, est, draws, truth):
                for low, high in result.values():
                    self.assertLess(low, high)

    def test_innovation_laws_have_unit_variance_and_stated_quantiles(self):
        for name in INNOVATIONS:
            sample, quantile = innovation_law(name)
            z = sample(np.random.default_rng(5), 4_000_000)
            self.assertAlmostEqual(z.mean(), 0, delta=0.005)
            self.assertAlmostEqual(np.mean(z**2), 1, delta=0.05)
            np.testing.assert_allclose(np.quantile(z, core.LEVELS), quantile, rtol=0.01)

    def test_subsample_length_and_interval_follow_the_paper(self):
        self.assertEqual([subsample_length(n) for n in (1000, 5000)], [155, 416])
        draws = np.column_stack([np.arange(101.0), np.arange(101.0)])
        result = method_intervals("subsample", {"var": np.array([50.0, 40.0])}, draws, None, 0.9)
        np.testing.assert_allclose(result[0]["subsample"], (-45, 45))
        np.testing.assert_allclose(result[1]["subsample"], (-55, 35))

    def test_interval_score_adds_a_penalty_only_when_missing(self):
        self.assertAlmostEqual(interval_score(1, 3, 2), 2)
        self.assertAlmostEqual(interval_score(1, 3, 3.5), 2 + 40 * 0.5)


if __name__ == "__main__":
    unittest.main()

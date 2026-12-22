"""Fixed training quantiles, signed VaR, likelihoods and sparse edge cases."""

import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import numpy as np
import pandas as pd
from arch.univariate import StudentsT
from arch.univariate.base import ARCHModel

from scripts.part2_var import (
    ROOT, bernoulli_loglik, coverage_backtests, fixed_quantiles,
    load_saved_inputs, make_var_forecasts, output_guard,
)


class PartIIVaRTests(unittest.TestCase):
    def test_parametric_quantiles_match_arch_unit_variance_distribution(self):
        z = np.linspace(-3, 3, 101)
        for nu in [5.530359939944603, 8.15343259032012]:
            table = fixed_quantiles(z, nu)
            q = table[table.method == "Student-t"].innovation_quantile.to_numpy()
            np.testing.assert_allclose(q, StudentsT().ppf([.01, .05], [nu]), rtol=1e-14)
            self.assertLess(q[0], q[1])

    def test_empirical_quantile_interpolation_uses_unadjusted_training_z(self):
        z = np.array([-4., -1., 0., 2., 8.])
        original = z.copy()
        table = fixed_quantiles(z, 8.)
        fhs = table[table.method == "FHS"].innovation_quantile.to_numpy()
        # Linear interpolation at (n-1)*alpha: no centring, normalization or tail fit.
        np.testing.assert_allclose(fhs, [-3.88, -3.4], rtol=0, atol=1e-14)
        np.testing.assert_array_equal(z, original)

    def test_loss_sign_strict_exceedance_and_no_future_outcome_use(self):
        saved = pd.DataFrame({"origin": pd.to_datetime(["2020-01-03", "2020-01-06"]),
                              "target": pd.to_datetime(["2020-01-06", "2020-01-07"]),
                              "return": [-.03, -.04], "conditional_mean": [.01, .01], "h_t": [.0004, .0004]})
        q = pd.DataFrame({"method": ["test"], "alpha": [.05], "innovation_quantile": [-2.]})
        a = make_var_forecasts(saved, q)
        np.testing.assert_allclose(a.return_quantile, [-.03, -.03])
        np.testing.assert_allclose(a.VaR_loss_decimal, [.03, .03])
        self.assertEqual(a.exceedance.tolist(), [False, True])
        changed = saved.copy(); changed["return"] = [-20., 30.]
        b = make_var_forecasts(changed, q)
        np.testing.assert_array_equal(a.return_quantile, b.return_quantile)
        self.assertEqual(len(a), len(saved))
        # VaR is a signed loss quantile, not artificially floored at zero.
        saved["conditional_mean"] = 1.
        self.assertTrue((make_var_forecasts(saved, q).VaR_loss_decimal < 0).all())

    def test_hand_calculated_full_and_transition_likelihoods(self):
        h = [0, 0, 1, 1, 0, 1, 0, 0]
        result = coverage_backtests(h, .1)
        self.assertEqual([result[k] for k in ["n00", "n01", "n10", "n11"]], [2, 2, 2, 1])
        ll_null_full = 5*math.log(.9)+3*math.log(.1)
        ll_iid_full = 5*math.log(5/8)+3*math.log(3/8)
        ll_markov = 4*math.log(.5)+2*math.log(2/3)+math.log(1/3)
        ll_iid_trans = 4*math.log(4/7)+3*math.log(3/7)
        ll_null_trans = 4*math.log(.9)+3*math.log(.1)
        self.assertAlmostEqual(result["LR_UC"], 2*(ll_iid_full-ll_null_full))
        self.assertAlmostEqual(result["LR_IND"], 2*(ll_markov-ll_iid_trans))
        self.assertAlmostEqual(result["LR_CC"], 2*(ll_markov-ll_null_trans))
        self.assertAlmostEqual(result["LR_CC"], result["LR_IND"]+result["LR_UC_transition"])
        self.assertNotAlmostEqual(result["LR_CC"], result["LR_IND"]+result["LR_UC"])

    def test_independence_uses_order_not_only_total_hits(self):
        a = coverage_backtests([0, 0, 1, 1, 0, 1, 0, 0], .1)
        b = coverage_backtests([0, 0, 0, 0, 1, 1, 1, 0], .1)
        self.assertEqual(a["LR_UC"], b["LR_UC"])
        self.assertNotAlmostEqual(a["LR_IND"], b["LR_IND"])

    def test_boundary_coverage_and_noncomputable_independence_are_explicit(self):
        zero = coverage_backtests(np.zeros(20), .01)
        one = coverage_backtests(np.ones(20), .01)
        self.assertAlmostEqual(zero["LR_UC"], -40*math.log(.99))
        self.assertAlmostEqual(one["LR_UC"], -40*math.log(.01))
        self.assertEqual(bernoulli_loglik(0, 20, 0.), 0.)
        self.assertEqual(bernoulli_loglik(20, 20, 1.), 0.)
        for hits in [np.zeros(20), np.ones(20), [0], [0, 0, 0, 1], [1, 0, 0, 0]]:
            result = coverage_backtests(hits, .01)
            self.assertTrue(np.isfinite(result["LR_UC"]))
            for test in ["IND", "CC"]:
                self.assertEqual(result[f"{test}_status"], "not_computable")
                self.assertTrue(np.isnan(result[f"p_{test}"]))
                self.assertIsNone(result[f"reject_{test}_5pct"])
            self.assertTrue(result["noncomputable_reason"])

    def test_single_zero_transition_cell_is_retained_and_flagged(self):
        result = coverage_backtests([0, 1, 0, 0, 1, 0], .01)
        self.assertEqual(result["n11"], 0)
        self.assertTrue(result["boundary_transition_MLE"])
        self.assertTrue(result["sparse_exceedances"])
        self.assertTrue(result["sparse_expected_transitions"])
        self.assertEqual(result["IND_status"], "ok")
        self.assertTrue(np.isfinite(result["LR_CC"]))

    def test_saved_one_step_inputs_keep_all_weekly_targets_and_training_only_z(self):
        state = output_guard()
        try:
            with patch.object(ARCHModel, "fit", side_effect=AssertionError("No fit")) as fit:
                _, training, saved = load_saved_inputs()
                self.assertEqual([len(training[f]) for f in ["daily", "weekly"]], [3685, 751])
                self.assertEqual([len(saved[f]) for f in ["daily", "weekly"]], [1843, 376])
                self.assertEqual(saved["weekly"].iloc[0].target, pd.Timestamp("2019-10-11"))
                for f in ["daily", "weekly"]:
                    self.assertLessEqual(training[f].date.max(), saved[f].origin.min())
                    self.assertNotIn("z_t", saved[f])
                self.assertEqual(fit.call_count, 0)
        finally:
            state["active"] = False

    def test_invalid_inputs_and_write_guard_are_not_silently_accepted(self):
        for hits in [[], [0, np.nan], [0, 2]]:
            with self.assertRaises(ValueError):
                coverage_backtests(hits, .01)
        state = output_guard()
        try:
            with self.assertRaisesRegex(RuntimeError, "Original-data"):
                (ROOT/"data/processed/safran_daily.csv").open()
            for path in ["results/part2/forecasts/daily_forecasts.csv", "paper/main.tex"]:
                with self.assertRaisesRegex(RuntimeError, "Part II"):
                    (ROOT/path).open("w")
        finally:
            state["active"] = False


if __name__ == "__main__":
    unittest.main()

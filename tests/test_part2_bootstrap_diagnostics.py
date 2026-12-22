"""Bootstrap timing, nuisance refits, failure accounting and Monte Carlo checks."""

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy import stats

from scripts.part2_bootstrap_diagnostics import (
    ROOT, bootstrap_tail, decimal_parameters, diagnostics, install_guard,
    load_cases, refit, replication_draws, run_replication, scaled_start, simulate_returns,
)
from scripts.compare_part2_models import engle_ng


class BootstrapTests(unittest.TestCase):
    def test_signed_gjr_simulation_first_state_and_update_hand_calculation(self):
        p = {"mu": .01, "omega": 1e-5, "alpha[1]": .03, "gamma[1]": .1, "beta[1]": .8, "nu": 8.}
        z = np.array([-1., 2., -.5])
        returns, epsilon, h = simulate_returns("GJR-t", p, .0004, z)
        np.testing.assert_allclose(h, [.000362, .00034666, .0003289272], atol=1e-15)
        np.testing.assert_allclose(epsilon/np.sqrt(h), z, atol=1e-15)
        np.testing.assert_allclose(returns-epsilon, .01, atol=1e-15)

    def test_egarch_simulation_uses_library_centering_and_transformed_initial_variance(self):
        p = {"mu": .01, "omega": -.1, "alpha[1]": .2, "gamma[1]": -.1, "beta[1]": .9, "nu": 8.}
        z = np.array([-1., 2., -.5])
        _, _, h = simulate_returns("EGARCH-t", p, .0004, z)
        first = -.1+.9*np.log(.0004)
        second = -.1+.9*first+.2*(1-np.sqrt(2/np.pi))+.1
        third = -.1+.9*second+.2*(2-np.sqrt(2/np.pi))-.2
        np.testing.assert_allclose(h, np.exp([first, second, third]), rtol=1e-14)

    def test_ar_simulation_updates_raw_return_lag_and_retains_first_observation(self):
        p = {"c": .005, "phi": -.2, "omega": 1e-5, "alpha[1]": .03,
             "gamma[1]": .1, "beta[1]": .8, "nu": 8.}
        r, epsilon, _ = simulate_returns("AR1-GJR-t", p, .0004, np.array([-1., 2., -.5]))
        expected = np.array([.005, .005-.2*r[0], .005-.2*r[1]])
        np.testing.assert_allclose(r-epsilon, expected, atol=1e-15)
        self.assertEqual(len(r), 3)

    def test_statistic_definitions_match_independent_acf_formula_and_existing_joint_test(self):
        z = np.random.default_rng(42).standard_normal(200)
        epsilon = z*np.linspace(.01, .04, len(z))
        result = diagnostics(epsilon, z, [4, 8])
        for series, values in (("z_t", z), ("z_t_squared", z*z)):
            v = values-values.mean()
            rho = [np.dot(v[k:], v[:-k])/np.dot(v, v) for k in range(1, 9)]
            for lag in (4, 8):
                expected = len(z)*(len(z)+2)*sum(rho[k-1]**2/(len(z)-k) for k in range(1, lag+1))
                actual = next(r["statistic"] for r in result if r["series"] == series and r["test"] == "Ljung-Box" and r["lag"] == lag)
                self.assertAlmostEqual(actual, expected, places=12)
        existing, _ = engle_ng(epsilon, z)
        self.assertAlmostEqual(result[-1]["statistic"], existing.query("test=='joint_sign_size_bias'").statistic.iloc[0], places=12)

    def test_plus_one_resolution_mc_interval_and_strict_five_percent_decision(self):
        values = np.r_[np.full(49, 3.), np.zeros(950)]
        result = bootstrap_tail(2., values)
        self.assertEqual(result["bootstrap_p"], .05)
        self.assertEqual(result["bootstrap_decision_5pct"], "do not reject")
        self.assertTrue(result["mc_interval_crosses_5pct"])
        minimum = bootstrap_tail(2., np.zeros(999))
        self.assertEqual(minimum["bootstrap_p"], .001)
        self.assertGreater(minimum["mc_95_high"], .001)
        self.assertGreater(minimum["mc_standard_error"], 0.)

    def test_failed_slots_are_not_silently_removed_from_primary_denominator(self):
        values = np.r_[3., np.zeros(89), np.full(9, np.nan)]
        result = bootstrap_tail(2., values)
        self.assertEqual(result["B_requested"], 99)
        self.assertEqual(result["B_valid"], 90)
        self.assertTrue(np.isnan(result["bootstrap_p"]))
        self.assertEqual(result["failure_p_lower"], .02)
        self.assertEqual(result["failure_p_upper"], .11)
        self.assertEqual(result["bootstrap_decision_5pct"], "unresolved (failures)")
        self.assertAlmostEqual(result["bootstrap_p_given_valid"], 2/91)
        # Conservative complete-denominator envelope, independently via beta quantiles.
        self.assertAlmostEqual(result["mc_95_low"], (1+99*stats.beta.ppf(.025, 1, 99))/100)
        self.assertAlmostEqual(result["mc_95_high"], (1+99*stats.beta.ppf(.975, 11, 89))/100)
        empty = bootstrap_tail(2., [np.nan, np.nan])
        self.assertEqual(empty["B_failed"], 2)

    def test_seed_streams_repeat_exactly_and_do_not_depend_on_execution_order(self):
        args = (20261222, 1, 17, 200000, 8.)
        z = replication_draws(*args)
        replication_draws(20261222, 0, 3, 10, 5.)
        np.testing.assert_array_equal(z, replication_draws(*args))
        self.assertFalse(np.array_equal(z[:10], replication_draws(20261222, 1, 18, 10, 8.)))
        self.assertLess(abs(z.mean()), .01)
        self.assertLess(abs(np.var(z)-1), .025)

    def test_unit_transformation_round_trip_includes_egarch_beta_and_ar_mean(self):
        for name, p in (("EGARCH-t", {"mu": .001, "omega": -.07, "alpha[1]": .1, "gamma[1]": -.08, "beta[1]": .99, "nu": 6.}),
                        ("AR1-GJR-t", {"c": .003, "phi": -.1, "omega": .00003, "alpha[1]": .02, "gamma[1]": .1, "beta[1]": .9, "nu": 8.})):
            names = ["Const", "r_lag", "omega", "alpha[1]", "gamma[1]", "beta[1]", "nu"] if name.startswith("AR1") else ["mu", "omega", "alpha[1]", "gamma[1]", "beta[1]", "nu"]
            actual = decimal_parameters(name, SimpleNamespace(params=pd.Series(scaled_start(name, p), index=names)))
            for k, v in p.items():
                self.assertAlmostEqual(actual[k], v, places=14)

    def test_all_refit_attempt_exceptions_are_recorded_and_no_extra_specification_is_fitted(self):
        p = {"mu": .001, "omega": .00003, "alpha[1]": .02, "gamma[1]": .1, "beta[1]": .9, "nu": 8.}
        case = {"model": "GJR-t", "parameters": p, "starts": [("default", None)], "backcast": .001, "nobs": 20}
        broken = SimpleNamespace(fit=lambda **kwargs: (_ for _ in ()).throw(RuntimeError("deliberate test failure")))
        with patch("scripts.part2_bootstrap_diagnostics.build_student_model", return_value=broken) as factory:
            fitted, attempts = refit(case, np.ones(20))
        self.assertIsNone(fitted)
        self.assertEqual(len(attempts), 2)
        self.assertTrue(all("deliberate test failure" in a["exception"] for a in attempts))
        self.assertTrue(all(call.args[0] == "GJR-t" for call in factory.call_args_list))

    def test_simulation_failure_preserves_replication_identity_without_replacement(self):
        case = {"id": 0, "nobs": 20, "parameters": {"nu": 8.}, "model": "GJR-t", "backcast": .001}
        with patch("scripts.part2_bootstrap_diagnostics.simulate_returns", side_effect=OverflowError("deliberate")) as simulator:
            result = run_replication((case, 17, 20261222))
        self.assertEqual(result["replication"], 17)
        self.assertEqual(result["status"], "simulation_failure")
        self.assertIsNone(result["statistics"])
        self.assertEqual(simulator.call_count, 1)

    def test_all_observed_diagnostics_match_saved_training_only_results(self):
        cases, sources = load_cases()
        self.assertEqual([(c["frequency"], c["model"], c["nobs"]) for c in cases],
                         [("daily", "GJR-t", 3685), ("daily", "EGARCH-t", 3685),
                          ("weekly", "GJR-t", 751), ("weekly", "AR1-GJR-t", 751)])
        self.assertTrue(all(len(c["observed"]) == 7 for c in cases))
        self.assertTrue(all(not p.startswith("data/") for p in sources))

    def test_guard_blocks_original_data_and_previous_results(self):
        state = install_guard(Path("/private/tmp/ftse-bootstrap-test"))
        try:
            with self.assertRaisesRegex(RuntimeError, "holdout"):
                (ROOT/"data"/"processed"/"nonexistent.csv").open()
            with self.assertRaisesRegex(RuntimeError, "Previous"):
                (ROOT/"results"/"part2"/"daily"/"nonexistent.csv").open("w")
        finally:
            state["active"] = False


if __name__ == "__main__":
    unittest.main()

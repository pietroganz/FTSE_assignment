"""Timing, analytic expectations, holiday aggregation and immutable estimates."""

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from arch.univariate import GARCH
from arch.univariate.base import ARCHModel

from scripts.part2_forecasts import (
    ROOT, daily_forecasts, extend_filter, interval_positions, losses,
    one_step_variance, output_guard, variance_horizons, weekly_forecasts,
)


class PartIIForecasts(unittest.TestCase):
    def setUp(self):
        self.p = {"mu": .01, "omega": .1, "alpha[1]": .1, "gamma[1]": .2, "beta[1]": .5}

    def test_hand_calculated_negative_news_and_expected_sign_weight(self):
        np.testing.assert_allclose(variance_horizons(self.p, -2., .4), [1.5, 1.15, .905, .7335, .61345], rtol=0, atol=1e-14)
        self.assertAlmostEqual(one_step_variance(self.p, 2., .4), .7)
        # A known negative origin shock uses gamma, subsequent symmetric news gamma/2.
        self.assertNotAlmostEqual(variance_horizons(self.p, -2., .4)[1], .1+.8*1.5)

    def test_daily_forecasts_do_not_use_target_shocks_or_shift_the_horizon(self):
        train = pd.DataFrame({"date": [pd.Timestamp("2020-01-03")], "return": [.2],
                              "conditional_mean": [.01], "epsilon_t": [.19], "h_t": [.4]})
        dates = pd.bdate_range("2020-01-06", periods=7)
        returns = np.array([-.1, .2, .3, -.4, .5, .6, -.7])
        a = extend_filter(train, returns, dates, self.p)
        changed = returns.copy(); changed[0] = -9.
        b = extend_filter(train, changed, dates, self.p)
        first, altered = daily_forecasts(a, self.p), daily_forecasts(b, self.p)
        self.assertEqual(first.iloc[0].target_5, dates[4])
        for j in range(1, 6):
            self.assertEqual(first.iloc[0][f"h_{j}"], altered.iloc[0][f"h_{j}"])
        self.assertNotEqual(first.iloc[1].h_1, altered.iloc[1].h_1)
        self.assertEqual(first.target_5_observed.sum(), 3)
        self.assertEqual(first.proxy_5.isna().sum(), 4)

    def test_weekly_ar_mean_uses_the_previous_actual_return(self):
        p = {**self.p, "c": .1, "phi": -.2}
        train = pd.DataFrame({"date": [pd.Timestamp("2020-01-03")], "return": [.3],
                              "conditional_mean": [.05], "epsilon_t": [.25], "h_t": [.4]})
        result = extend_filter(train, [.2, -.1], pd.to_datetime(["2020-01-10", "2020-01-17"]), p)
        np.testing.assert_allclose(result.conditional_mean.iloc[1:], [.04, .06], atol=1e-15)
        np.testing.assert_allclose(result.epsilon_t.iloc[1:], [.16, -.16], atol=1e-15)
        self.assertAlmostEqual(result.iloc[2].h_t, one_step_variance(p, .16, result.iloc[1].h_t))

    def holiday_example(self):
        dates = pd.to_datetime(["2020-01-03", "2020-01-06", "2020-01-07", "2020-01-09", "2020-01-10"])
        daily = pd.DataFrame({"date": dates, "r_t": [.2, -.1, .2, .3, -.4]})
        train = pd.DataFrame({"date": dates[:1], "return": [.2], "conditional_mean": [.01],
                              "epsilon_t": [.19], "h_t": [.4]})
        states = extend_filter(train, daily.r_t.iloc[1:].to_numpy(), dates[1:], self.p)
        weekly = pd.DataFrame({"week_ending": dates[-1:], "date_t": dates[:1], "date_t_plus_k": dates[-1:],
                               "k": [4], "r_t_t_plus_k": [daily.r_t.iloc[1:].sum()]})
        weekly_states = pd.DataFrame({"conditional_mean": [0., .03], "h_t": [.4, .8], "epsilon_t": [.2, -.03]})
        return daily, weekly, states, weekly_states

    def test_holiday_week_sums_four_forecasts_from_one_origin(self):
        d, w, states, ws = self.holiday_example()
        result = weekly_forecasts(d, w, ws, states, self.p, 0).iloc[0]
        expected = variance_horizons(self.p, .19, .4, 4).sum()
        self.assertAlmostEqual(result.daily_aggregated_variance, expected)
        self.assertNotAlmostEqual(result.daily_aggregated_variance, states.h_t.iloc[1:].sum())
        self.assertAlmostEqual(result.realized_variance, .01+.04+.09+.16)
        self.assertTrue(pd.isna(result.daily_h_5))
        self.assertEqual(interval_positions(d, w.iloc[0].date_t, w.iloc[0].date_t_plus_k, 4), (1, 5))
        with self.assertRaises(ValueError):
            interval_positions(d, w.iloc[0].date_t, w.iloc[0].date_t_plus_k, 5)

    def test_first_overlapping_week_is_flagged_and_not_backfilled(self):
        d, w, states, ws = self.holiday_example()
        result = weekly_forecasts(d, w, ws, states.iloc[1:], self.p, 0).iloc[0]
        self.assertFalse(result.common_evaluation)
        self.assertTrue(pd.isna(result.daily_aggregated_variance))
        self.assertTrue(pd.isna(result.weekly_squared_error))
        self.assertIn("training cutoff", result.exclusion_reason)

    def test_losses_keep_zero_proxies_and_obey_change_of_units(self):
        y, f = np.array([0., .01, .04]), np.array([.02, .02, .03])
        mse, qlike = losses(y, f)
        np.testing.assert_allclose(mse, [.0004, .0001, .0001])
        self.assertAlmostEqual(qlike[0], np.log(.02))
        scaled_mse, scaled_qlike = losses(10000*y, 10000*f)
        np.testing.assert_allclose(scaled_mse, 1e8*mse)
        np.testing.assert_allclose(scaled_qlike, qlike+np.log(10000))
        with self.assertRaises(ValueError):
            losses([1.], [0.])

    def test_selected_forecasts_match_arch_without_fitting(self):
        selection = json.loads((ROOT/"results/part2/weekly_ar_comparison/selection.json").read_text())
        with patch.object(ARCHModel, "fit", side_effect=AssertionError("No fit")) as fit:
            for frequency in ["daily", "weekly"]:
                p = selection[frequency]["parameters_decimal"]
                resids = np.array([.01, -.04, .025, -.03, .02])
                backcast = .001
                vol = GARCH(p=1, o=1, q=1)
                parameters = np.array([p["omega"], p["alpha[1]"], p["gamma[1]"], p["beta[1]"]])
                bounds = np.tile([1e-12, 1e8], (len(resids), 1))
                variance = np.empty(len(resids))
                vol.compute_variance(parameters, resids, variance, backcast, bounds)
                expected = vol.forecast(parameters, resids, backcast, bounds, start=len(resids)-1,
                                        horizon=5, method="analytic").forecasts[-1]
                np.testing.assert_allclose(variance_horizons(p, resids[-1], variance[-1]), expected, rtol=1e-13, atol=1e-16)
            self.assertEqual(fit.call_count, 0)

    def test_guard_protects_data_previous_results_and_paper(self):
        state = output_guard()
        try:
            for path in ["data/processed/safran_daily.csv", "results/part2/sample_split.csv", "paper/main.tex"]:
                with self.assertRaisesRegex(RuntimeError, "Part II forecasting"):
                    (ROOT/path).open("w")
            with self.assertRaisesRegex(RuntimeError, "Raw-data"):
                (ROOT/"data/raw/nonexistent.json").open()
        finally:
            state["active"] = False


if __name__ == "__main__":
    unittest.main()

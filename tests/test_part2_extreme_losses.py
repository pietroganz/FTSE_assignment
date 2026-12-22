"""Full-sample ranking, holiday dates and pre-return variance timing."""

import unittest

import numpy as np
import pandas as pd

from scripts.part2_extreme_losses import (
    ROOT, combine_paths, largest_losses, output_guard, verify_and_standardize,
)


class ExtremeLossTests(unittest.TestCase):
    def setUp(self):
        self.p = {"mu": .01, "omega": .1, "alpha[1]": .1, "gamma[1]": .2, "beta[1]": .5}

    @staticmethod
    def marginal(r):
        return {"n": len(r), "mean": np.mean(r), "sample_sd": np.std(r, ddof=1), "min": np.min(r), "max": np.max(r)}

    def test_ranking_uses_raw_losses_across_both_phases_not_absolute_or_z(self):
        frame = pd.DataFrame({"date": pd.date_range("2020-01-01", periods=7),
                              "return": [-.03, -.2, .5, -.05, -.1, -.01, -.3],
                              "z_t": [-20., -1., 10., -4., -3., -15., -2.],
                              "phase": ["training"]*4+["holdout"]*3})
        ranked = largest_losses(frame)
        self.assertEqual(ranked["return"].tolist(), [-.3, -.2, -.1, -.05, -.03])
        self.assertEqual(set(ranked.phase), {"training", "holdout"})
        self.assertEqual(ranked["rank"].tolist(), [1, 2, 3, 4, 5])

    def test_saved_variance_precedes_current_shock_and_unconditional_uses_ddof_one(self):
        r = np.array([.21, -.39, .11])
        # h0=.1+.7*.4; h1=.1+.1*.2^2+.5*.38; h2=.1+.3*.4^2+.5*.294.
        frame = pd.DataFrame({"return": r, "conditional_mean": [.01]*3,
                              "epsilon_t": [.2, -.4, .1], "h_t": [.38, .294, .295]})
        result, _ = verify_and_standardize(frame, self.p, .4, self.marginal(r))
        np.testing.assert_allclose(result.sigma_t, np.sqrt([.38, .294, .295]))
        np.testing.assert_allclose(result.z_t, np.array([.2, -.4, .1])/np.sqrt([.38, .294, .295]))
        np.testing.assert_allclose(result.z_unconditional, (r-r.mean())/r.std(ddof=1))
        changed = frame.copy(); changed.loc[2, ["return", "epsilon_t"]] = [-10., -10.01]
        altered, _ = verify_and_standardize(changed, self.p, .4, self.marginal(changed["return"]))
        np.testing.assert_array_equal(result.h_t, altered.h_t)
        self.assertNotEqual(result.iloc[-1].z_t, altered.iloc[-1].z_t)

    def test_a_variance_updated_with_its_current_return_is_rejected(self):
        r = np.array([.21, -.39, .11])
        frame = pd.DataFrame({"return": r, "conditional_mean": [.01]*3,
                              "epsilon_t": [.2, -.4, .1], "h_t": [.38, .338, .295]})
        with self.assertRaises(AssertionError):
            verify_and_standardize(frame, self.p, .4, self.marginal(r))

    def test_weekly_ar_mean_uses_previous_return(self):
        r = np.array([.2, -.1, .3])
        p = {**self.p, "c": .1, "phi": -.2}
        means = np.array([.1, .06, .12])
        # eps=.1,-.16,.18; h0=.38, h1=.291, h2=.25318.
        frame = pd.DataFrame({"return": r, "conditional_mean": means,
                              "epsilon_t": r-means, "h_t": [.38, .291, .25318]})
        result, _ = verify_and_standardize(frame, p, .4, self.marginal(r))
        np.testing.assert_allclose(result.z_t, (r-means)/np.sqrt([.38, .291, .25318]))
        frame["conditional_mean"] = .1
        with self.assertRaises(AssertionError):
            verify_and_standardize(frame, p, .4, self.marginal(r))

    def test_weekly_holiday_labels_preserve_actual_close_and_boundary(self):
        train = pd.DataFrame({"date": pd.to_datetime(["2020-04-10"]), "return": [-.1],
                              "conditional_mean": [0.], "epsilon_t": [-.1], "h_t": [.04]})
        intervals = pd.DataFrame({"week_ending": pd.to_datetime(["2020-04-10"]),
                                  "date_t": pd.to_datetime(["2020-04-03"]),
                                  "date_t_plus_k": pd.to_datetime(["2020-04-09"]), "r_t_t_plus_k": [-.1]})
        oos = pd.DataFrame({"origin": pd.to_datetime(["2020-04-09"]),
                            "target": pd.to_datetime(["2020-04-17"]), "week_ending": pd.to_datetime(["2020-04-17"]),
                            "return": [-.2], "conditional_mean": [.01], "h_t": [.09]})
        full = combine_paths("weekly", train, oos, intervals, "2020-04-03")
        self.assertEqual(len(full), 2)
        self.assertEqual(full.iloc[0].date, pd.Timestamp("2020-04-10"))
        self.assertEqual(full.iloc[0].return_end, pd.Timestamp("2020-04-09"))
        self.assertEqual(full.iloc[1].variance_information_end, full.iloc[0].return_end)
        duplicate = oos.copy(); duplicate["week_ending"] = pd.Timestamp("2020-04-10")
        with self.assertRaises(ValueError):
            combine_paths("weekly", train, duplicate, intervals, "2020-04-03")

    def test_guard_protects_original_data_and_existing_outputs(self):
        state = output_guard()
        try:
            with self.assertRaisesRegex(RuntimeError, "saved paths"):
                (ROOT/"data/processed/safran_daily.csv").open()
            for path in ["results/part2/forecasts/daily_updated_filter.csv", "paper/main.tex"]:
                with self.assertRaisesRegex(RuntimeError, "extreme-loss"):
                    (ROOT/path).open("w")
        finally:
            state["active"] = False


if __name__ == "__main__":
    unittest.main()

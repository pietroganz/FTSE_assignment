"""Independent spline/likelihood timing, score, fixed-state, plot and isolation checks."""

import unittest

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.part2_pnp_nic import (
    KNOTS, ROOT, covariance, hac_meat, isolation_guard, load_training,
    numerical_jacobian, objective, plot_nic, point_gradient, spline_design,
    support_table, variance_path,
)


class PNPTests(unittest.TestCase):
    def test_spline_nodes_interpolation_and_both_outward_tails(self):
        knots = np.array([-1., 0., 1.])
        design = spline_design(np.array([-2., -1., -.25, 0., .5, 1., 3.]), knots)
        theta = np.array([3., 1., 2., .4, .7])
        np.testing.assert_allclose(design @ theta, [3.4, 3., 1.5, 1., 1.5, 2., 3.4])
        np.testing.assert_allclose(spline_design(knots, knots)[:, :3], np.eye(3))
        # An unobserved positive tail is fixed rather than inverted as a zero column.
        reduced = spline_design(np.array([-2., 0., .5]), knots, (True, False))
        self.assertEqual(reduced.shape, (3, 4))

    def test_recursive_filter_and_derivatives_against_explicit_loop(self):
        design = np.array([[1., .2], [1., -.4], [1., .7], [1., 0.]])
        theta, initial = np.array([.3, .1, .6]), .8
        q, derivative = variance_path(theta, design, initial)
        expected, expected_d = [], []
        previous, previous_d = initial, np.zeros(3)
        for row in design:
            d = np.r_[row, previous]+theta[-1]*previous_d
            previous = row @ theta[:-1]+theta[-1]*previous
            expected.append(previous)
            expected_d.append(d)
            previous_d = d
        np.testing.assert_allclose(q, expected, atol=1e-14)
        np.testing.assert_allclose(derivative, expected_d, atol=1e-14)

    def test_analytic_qml_gradient_matches_finite_differenced_likelihood(self):
        design = spline_design(np.linspace(-2., 2., 100), np.array([-1., 0., 1.]))
        theta = np.array([.2, .08, .3, .1, .05, .6])
        y = np.sin(np.arange(100))
        value, gradient = objective(theta, design, .3, y)
        numerical = numerical_jacobian(lambda t: np.array([objective(t, design, .3, y)[0]]), theta)[0]
        np.testing.assert_allclose(gradient, numerical, rtol=2e-6, atol=2e-8)
        q, _ = variance_path(theta, design, .3)
        self.assertAlmostEqual(value, np.mean(.5*(np.log(q)+y**2/q)))

    def test_bartlett_score_covariance_includes_cross_time_terms(self):
        scores = np.array([[1., -.5], [2., .3], [-1., .2], [.4, .7]])
        centered = scores-scores.mean(axis=0)
        expected = centered.T @ centered/4
        for a in range(4):
            for b in range(4):
                if 0 < abs(a-b) <= 2:
                    expected += (1-abs(a-b)/3)*np.outer(centered[a], centered[b])/4
        np.testing.assert_allclose(hac_meat(scores, 2), expected, atol=1e-15)
        np.testing.assert_allclose(hac_meat(scores, 0), centered.T @ centered/4)

    def test_fixed_state_gradient_and_decimal_units_do_not_filter_h_star(self):
        fit = {"sigma_epsilon_sample_ddof1": .02, "h_star_decimal_squared": .0003,
               "knots_sigma": KNOTS.tolist(), "estimated_outward_tail_slopes": [True, False]}
        gradient = point_gradient(np.array([-1., 0., 1.]), fit)
        np.testing.assert_allclose(gradient[:, -1], .0003)
        np.testing.assert_allclose(gradient[:, :9], .0004*np.eye(9)[3:6])
        # Full cross covariance matters, including beta/news covariance.
        cov = np.eye(11)*.01
        cov[4, -1] = cov[-1, 4] = .002
        expected = .0004**2*.01+.0003**2*.01+2*.0004*.0003*.002
        self.assertAlmostEqual((gradient @ cov @ gradient.T)[1, 1], expected, places=18)

    def test_support_counts_use_lagged_innovations_and_half_open_windows(self):
        epsilon = np.array([-.5, .5, 1.5, 99.])
        table = support_table(epsilon, np.array([1., 2., 3., 4.]), 1., (1.,)).set_index("shock_sigma")
        self.assertEqual(table.loc[0., "n_obs"], 1)
        self.assertEqual(table.loc[1., "n_obs"], 1)
        self.assertEqual(table.loc[2., "n_obs"], 1)
        self.assertEqual(table.n_obs.sum(), 3)
        self.assertEqual(table.loc[2., "unadjusted_local_mean_epsilon_t_squared"], 99.**2)
        self.assertTrue(np.isnan(table.loc[2., "unadjusted_local_mean_conventional_se"]))

    def test_saved_samples_use_selected_daily_mean_and_weekly_ar_innovations(self):
        for frequency, n in (("daily", 3685), ("weekly", 751)):
            paths, parameters, _, _ = load_training(frequency)
            self.assertEqual(len(paths), n)
            if frequency == "weekly":
                mean = parameters["c"]+parameters["phi"]*np.r_[0., paths["return"].to_numpy()[:-1]]
            else:
                mean = parameters["mu"]
            np.testing.assert_allclose(paths.epsilon_t, paths["return"]-mean, atol=1e-15)

    def test_guard_rejects_holdout_access_and_previous_output_writes(self):
        with isolation_guard():
            with self.assertRaisesRegex(RuntimeError, "holdout"):
                (ROOT/"data"/"processed"/"nonexistent.csv").open()
            with self.assertRaisesRegex(RuntimeError, "Previous"):
                (ROOT/"results"/"part2"/"daily"/"nonexistent.csv").open("w")

    def test_figure_has_exactly_nine_unconnected_pnp_points_and_only_theoretical_curve(self):
        fit = {"sigma_epsilon_sample_ddof1": .02, "h_star_decimal_squared": .0003}
        points = pd.DataFrame({"epsilon_lag_decimal": KNOTS*.02,
            "pnp_fixed_state_variance": .0003+.0001*KNOTS**2,
            "few_observations": abs(KNOTS) >= 3, "n_obs": [2, 8, 30, 100, 200, 100, 30, 8, 2],
            "error_bar_displayed": abs(KNOTS) < 3, "robust_hac_se_conditional": .00005,
            "plus_minus_2_se_lower": .0002+.0001*KNOTS**2})
        p = {"omega": .00001, "alpha[1]": .02, "gamma[1]": .1, "beta[1]": .9}
        fig = plot_nic("daily", points, p, fit)
        ax = fig.axes[0]
        dense = [line for line in ax.lines if len(line.get_xdata()) > 9]
        self.assertEqual(len(dense), 1)
        self.assertIn("fixed previous variance", dense[0].get_label())
        pnp = [line for line in ax.lines if line.get_marker() == "o"]
        self.assertEqual(sum(len(line.get_xdata()) for line in pnp), 9)
        self.assertTrue(all(line.get_linestyle() == "None" for line in pnp))
        plt.close(fig)


if __name__ == "__main__":
    unittest.main()

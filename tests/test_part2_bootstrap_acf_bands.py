"""Archive identity, stored-refit residuals, quantiles and plot preservation."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from arch.univariate.base import ARCHModel

from scripts.part2_bootstrap_acf_bands import (
    ACF_LAGS, ARCHIVE, ROOT, SOURCE_REF, archived_functions, git_blob,
    install_guard, make_figure, quantile_table, reconstructed_residuals,
)


class BootstrapACFBandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        digests = {}
        source = gzip.decompress(git_blob(SOURCE_REF, f"{ARCHIVE}/execution_source.py.gz", digests))
        cls.functions = archived_functions(source)
        cls.settings = json.loads(git_blob(SOURCE_REF, f"{ARCHIVE}/run_settings.json", digests))

    def test_only_pure_definitions_are_loaded_without_running_module_or_optimizer(self):
        source = '''
raise RuntimeError('Module body must never run')
def refit():
    raise RuntimeError('Refit must never be loaded')
def simulate_returns():
    return np.array([3.])
def replication_draws():
    return 7
def diagnostics():
    return 9
'''
        functions = archived_functions(source)
        self.assertEqual(set(functions), {"simulate_returns", "replication_draws", "diagnostics"})
        self.assertEqual(functions["replication_draws"](), 7)
        self.assertNotIn("refit", functions["diagnostics"].__globals__)
        with self.assertRaises(RuntimeError):
            archived_functions("def simulate_returns(): pass")

    def test_selected_saved_draws_and_refitted_diagnostics_reconstruct_without_optimization(self):
        for frequency, name in (("daily", "GJR-t"), ("weekly", "AR1-GJR-t")):
            case = next(c for c in self.settings["cases"] if c["frequency"] == frequency and c["model"] == name)
            data = git_blob(SOURCE_REF, f"{ARCHIVE}/{frequency}/{name}/replications.jsonl.gz", {})
            records = [json.loads(line) for line in gzip.decompress(data).decode().splitlines()]
            if frequency == "daily":
                self.assertEqual(records[509]["status"], "refit_failure")
                self.assertNotIn("parameters_decimal", records[509])
            with patch.object(ARCHModel, "fit", side_effect=AssertionError("No optimization")) as fit, \
                 patch("scipy.optimize.minimize", side_effect=AssertionError("No optimization")) as minimize:
                for record in (records[0], records[-1]):
                    z = self.functions["replication_draws"](self.settings["seed"], case["id"], record["replication"], case["nobs"], case["parameters"]["nu"])
                    returns, _, _ = self.functions["simulate_returns"](name, case["parameters"], case["backcast"], z)
                    self.assertEqual(hashlib.sha256(returns.astype("<f8").tobytes()).hexdigest(), record["simulated_return_sha256"])
                    epsilon, residuals = reconstructed_residuals(case, record, returns)
                    # Reference draws are refiltered using stored re-estimates, not the generating z.
                    self.assertFalse(np.allclose(residuals, z))
                    actual = self.functions["diagnostics"](epsilon, residuals, case["lags"])
                    for row in actual:
                        self.assertAlmostEqual(row["statistic"], record["statistics"][row["key"]], places=9)
                self.assertEqual(fit.call_count, 0)
                self.assertEqual(minimize.call_count, 0)

    def test_empirical_quantiles_are_lag_specific_unrecentered_and_exclude_lag_zero(self):
        values = np.array([[0., -.3], [.1, -.2], [.2, 0.], [.3, .1], [.4, .2]])
        samples = {"replication_id": np.arange(1, 6), "z_t": values, "z_t_squared": values/2}
        observed = pd.DataFrame({"model": ["GJR-t"]*4, "series": ["z_t"]*2+["z_t_squared"]*2,
                                 "lag": [1, 2, 1, 2], "acf": [.01, .02, .03, .04]})
        with patch.dict(ACF_LAGS, {"daily": 2}):
            table = quantile_table({"frequency": "daily", "model": "GJR-t"}, samples, observed)
        first, second = table.iloc[0], table.iloc[1]
        self.assertAlmostEqual(first.bootstrap_q025, .01)
        self.assertAlmostEqual(first.bootstrap_q975, .39)
        self.assertAlmostEqual(second.bootstrap_q025, -.29)
        self.assertAlmostEqual(second.bootstrap_q975, .19)
        self.assertFalse(np.isclose(second.bootstrap_q025, -second.bootstrap_q975))
        self.assertEqual(table.lag.tolist(), [1, 2, 1, 2])
        self.assertTrue((table.n_valid == 5).all())
        self.assertTrue((table.n_failed == 994).all())

    def test_replacement_preserves_every_axis_bar_and_unselected_shading(self):
        for frequency, directory in (("daily", "final_comparison/daily"), ("weekly", "weekly_ar_comparison")):
            observed = pd.read_csv(ROOT/"results"/"part2"/directory/"acf.csv", float_precision="round_trip")
            horizon = ACF_LAGS[frequency]
            bands = pd.DataFrame({"series": ["z_t"]*horizon+["z_t_squared"]*horizon,
                                  "lag": list(range(1, horizon+1))*2,
                                  "bootstrap_q025": np.linspace(-.025, -.01, 2*horizon),
                                  "bootstrap_q975": np.linspace(.015, .03, 2*horizon)})
            old, original = make_figure(frequency, observed, bands, 3685 if frequency == "daily" else 751, replace=False)
            new, replacement = make_figure(frequency, observed, bands, 3685 if frequency == "daily" else 751)
            self.assertEqual(original, replacement)
            changed = 0
            for a, b in zip(old.axes, new.axes):
                np.testing.assert_array_equal(a.collections[0].get_segments(), b.collections[0].get_segments())
                self.assertEqual(a.get_title(), b.get_title())
                if len(b.patches) == 0:
                    changed += 1
                    self.assertEqual(len(b.collections), len(a.collections)+1)
                    self.assertEqual(b.collections[-1].get_alpha(), .13)
                else:
                    self.assertEqual(len(a.patches), len(b.patches))
            self.assertEqual(changed, 2)
            plt.close(old)
            plt.close(new)

    def test_runtime_guard_blocks_original_data_previous_tables_and_qq_changes(self):
        state = install_guard()
        try:
            with self.assertRaisesRegex(RuntimeError, "holdout"):
                (ROOT/"data"/"processed"/"nonexistent.csv").open()
            with self.assertRaisesRegex(RuntimeError, "numerical"):
                (ROOT/"results"/"part2"/"daily"/"nonexistent.csv").open("w")
            with self.assertRaisesRegex(RuntimeError, "Q-Q"):
                (ROOT/"figures"/"part2"/"weekly_ar_comparison"/"distribution_qq_comparison.pdf").open("w")
        finally:
            state["active"] = False


if __name__ == "__main__":
    unittest.main()

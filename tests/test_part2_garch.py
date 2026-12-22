"""Checks for sample boundaries, exclusion of holdout values and initialization.

Run from the repository root: python -m unittest discover -s tests -v
"""

import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.fit_part2_garch import ROOT, load_training, recursive_variance


class TrainingSampleTests(unittest.TestCase):
    def test_current_snapshot_boundaries(self):
        expected = {
            "daily": (5528, 3685, 1843, "2005-05-12", "2019-10-09", "2019-10-10"),
            "weekly": (1127, 751, 376, "2005-05-20", "2019-10-04", "2019-10-11"),
        }
        for frequency, boundary in expected.items():
            with self.subTest(frequency=frequency):
                _, values, split = load_training(ROOT / "data" / "processed" / f"safran_{frequency}.csv", frequency)
                actual = tuple(split[key] for key in (
                    "n_total_returns", "n_train", "n_holdout", "train_start", "train_end", "holdout_start"))
                self.assertEqual(actual, boundary)
                self.assertEqual(len(values), boundary[1])

    def test_holdout_returns_are_never_converted_or_passed_to_model(self):
        # A nonnumeric sentinel would fail immediately if even one holdout
        # return were parsed. Compare every training value at both frequencies.
        for frequency in ("daily", "weekly"):
            with self.subTest(frequency=frequency), tempfile.TemporaryDirectory() as temporary:
                source = ROOT / "data" / "processed" / f"safran_{frequency}.csv"
                original_frame, original_values, original_split = load_training(source, frequency)
                with source.open(newline="", encoding="utf-8") as handle:
                    reader = csv.DictReader(handle)
                    columns, rows = reader.fieldnames, list(reader)
                offset = 1 if frequency == "daily" else 0
                for row in rows[original_split["n_train"] + offset:]:
                    row[original_split["return_column"]] = "UNREAD_HOLDOUT_RETURN"
                destination = Path(temporary) / source.name
                with destination.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=columns)
                    writer.writeheader()
                    writer.writerows(rows)
                frame, values, split = load_training(destination, frequency)
                self.assertEqual(split, original_split)
                self.assertTrue(frame.equals(original_frame))
                np.testing.assert_array_equal(values, original_values)

    def test_interior_missing_return_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = ROOT / "data" / "processed" / "safran_daily.csv"
            with source.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                columns, rows = reader.fieldnames, list(reader)
            rows[10]["r_t"] = ""
            destination = Path(temporary) / source.name
            with destination.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "Unexpected missing return"):
                load_training(destination, "daily")

    def test_presample_initialization_and_innovation_timing(self):
        # Hand-calculated values catch an off-by-one innovation or the wrong
        # initial condition; no estimated unconditional variance initializes it.
        variance = recursive_variance(np.array([0.1, -0.2, 0.3]), 0.01, 0.1, 0.8, 0.04)
        np.testing.assert_allclose(variance, [0.046, 0.0478, 0.05224], rtol=1e-14)


if __name__ == "__main__":
    unittest.main()

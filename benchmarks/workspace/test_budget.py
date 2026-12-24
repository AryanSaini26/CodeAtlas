import csv
import unittest
from pathlib import Path

from benchmarks.workspace.budget import report


class TestBudget(unittest.TestCase):
    def test_frozen_pairs(self):
        with Path(__file__).with_name("comparison.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for k in range(1, 6):
            result = report(rows, k)
            self.assertEqual(result["issues"], 680)
            self.assertEqual(
                result["fused"] - result["lexical"],
                len(result["gained"]) - len(result["lost"]),
            )
            self.assertEqual(
                result["both"]
                + result["neither"]
                + len(result["gained"])
                + len(result["lost"]),
                680,
            )

    def test_losses_and_misses(self):
        row = dict(issue="a", lexical="1", fused="0")
        self.assertEqual(report([row], 5)["lost"], ["a"])
        for bad in ([], [row, row], [dict(row, fused="6")], [dict(row, issue="")]):
            with self.assertRaises(ValueError):
                report(bad, 1)

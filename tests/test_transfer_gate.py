"""Exercise the offline decision and reviewer data contract from outside the checkout."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TRANSFER = Path(__file__).resolve().parents[1] / "benchmarks" / "transfer"


class TransferGateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.custom = self.root / "review.json"

    def run_gate(self, *options, status=0):
        result = subprocess.run(
            [sys.executable, str(TRANSFER / "gate.py"), *options],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stderr if status == 2 else result.stdout

    def test_all_pairs(self):
        report = json.loads(self.run_gate("--json", "--check", status=1))
        self.assertEqual(report["totals"], {"count": 87, "wins": 18, "losses": 12, "ties": 57})
        self.assertFalse(report["pass_gate"])
        self.assertEqual(report["groups"]["complex"]["delta_pp"], 28.395)
        self.assertEqual(report["groups"]["cookbook"]["delta_pp"], -31.818)
        self.assertIn("cookbook-9 lost LoggerAdapter", self.run_gate())
        self.assertIn("PASS", self.run_gate("--group", "complex", "--check"))

    def test_blind_packet_round_trip(self):
        group = ("--group", "cookbook")
        questions = json.loads(self.run_gate(*group, "--packet"))
        self.assertEqual(len(questions), 22)
        for case in questions.values():
            fields = {"group", "repository", "commit", "query", "limit", "targets"}
            self.assertEqual(set(case), fields)
            self.assertEqual(case["targets"], {})
            case["targets"] = {"Unmatched": ["never.py"]}
        self.custom.write_text(json.dumps(questions))
        result = self.run_gate(*group, "--labels", self.custom, "--json", "--check")
        self.assertEqual(json.loads(result)["totals"]["ties"], 22)
        questions["cookbook-1"]["query"] = "Changed after review"
        self.custom.write_text(json.dumps(questions))
        error = self.run_gate(*group, "--labels", self.custom, status=2)
        self.assertIn("question or revision changed", error)

    def test_reject_incomplete_labels(self):
        args = ("--group", "unseen")
        blank = json.loads(self.run_gate(*args, "--packet"))
        self.custom.write_text(json.dumps(blank))
        self.assertIn("no target", self.run_gate(*args, "--labels", self.custom, status=2))
        blank.popitem()
        self.custom.write_text(json.dumps(blank))
        self.assertIn("missing or extra", self.run_gate(*args, "--labels", self.custom, status=2))
        self.custom.write_text('{"a": {}, "a": {}}')
        self.assertIn("duplicate", self.run_gate(*args, "--labels", self.custom, status=2))

    def test_scoring_requires_definition_in_exact_file(self):
        data = json.loads((TRANSFER / "cookbook-results.json").read_text())
        row = data["results"][0]
        self.assertEqual(row["recall"], 0.0)
        file = "Lib/logging/__init__.py"
        row["hits"] = [
            ["getLogger", file, "import"],
            ["GetLogger", file, "function"],
            ["getLogger", "nested/" + file, "function"],
        ]
        self.custom.write_text(json.dumps(data))
        self.assertIn("87 pairs", self.run_gate("--cookbook", self.custom))
        row["hits"].append(["getLogger", file, "function"])
        self.custom.write_text(json.dumps(data))
        self.assertIn("score disagrees", self.run_gate("--cookbook", self.custom, status=2))

    def test_no_silent_data_loss(self):
        self.data = json.loads((TRANSFER / "cookbook-results.json").read_text())
        rows = self.data["results"]
        original = rows[0]
        for patch, expected in (
            ({"tokens": 2001}, "token budget"),
            ({"effective": "fts"}, "semantic fallback"),
            ({"recall": 1}, "score disagrees"),
            ({"ms": -1}, "invalid latency"),
            ({"hits": [None]}, "invalid hit"),
            ({"gold": {"Different": ["fake.py"]}}, "labels differ"),
        ):
            with self.subTest(expected=expected):
                rows[0] = original | patch
                self.custom.write_text(json.dumps(self.data))
                self.assertIn(expected, self.run_gate("--cookbook", self.custom, status=2))
        rows[0] = original
        rows.append(original)
        self.custom.write_text(json.dumps(self.data))
        self.assertIn("duplicate", self.run_gate("--cookbook", self.custom, status=2))
        self.data["results"] = rows[2:-1]
        self.custom.write_text(json.dumps(self.data))
        self.assertIn("missing comparison", self.run_gate("--cookbook", self.custom, status=2))

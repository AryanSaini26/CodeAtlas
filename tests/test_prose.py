"""Exercise natural-language search and the withheld-description benchmark."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

from codeatlas.graph.store import GraphStore
from codeatlas.search.prose import prose_query, search_prose

BENCHMARK = Path(__file__).resolve().parents[1] / "benchmarks" / "transfer" / "prose.py"
SOURCE = '''
raise RuntimeError("A parser must never execute this file")


def revive_queue():
    """Restore the revive_queue in order.

    Uses checkpoints to recover undelivered jobs.
    """


def mark_failed():
    """Record a failed request.

    Archive failed operations.
    """


def _skip():
    """This is a private function."""
'''


class ProseTests(unittest.TestCase):
    def setUp(self):
        self.bench = runpy.run_path(str(BENCHMARK))
        self.parsed, self.prompts = self.bench["parse"]("queue.py", SOURCE)

    def test_bound_and_quote(self):
        self.assertEqual(prose_query('Queue OR "queue" (retry*)'), '"queue" OR "retry"')
        self.assertEqual(prose_query("the OR ()"), "")
        self.assertEqual(prose_query("a" * 4096 + " hidden"), "")
        self.assertEqual(len(prose_query(" ".join(map(str, range(100)))).split(" OR ")), 16)

    def test_partial_matches_and_filters(self):
        store = GraphStore()
        self.addCleanup(store.close)
        store.upsert_parse_result(self.parsed)
        hits = search_prose(store, "recover missing checkpoints", kind_filter="function")
        self.assertEqual([s.name for s in hits], ["revive_queue"])
        self.assertEqual(search_prose(store, "recover", kind_filter="class"), [])
        self.assertEqual(search_prose(store, "recover", limit=0), [])
        self.assertEqual(search_prose(store, "the"), [])
        self.assertEqual(len(search_prose(store, "recover archive", limit=1)), 1)

    def test_reserved_paragraph_and_identity(self):
        self.assertEqual(len(self.parsed.symbols), 2)
        target = self.parsed.symbols[0]
        self.assertEqual(self.prompts[target.id], "restore the in order")
        self.assertNotIn("Restore", target.docstring)
        self.assertIn("checkpoints", target.docstring)
        stats = self.bench["evaluate"]({"queue.py": SOURCE, "elsewhere.py": SOURCE})
        self.assertEqual(stats["questions"], 4)
        self.assertEqual(len({row["target"] for row in stats["ranks"]}), 4)

    def test_reject_changed_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "queue.py").write_text(SOURCE)
            with self.assertRaisesRegex(ValueError, "source mismatch"):
                self.bench["load_source"](root, "ignored", "ignored", "queue.py", "wrong")

    def test_recorded_pairs(self):
        data = json.loads(BENCHMARK.with_name("prose-results.json").read_text())
        for lib, (revision, _) in self.bench["LIBRARIES"].items():
            evidence = data["libraries"][lib]
            self.assertEqual(evidence["commit"], revision)
            self.assertEqual(len(evidence["ranks"]), evidence["questions"])
            for mode in self.bench["MODES"]:
                ranks = [r[mode] for r in evidence["ranks"]]
                self.assertTrue(all(rank is None or 1 <= rank <= 10 for rank in ranks))
                self.assertEqual(evidence["scores"][mode]["top10"], sum(map(bool, ranks)))
                self.assertEqual(evidence["scores"][mode]["top1"], ranks.count(1))


class ProseCLITests(unittest.TestCase):
    def test_cli_with_kind_and_conflicts(self):
        from click.testing import CliRunner

        from codeatlas.cli import cli

        runner = CliRunner()
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "sample.db")
            store = GraphStore(db)
            try:
                parsed, _ = runpy.run_path(str(BENCHMARK))["parse"]("queue.py", SOURCE)
                store.upsert_parse_result(parsed)
            finally:
                store.close()
            args = ["query", "recover missing jobs", "--prose", "--db", db]
            result = runner.invoke(cli, [*args, "--kind", "function", "--json"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("revive_queue", result.output)
            for flag in ("--hybrid", "--semantic"):
                self.assertEqual(runner.invoke(cli, [*args, flag]).exit_code, 2)

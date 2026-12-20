"""A SQLite handle should not stay open after its graph store is gone."""

import gc
import sqlite3
import unittest
import weakref
from unittest.mock import patch

from codeatlas.graph.store import GraphStore


class StoreLifetimeTests(unittest.TestCase):
    def assert_closed(self, conn: sqlite3.Connection) -> None:
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")

    def test_context_closes_after_success_and_double_close(self) -> None:
        with GraphStore() as store:
            self.assertEqual(store.get_stats()["symbols"], 0)
        store.close()
        self.assert_closed(store._conn)

    def test_exception_propagates_and_closes(self) -> None:
        with self.assertRaisesRegex(ValueError, "failed query"), GraphStore() as store:
            raise ValueError("failed query")
        self.assert_closed(store._conn)

    def test_failed_setup_closes_connection(self) -> None:
        conn = sqlite3.connect(":memory:")
        with (
            patch.object(sqlite3, "connect", return_value=conn),
            patch.object(GraphStore, "_setup", side_effect=RuntimeError("setup")),
            self.assertRaisesRegex(RuntimeError, "setup"),
        ):
            GraphStore()
        self.assert_closed(conn)

    def test_abandoned_store_does_not_retain_itself(self) -> None:
        store = GraphStore()
        ref = weakref.ref(store)
        conn = store._conn
        del store
        gc.collect()
        self.assertIsNone(ref())
        self.assert_closed(conn)

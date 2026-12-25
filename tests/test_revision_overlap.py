"""Exercise WAL behavior with separate connections and no timing sleeps."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from codeatlas.graph.store import GraphStore


def test_revision_stays_visible_until_snapshot_closes(tmp_path: Path) -> None:
    path = tmp_path / "graph.db"
    with GraphStore(path) as reader, GraphStore(path) as writer:
        writer._conn.execute("CREATE TABLE counter (revision INTEGER NOT NULL)")
        with writer.index_revision():
            writer._conn.execute("INSERT INTO counter VALUES (1)")

        def revision() -> int:
            return int(reader._conn.execute("SELECT revision FROM counter").fetchone()[0])

        def publish(value: int, interrupt: bool = False) -> None:
            with writer.index_revision():
                writer._conn.execute("UPDATE counter SET revision=?", (value,))
                if interrupt:
                    raise RuntimeError("interrupted revision")

        with ThreadPoolExecutor(max_workers=1) as pool:
            with reader.read_snapshot():
                assert revision() == 1
                pool.submit(publish, 2).result(timeout=10)
                assert revision() == 1
            assert revision() == 2
            with pytest.raises(RuntimeError, match="interrupted revision"):
                pool.submit(publish, 3, True).result(timeout=10)
            assert revision() == 2
            pool.submit(publish, 4).result(timeout=10)
            assert revision() == 4

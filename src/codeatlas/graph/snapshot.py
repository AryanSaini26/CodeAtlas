"""Read-only diagnostics and validated online graph backups."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

_TABLES = ("files", "symbols", "relationships")
_REQUIRED = {
    *_TABLES,
    "symbols_fts",
    "symbols_fts_insert",
    "symbols_fts_delete",
    "symbols_fts_update",
}


def _reader(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)


def inspect_graph(path: Path, *, full: bool = False) -> dict[str, int]:
    """Read one consistent revision without running setup or migrations."""
    with closing(_reader(path)) as db:
        db.execute("BEGIN")
        missing = _REQUIRED - {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
        if missing:
            raise ValueError("Incomplete graph schema. Missing " + ", ".join(sorted(missing)))
        check = "PRAGMA integrity_check(1)" if full else "PRAGMA quick_check(1)"
        result = db.execute(check).fetchone()
        if not result or result[0] != "ok":
            raise ValueError(f"SQLite integrity check failed: {result}")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Graph contains orphaned rows")
        db.execute("SELECT rowid FROM symbols_fts WHERE symbols_fts MATCH 'probe' LIMIT 1")
        return {key: db.execute(f"SELECT COUNT(*) FROM {key}").fetchone()[0] for key in _TABLES}


def backup_graph(source: Path, target: Path, *, timeout: float = 60) -> dict[str, int]:
    """Include committed WAL pages and never replace an existing destination."""
    if target.exists():
        raise FileExistsError(f"Destination already exists: {target}")
    deadline = time.monotonic() + timeout

    def progress(status: int, remaining: int, total: int) -> None:
        if time.monotonic() >= deadline:
            raise TimeoutError("Online graph copy exceeded its time limit")

    with (
        closing(_reader(source)) as original,
        tempfile.TemporaryDirectory(dir=target.parent, prefix=".graph-backup-") as directory,
    ):
        staged = Path(directory) / "graph.db"
        with closing(sqlite3.connect(staged)) as copy:
            original.backup(copy, pages=256, progress=progress, sleep=0.05)
            # Publish a standalone database, independent of the source WAL.
            copy.execute("PRAGMA journal_mode=DELETE")
            stats = inspect_graph(staged, full=True)
            # FTS5 can be structurally valid but missing external content rows.
            copy.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES('integrity-check', 1)")
            copy.rollback()
        with staged.open("rb") as file:
            os.fsync(file.fileno())
        # link() is atomic and refuses to clobber a concurrent winner.
        os.link(staged, target)
        if os.name == "posix":
            parent = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        return stats

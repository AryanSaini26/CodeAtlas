"""Read committed Python source as text and rank files with SQLite FTS5."""

import re
import sqlite3
import subprocess
import tarfile
from collections.abc import Iterable, Sequence
from contextlib import closing
from pathlib import Path

from codeatlas.search.prose import prose_query


def package_source(name: str) -> bool:
    """The source-only study uses packages, excluding test and documentation trees."""
    parts = name.split("/")
    return (
        name.endswith(".py")
        and len(parts) > 1
        and not {"tests", "test", "testing", "docs"} & set(parts)
        and not parts[-1].startswith("test_")
    )


def source_files(root: Path, *, source_only: bool = False) -> Iterable[tuple[str, bytes]]:
    """Stream tracked regular files only. Never follow links or import the tree."""
    with subprocess.Popen(
        ["git", "archive", "--format=tar", "HEAD"], cwd=root, stdout=subprocess.PIPE
    ) as proc:
        assert proc.stdout is not None
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            for item in archive:
                if not item.isfile() or not item.name.endswith(".py") or item.size > 2_000_000:
                    continue
                if source_only and not package_source(item.name):
                    continue
                handle = archive.extractfile(item)
                if handle is not None:
                    yield item.name, handle.read()
        # Drain any remaining tar padding before checking Git's exit status.
        proc.stdout.read()
        if proc.wait():
            raise RuntimeError("git archive failed")


def rank_source(files: Iterable[tuple[str, bytes]], issue: str, limit: int = 5) -> list[str]:
    """Blend full source, path and exact identifiers. Break ties by path."""
    return rank_sources(files, [issue], limit)[0]


def _query(issue: str) -> str:
    query = prose_query(issue[:4096])
    if not query:
        return ""
    identifiers = dict.fromkeys(re.findall(r"[A-Za-z_]\w{2,63}", issue[:4096]))
    terms = [i for i in identifiers if "_" in i or any(c.isupper() for c in i[1:])]
    return " OR ".join([query] + [f'"{term}"' for term in terms[:8]])


def rank_sources(
    files: Iterable[tuple[str, bytes]], issues: Sequence[str], limit: int = 5
) -> list[list[str]]:
    """Index one snapshot once. Preserve duplicates, order and queries without hits."""
    if limit <= 0:
        return [[] for _ in issues]
    queries = [_query(issue) for issue in issues]
    if not any(queries):
        return [[] for _ in issues]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(path,body,identifiers)")
        for path, raw in files:
            text = raw.decode(errors="replace")
            names = re.findall(r"(?m)^\s*(?:async\s+)?(?:def|class)\s+(\w+)", text)
            db.execute("INSERT INTO docs VALUES (?,?,?)", (path, text, " ".join(names)))
        sql = (
            "SELECT path FROM docs WHERE docs MATCH ? "
            "ORDER BY bm25(docs, 3.0, 1.0, 4.0), path LIMIT ?"
        )
        cache: dict[str, list[str]] = {"": []}
        for query in queries:
            if query not in cache:
                cache[query] = [str(row[0]) for row in db.execute(sql, (query, limit))]
        return [cache[query].copy() for query in queries]

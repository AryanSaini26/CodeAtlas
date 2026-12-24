"""Search committed Python sources in one or more repositories. No project imports."""

import hashlib
import re
import sqlite3
import subprocess
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

from codeatlas.search.source import package_source

VERSION = "source-imports-v3"
IMPORT = re.compile(r"(?m)^[ \t]*(?:from|import)[ \t]+([a-zA-Z_]\w*(?:\.\w+)*)")
IDENT = re.compile(r"(?m)^\s*(?:async\s+)?(?:def|class)\s+(\w+)")


def snapshot(
    repo: Path, sha: str, *, polyglot: bool = False, tests: bool = False
) -> Iterator[tuple[str, bytes]]:
    import tarfile

    from .context_pack import EXTENSIONS

    patterns = ["*" + ext for ext in EXTENSIONS] if polyglot else ["*.py"]

    with subprocess.Popen(
        ["git", "archive", "--format=tar", sha, "--", *patterns], cwd=repo, stdout=subprocess.PIPE
    ) as proc:
        assert proc.stdout is not None
        with tarfile.open(fileobj=proc.stdout, mode="r|") as stream:
            for entry in stream:
                if (
                    entry.isfile()
                    and entry.size <= 2_000_000
                    and (
                        tests
                        or package_source(entry.name)
                        or (polyglot and entry.name.endswith(EXTENSIONS))
                    )
                ):
                    handle = stream.extractfile(entry)
                    if handle is not None:
                        yield entry.name, handle.read()
        proc.stdout.read()
        if proc.wait():
            raise RuntimeError("Cannot read revision " + sha)


def build(db: sqlite3.Connection, key: str, sources: Iterable[tuple[str, bytes]]) -> bool:
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS revision(id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS cache(q TEXT PRIMARY KEY, result TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS edges(src TEXT, dst TEXT, PRIMARY KEY(src,dst))")
    db.execute("CREATE INDEX IF NOT EXISTS incoming ON edges(dst)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(path,body,identifiers)")
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Migrate pre-index workspaces atomically, even for an unchanged revision.
        indexed = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'"
        ).fetchone()
        db.execute(
            "CREATE TABLE IF NOT EXISTS aliases(rel TEXT, path TEXT, PRIMARY KEY(rel,path)) WITHOUT ROWID"
        )
        if indexed and db.execute("SELECT 1 FROM revision WHERE id=?", (key,)).fetchone():
            return False
        # Retain unchanged FTS rows. Refresh graph resolution even when only a
        # different package changed (e.g. a once-unique import is now ambiguous).
        prior = (
            {
                path: (rowid, digest)
                for rowid, path, digest in db.execute("SELECT rowid,path,digest FROM fingerprints")
            }
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='fingerprints'").fetchone()
            else {}
        )
        if not prior:
            db.execute("DELETE FROM docs")
        db.execute("CREATE TABLE IF NOT EXISTS fingerprints(path TEXT UNIQUE, digest BLOB)")
        for table in ("cache", "edges", "revision", "aliases"):
            db.execute("DELETE FROM " + table)
        modules: dict[str, set[str]] = defaultdict(set)
        imports: dict[str, set[str]] = {}
        for path, raw in sources:
            text = raw.decode(errors="replace")
            digest = hashlib.sha256(raw).digest()
            old = prior.pop(path, None)
            if not old or old[1] != digest:
                if old:
                    db.execute("DELETE FROM docs WHERE rowid=?", (old[0],))
                    db.execute("DELETE FROM fingerprints WHERE path=?", (path,))
                result = db.execute(
                    "INSERT INTO docs VALUES (?,?,?)", (path, text, " ".join(IDENT.findall(text)))
                )
                db.execute(
                    "INSERT INTO fingerprints(rowid,path,digest) VALUES (?,?,?)",
                    (result.lastrowid, path, digest),
                )
            name = path.split(":", 1)[-1].removeprefix("src/").removesuffix(".py")
            db.execute("INSERT INTO aliases VALUES (?,?)", (name + ".py", path))
            modules[name.removesuffix("/__init__").replace("/", ".")].add(path)
            imports[path] = set(IMPORT.findall(text)) if path.endswith(".py") else set()
        for path, (rowid, _) in prior.items():
            db.execute("DELETE FROM docs WHERE rowid=?", (rowid,))
            db.execute("DELETE FROM fingerprints WHERE path=?", (path,))
        db.executemany(
            "INSERT OR IGNORE INTO edges VALUES (?,?)",
            (
                (path, dest)
                for path, names in imports.items()
                for name in names
                if len(modules.get(name, ())) == 1
                for dest in modules[name]
                if dest != path
            ),
        )
        db.execute("INSERT INTO revision VALUES (?)", (key,))
    return True

"""Design a minimum set of queries to separate four retrieval configurations."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import combinations
from pathlib import Path
from typing import Any

import click

from .investigation.workspace_search import IDENT, snapshot
from .revision_impact import pin
from .search.source import _query

FORMAT = "stratum.fingerprint.v1"
CASES = ("base", "scorer", "index", "both")
PAIRS = tuple(combinations(range(4), 2))
MAX_POOL = 512
Capture = dict[str, Any]
Row = list[list[str]]


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("Invalid search comparison. Check the query labels, revisions and ranks.")


def _names(names: Any, limit: int) -> bool:
    return (
        isinstance(names, list)
        and len(names) <= limit
        and all(
            isinstance(v, str) and re.fullmatch(r"[ -~]{1,240}", v) and v.strip() for v in names
        )
        and len(names) == len(set(names))
    )


def distances(rows: list[Row]) -> tuple[int, ...]:
    return tuple(sum(r[i] != r[j] for r in rows) for i, j in PAIRS)


def minimum(rows: list[Row], errors: int) -> tuple[int, ...]:
    """Exact bounded multicover. Counts cap at 1 or 3 across the six pairs."""
    target = 2 * errors + 1
    goal = (target,) * len(PAIRS)
    source = (0,) * len(PAIRS)
    paths: dict[tuple[int, ...], tuple[int, ...]] = {source: ()}
    copies: Counter[tuple[int, ...]] = Counter()
    for k, row in enumerate(rows):
        pattern = tuple(int(row[i] != row[j]) for i, j in PAIRS)
        copies[pattern] += 1
        # Further identical partitions cannot add evidence beyond the cap.
        if copies[pattern] > target or not any(pattern):
            continue
        for state, path in list(paths.items()):
            nxt = tuple(min(target, s + step) for s, step in zip(state, pattern, strict=True))
            candidate = (*path, k)
            previous = paths.get(nxt)
            if previous is None or (len(candidate), candidate) < (len(previous), previous):
                paths[nxt] = candidate
    return paths.get(goal, ())


def _validate(
    commits: list[str], depth: int, errors: int, queries: list[str], ranks: list[Row], limit: int
) -> None:
    _check(type(depth) is int and 1 <= depth <= 5 and type(errors) is int and errors in (0, 1))
    _check(_names(commits, 2) and len(commits) == 2)
    _check(all(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", s) for s in commits))
    _check(_names(queries, limit) and len(queries) > 0)
    _check(isinstance(ranks, list) and len(ranks) == len(queries))
    for row in ranks:
        _check(isinstance(row, list) and len(row) == 4 and all(_names(r, depth) for r in row))


def verify(data: Capture) -> Capture:
    _check(
        set(data)
        == {"format", "commits", "depth", "errors", "queries", "ranks", "observed", "build"}
    )
    _check(data["format"] == FORMAT)
    depth, errors, queries = data["depth"], data["errors"], data["queries"]
    ranks, observed = data["ranks"], data["observed"]
    _validate(data["commits"], depth, errors, queries, ranks, 18)
    _check(isinstance(observed, list) and len(observed) == len(queries))
    _check(all(actual is None or _names(actual, depth) for actual in observed))
    build = data["build"]
    reported = None
    if build is not None:
        _check(isinstance(build, dict) and set(build) == {"commit", "scorer"})
        _check(
            isinstance(build["commit"], str)
            and bool(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", build["commit"]))
        )
        _check(build["scorer"] in ("plain", "weighted"))
        reported = "outside"
        if build["commit"] in data["commits"]:
            reported = CASES[
                2 * data["commits"].index(build["commit"]) + int(build["scorer"] == "weighted")
            ]
    separation = min(distances(ranks))
    _check(separation > 2 * errors)
    missing = [queries[i] for i, x in enumerate(observed) if x is None]
    conflicts = {
        name: [queries[i] for i, x in enumerate(observed) if x is not None and ranks[i][c] != x]
        for c, name in enumerate(CASES)
    }
    possible = [name for name, bad in conflicts.items() if len(bad) <= errors]
    status = (
        "inconsistent"
        if not possible
        else "incomplete"
        if missing
        else "conflict"
        if conflicts[possible[0]]
        else "consistent"
    )
    return dict(
        status=status,
        reported=reported,
        ready=status == "consistent" and possible == [reported],
        matches=possible,
        disagreements=conflicts,
        missing=missing,
        distance=separation,
    )


def _index(db: sqlite3.Connection, repo: Path, sha: str, discover: bool) -> list[str]:
    db.execute("CREATE VIRTUAL TABLE docs USING fts5(path,body,identifiers)")
    names: set[str] = set()
    total = 0
    for path, raw in snapshot(repo, sha):
        total += len(raw)
        if total > 64 * 1024 * 1024:
            raise ValueError("Use a smaller checkout (up to 64 MiB of package Python).")
        text = raw.decode(errors="replace")
        terms = IDENT.findall(text)
        if discover:
            names.update(
                t
                for t in terms
                if "_" in t and 6 < len(t) <= 64 and not t.startswith("_") and t.isascii()
            )
        db.execute("INSERT INTO docs VALUES (?,?,?)", (path, text, " ".join(terms)))
    return sorted(names)[:MAX_POOL]


def _rank(db: sqlite3.Connection, query: str, depth: int, boosted: bool) -> list[str]:
    sql = "SELECT path FROM docs WHERE docs MATCH ? ORDER BY bm25(docs,?,1,?), path LIMIT ?"
    w = (3, 4) if boosted else (1, 1)
    return [row[0] for row in db.execute(sql, (_query(query), *w, depth))]


def plan(
    repo: Path, base: str, head: str, depth: int, errors: int, queries: list[str] | None
) -> tuple[Capture, int]:
    commits = [pin(repo, r) for r in (base, head)]
    if commits[0] == commits[1]:
        raise ValueError("Choose two different revisions.")
    rows: list[Row] = []
    for commit in commits:
        with closing(sqlite3.connect(":memory:")) as db:
            auto = _index(db, repo, commit, queries is None)
            if queries is None:
                queries = auto
            if not _names(queries, MAX_POOL) or not queries or any(not _query(q) for q in queries):
                raise ValueError(
                    "Use 1–512 distinct, nonempty ASCII search terms with up to 240 characters each."
                )
            if not rows:
                rows = [[] for _ in queries]
            for query, row in zip(queries, rows, strict=True):
                row.extend(_rank(db, query, depth, b) for b in (False, True))
    assert queries is not None
    return _select(commits, depth, errors, queries, rows), len(queries)


def _select(
    commits: list[str], depth: int, errors: int, queries: list[str], rows: list[Row]
) -> Capture:
    _validate(commits, depth, errors, queries, rows, MAX_POOL)
    indexes = minimum(rows, errors)
    if not indexes:
        ds = distances(rows)
        i, j = PAIRS[ds.index(min(ds))]
        raise ValueError(
            f"Cannot separate {CASES[i]} and {CASES[j]}. Only {min(ds)} of {len(rows)} probes differ, need {2 * errors + 1}. Try more queries or a larger depth."
        )
    result = dict(
        format=FORMAT,
        commits=commits,
        depth=depth,
        errors=errors,
        queries=[queries[i] for i in indexes],
        ranks=[rows[i] for i in indexes],
        observed=[None] * len(indexes),
        build=None,
    )
    verify(result)
    return result


def _save(output: Path, data: Capture) -> None:
    payload = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    with output.open("x", encoding="utf8") as f:
        f.write(payload)


@click.command()
@click.argument("base")
@click.argument("head")
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path), default=".")
@click.option("--depth", type=click.IntRange(1, 5), default=3, show_default=True)
@click.option("--errors", type=click.IntRange(0, 1), default=1, show_default=True)
@click.option(
    "--queries",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="One query per line. Default: public identifiers in the base revision.",
)
@click.option("--out", type=click.Path(path_type=Path), required=True)
def fingerprint(
    repo: Path, base: str, head: str, depth: int, errors: int, queries: Path | None, out: Path
) -> None:
    """Plan a search rollout check across two Git snapshots and two BM25 scorers."""
    try:
        terms = None
        if queries:
            with queries.open("rb") as stream:
                raw = stream.read(131073)
            _check(len(raw) <= 131072)
            terms = raw.decode().splitlines()
        data, count = plan(repo, base, head, depth, errors, terms)
        _save(out, data)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        f"Selected {len(data['queries'])} of {count} queries at depth {depth}. Fill observed results before verifying."
    )


@click.command("observe-search")
@click.argument("capture", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path), default=".")
@click.option("--ref", required=True)
@click.option("--scorer", type=click.Choice(["plain", "weighted"]), required=True)
@click.option("--out", type=click.Path(path_type=Path), required=True)
def observe_search(capture: Path, repo: Path, ref: str, scorer: str, out: Path) -> None:
    """Run the planned queries against a fresh, local SQLite index."""
    from .rollout import LIMIT, _unique

    try:
        with capture.open("rb") as stream:
            payload = stream.read(LIMIT + 1)
        _check(len(payload) <= LIMIT)
        data = json.loads(payload.decode(), object_pairs_hook=_unique)
        _check(isinstance(data, dict))
        verify(data)
        commit = pin(repo, ref)
        data["build"] = {"commit": commit, "scorer": scorer}
        with closing(sqlite3.connect(":memory:")) as db:
            _index(db, repo, commit, False)
            data["observed"] = [
                _rank(db, q, data["depth"], scorer == "weighted") for q in data["queries"]
            ]
        verify(data)
        _save(out, data)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Observed {commit} using {scorer} weights on SQLite {sqlite3.sqlite_version}.")


@click.command("select-probes")
@click.argument("pool", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--errors", type=click.IntRange(0, 1), default=1, show_default=True)
@click.option("--out", type=click.Path(path_type=Path), required=True)
def select_probes(pool: Path, errors: int, out: Path) -> None:
    """Find a minimum query set in an export from an existing retrieval service."""
    from .rollout import _unique

    try:
        with pool.open("rb") as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        _check(len(raw) <= 4 * 1024 * 1024)
        data = json.loads(raw.decode(), object_pairs_hook=_unique)
        _check(
            isinstance(data, dict)
            and set(data) == {"format", "commits", "depth", "queries", "ranks"}
            and data["format"] == "stratum.rankings.v1"
        )
        result = _select(data["commits"], data["depth"], errors, data["queries"], data["ranks"])
        _save(out, result)
    except (ValueError, RuntimeError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        f"Selected {len(result['queries'])} of {len(data['queries'])} queries. Collect each reply and record the observed build separately."
    )

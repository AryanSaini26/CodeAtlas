"""Trace first-result losses, then replay file and edit changes in a disposable FTS index."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import tarfile
from collections import defaultdict
from contextlib import closing
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from typing import Any

import click

from .fingerprint import _rank
from .investigation.workspace_search import IDENT, snapshot
from .revision_impact import pin
from .search.source import _query

FORMAT = "stratum.rank-history.v1"
MIB = 1024**2
Files = dict[str, bytes]
Report = dict[str, Any]


def _revisions(repo: Path, base: str, head: str) -> list[str]:
    start, end = pin(repo, base), pin(repo, head)
    chain = subprocess.check_output(
        ["git", "rev-list", "--first-parent", "-65", end], cwd=repo, text=True
    ).splitlines()
    if start == end or start not in chain:
        raise ValueError("Use 2–65 commits on one first-parent chain, oldest first.")
    return chain[: chain.index(start) + 1][::-1]


def _files(repo: Path, commit: str) -> Files:
    files: Files = {}
    size = 0
    for path, body in snapshot(repo, commit):
        size += len(body)
        if size > 16 * MIB or len(files) >= 8192:
            raise ValueError("Each revision can include up to 16 MiB and 8,192 package files.")
        if not path.isprintable() or len(path) > 240:
            raise ValueError("Use printable source paths of at most 240 characters.")
        files[path] = body
    return files


def _insert(db: sqlite3.Connection, path: str, raw: bytes) -> list[str]:
    body = raw.decode(errors="replace")
    labels = IDENT.findall(body)
    db.execute("INSERT INTO docs VALUES (?,?,?)", (path, body, " ".join(labels)))
    return labels


def _index(db: sqlite3.Connection, files: Files) -> dict[str, list[str]]:
    db.execute("CREATE VIRTUAL TABLE docs USING fts5(path,body,identifiers)")
    owners: dict[str, list[str]] = defaultdict(list)
    for path, raw in files.items():
        for name in _insert(db, path, raw):
            if re.fullmatch("[A-Za-z][A-Za-z_0-9]{4,63}", name):
                owners[name].append(path)
    return owners


def _trial(
    db: sqlite3.Connection,
    query: str,
    target: str,
    path: str,
    previous: bytes | None,
    partner: tuple[str, bytes | None] | None = None,
) -> str | None:
    """A missing or duplicated target makes a comparison uninformative."""
    db.execute("SAVEPOINT trial")
    try:
        changes = [(path, previous)]
        if partner is not None:
            changes.append(partner)
        for name, body in changes:
            db.execute("DELETE FROM docs WHERE path=?", (name,))
            labels = [] if body is None else _insert(db, name, body)
            if labels.count(query) != int(name == target):
                return None
        return next(iter(_rank(db, query, 1, True)), None)
    finally:
        db.execute("ROLLBACK TO trial")
        db.execute("RELEASE trial")


def _diagnose(before: Files, after: Files, query: str, target: str) -> Report:
    changed = [
        path for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)
    ]
    report: Report = {"changed": len(changed), "files": [], "edits": [], "skip": None}
    if len(changed) > 16:
        return {**report, "skip": "file-limit"}
    with closing(sqlite3.connect(":memory:")) as db:
        _index(db, after)
        restored = []
        for path in changed:
            top = _trial(db, query, target, path, before.get(path))
            report["files"].append(dict(path=path, top=top))
            if top == target:
                restored.append(path)
        # A pair can restore the target even when neither file does alone.
        # Reuse the same index for at most 28 additional savepoint trials.
        if not restored and 2 <= len(changed) <= 8:
            report["pairs"] = []
            for i, j in combinations(range(len(changed)), 2):
                left, right = changed[i], changed[j]
                partner = (right, before.get(right))
                top = _trial(db, query, target, left, before.get(left), partner)
                report["pairs"].append(dict(left=i, right=j, top=top))
        if len(restored) != 1 or restored[0] not in before or restored[0] not in after:
            return {**report, "skip": "no-single-file"}
        path = restored[0]
        if max(len(before[path]), len(after[path])) > 256 * 1024:
            return {**report, "skip": "size-limit"}
        old, new = (files[path].splitlines(keepends=True) for files in (before, after))
        if max(len(old), len(new)) > 4000:
            return {**report, "skip": "size-limit"}
        changes = [op for op in SequenceMatcher(None, old, new).get_opcodes() if op[0] != "equal"]
        if len(changes) > 64:
            return {**report, "skip": "edit-limit"}
        for _, a, b, c, d in changes:
            trial = b"".join(new[:c] + old[a:b] + new[d:])
            mentions = any(
                query.lower().encode() in b"".join(part).lower() for part in (old[a:b], new[c:d])
            )
            report["edits"].append(
                dict(
                    start=c + 1,
                    count=d - c,
                    oldStart=a + 1,
                    oldCount=b - a,
                    mentions=mentions,
                    top=_trial(db, query, target, path, trial),
                )
            )
    return report


def _base(
    db: sqlite3.Connection, owners: dict[str, list[str]], queries: tuple[str, ...]
) -> dict[str, str]:
    candidates = sorted(n for n in owners if len(owners[n]) == 1 and _query(n))
    if len(queries) != len(set(queries)) or not 0 < len(queries or candidates) <= 512:
        raise ValueError("Supply 1–512 distinct query names when discovery finds none or over 512.")
    chosen = {
        name: owners[name][0]
        for name in queries or candidates
        if name in candidates and _rank(db, name, 1, True) == owners[name]
    }
    if not chosen or queries and len(chosen) != len(queries):
        raise ValueError("Each query must have one eligible declaration that ranks first at base.")
    return chosen


def trace(repo: Path, base: str, head: str, queries: tuple[str, ...] = ()) -> Report:
    """Compare each adjacent pair. A move or duplicate breaks continuity."""
    commits = _revisions(repo, base, head)
    previous: Files | None = None
    targets: dict[str, str] = {}
    states: dict[str, str] = defaultdict(str)
    leaders: dict[str, list[str | None]] = defaultdict(list)
    total = 0
    for sha in commits:
        files = _files(repo, sha)
        total += sum(map(len, files.values()))
        if total > 256 * MIB:
            raise ValueError("Use a shorter range (up to 256 MiB of package Python in total).")
        if previous == files:
            for n in targets:
                states[n] += states[n][-1]
                leaders[n].append(leaders[n][-1])
            continue
        with closing(sqlite3.connect(":memory:")) as db:
            owners = _index(db, files)
            if previous is None:
                targets = _base(db, owners, queries)
            for n, target in targets.items():
                top = None if owners.get(n) != [target] else next(iter(_rank(db, n, 1, True)), None)
                leaders[n].append(top)
                states[n] += "?" if top is None else "+" if top == target else "-"
        previous = files

    losses = [n for n in targets if "+-" in states[n]]
    hidden = [n for n in losses if states[n].endswith("+") and "?" not in states[n]]
    focus = next(iter(hidden or losses or targets))
    replay = None
    if focus in losses:
        i = states[focus].index("+-") + 1
        replay = _diagnose(
            _files(repo, commits[i - 1]), _files(repo, commits[i]), focus, targets[focus]
        )
    return dict(
        format=FORMAT,
        commits=commits,
        focus=focus,
        leaders=leaders[focus],
        replay=replay,
        traces=[dict(name=n, path=path, states=states[n]) for n, path in targets.items()],
    )


@click.command("rank-history")
@click.argument("base")
@click.argument("head")
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path), default=".")
@click.option("--query", multiple=True, help="Public Python declaration name, 5–64 characters.")
@click.option("--out", type=click.Path(dir_okay=False, path_type=Path))
@click.option(
    "--fail-on-drop", is_flag=True, help="Exit 1 on any drop or 2 on incomplete evidence."
)
def rank_history(
    repo: Path, base: str, head: str, query: tuple[str, ...], out: Path | None, fail_on_drop: bool
) -> None:
    """Check every first-parent revision for losses of first place in local BM25 search."""
    try:
        report = trace(repo, base, head, query)
        payload = json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(payload.encode()) > MIB:
            raise ValueError("Limit the query list to keep the capture under 1 MiB.")
        if out:
            out.write_text(payload, encoding="utf-8")
        else:
            click.echo(payload, nl=False)
    except (
        ValueError,
        OSError,
        RuntimeError,
        sqlite3.Error,
        subprocess.SubprocessError,
        tarfile.TarError,
    ) as exc:
        raise click.UsageError(str(exc)) from exc
    rows = report["traces"]
    lost = sum("+-" in r["states"] for r in rows)
    gaps = sum("?" in r["states"] for r in rows)
    click.echo(
        f"{len(report['commits'])} commits · {len(rows)} names · {lost} lost first place · "
        f"{gaps} with gaps · focus {report['focus']}",
        err=True,
    )
    if fail_on_drop and (lost or gaps):
        raise click.exceptions.Exit(1 if lost else 2)

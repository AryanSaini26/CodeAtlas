"""Identify remaining explanations of routed search responses on a frozen index."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import click

from codeatlas import fingerprint, probe_plan

LIMIT = 2**20
FORMAT = "stratum.rollout.v1"


def _require(ok: bool) -> None:
    if not ok:
        raise ValueError("Expected a valid stratum.rollout.v1 capture with a single layout")


def _unique(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    record = dict(fields)
    _require(len(record) == len(fields))
    return record


def _ids(values: Any, bound: int, *, result: bool = False) -> tuple[int, ...]:
    _require(isinstance(values, list) and (len(values) == 5 if result else len(values) <= bound))
    _require(all(type(i) is int and 0 <= i < bound for i in values))
    _require(len(values) == len(set(values)))
    return tuple(sorted(values))


def analyze(raw: bytes) -> dict[str, Any]:
    """Plan one additional query, minimizing unresolved pairs without assuming a prior."""
    _require(len(raw) <= LIMIT)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if isinstance(data, dict) and data.get("format") == fingerprint.FORMAT:
        return fingerprint.verify(data)
    if isinstance(data, dict) and data.get("format") == probe_plan.FORMAT:
        return probe_plan.verify(data)
    _require(
        isinstance(data, dict)
        and set(data) == {"format", "layout", "shards", "queries", "states", "observed"}
    )
    _require(data["format"] == FORMAT)
    layout, n, queries, states, observed = (
        data[k] for k in ("layout", "shards", "queries", "states", "observed")
    )
    _require(isinstance(layout, str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", layout)))
    _require(type(n) is int and 1 <= n <= 128)
    _require(isinstance(queries, list) and 1 <= len(queries) <= 128)
    _require(
        all(type(q) is int and 0 <= q < 2**31 for q in queries)
        and len(set(queries)) == len(queries)
    )
    _require(isinstance(states, list) and 1 <= len(states) <= 4096)
    _require(
        isinstance(observed, dict)
        and set(observed) == {"layout", "results"}
        and observed["layout"] == layout
    )
    actual = observed["results"]
    _require(isinstance(actual, list) and len(actual) == len(queries))
    seen = {i: _ids(row, 2**31, result=True) for i, row in enumerate(actual) if row is not None}
    known: set[tuple[int, ...]] = set()
    remaining: list[tuple[int, ...]] = []
    partitions: dict[int, Counter[tuple[int, ...]]] = {
        q: Counter() for i, q in enumerate(queries) if i not in seen
    }
    for state in states:
        _require(isinstance(state, dict) and set(state) == {"stale", "results"})
        stale = _ids(state["stale"], n)
        _require(stale not in known)
        known.add(stale)
        results = state["results"]
        _require(isinstance(results, list) and len(results) == len(queries))
        rows = [_ids(row, 2**31, result=True) for row in results]
        if all(rows[i] == row for i, row in seen.items()):
            remaining.append(stale)
            for i, q in enumerate(queries):
                if i not in seen:
                    partitions[q][rows[i]] += 1

    costs = {
        q: sum(count * (count - 1) // 2 for count in groups.values())
        for q, groups in partitions.items()
        if len(groups) > 1
    }
    probe = min(costs, key=lambda q: costs[q]) if costs else None
    status = (
        "no_match"
        if not remaining
        else "verify_workers"
        if len(remaining) == 1
        else "probe"
        if costs
        else "unresolved"
    )
    return {
        "layout": layout,
        "tested": [queries[i] for i in seen],
        "modeled": len(states),
        "matches": [list(s) for s in remaining],
        "status": status,
        "next_query": probe,
        "pairs_after": costs.get(probe) if probe is not None else None,
    }


@click.command()
@click.argument("capture", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--require-complete",
    is_flag=True,
    help="Exit 2 unless a v2 plan has all responses and one candidate.",
)
@click.option(
    "--expect",
    type=click.Choice(fingerprint.CASES),
    help="Require a complete, conflict-free fingerprint and matching build labels.",
)
def rollout(capture: Path, require_complete: bool, expect: str | None) -> None:
    """Compare a routed search capture with the modeled configurations."""
    try:
        with capture.open("rb") as stream:
            report = analyze(stream.read(LIMIT + 1))
    except (ValueError, OSError, RecursionError) as exc:
        raise click.ClickException(
            "Invalid rollout capture. Check the layout, query and result IDs."
        ) from exc
    click.echo(json.dumps(report, indent=2))
    if expect and (not report.get("ready") or report["matches"] != [expect]):
        raise click.exceptions.Exit(2)
    if require_complete and (report["status"] != "verify_workers" or report.get("missing", True)):
        raise click.exceptions.Exit(2)

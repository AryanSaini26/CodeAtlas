"""Bounded offline verification of two-version top-five search rollouts.

The reference is a ranked merge of candidates, one copy of each document for
each scorer. Never enumerate a user-defined catalog larger than 2**16 states.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

FORMAT = "stratum.rollout.v2"
Rank = list[tuple[int, int, int]]
Result = tuple[int, ...]


def _check(condition: bool) -> None:
    if not condition:
        raise ValueError("Expected a bounded two-version rollout plan and observation")


def _identifier(value: Any) -> bool:
    return type(value) is int and 0 <= value < 2**31


def _label(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", value) is not None


def _rank(raw: Any, shards: int, placement: dict[int, int]) -> Rank:
    _check(isinstance(raw, list) and 10 <= len(raw) <= 256)
    copies: set[tuple[int, int]] = set()
    rank: Rank = []
    for row in raw:
        _check(isinstance(row, list) and len(row) == 3 and all(_identifier(n) for n in row))
        doc, shard, version = row
        _check(shard < shards and version <= 1 and placement.setdefault(doc, shard) == shard)
        _check((doc, version) not in copies)
        copies.add((doc, version))
        bit = 1 << shard
        rank.append((doc, bit, bit * version))
    _check(all((doc, 1 - ver) in copies for doc, ver in copies))
    return rank


def top(rank: Rank, mask: int) -> Result:
    """Return membership only, with the precedence specified in the reference."""
    hits: list[int] = []
    for doc, bit, needed in rank:
        if (mask & bit) == needed:
            hits.append(doc)
            if len(hits) == 5:
                return tuple(sorted(hits))
    raise ValueError("Need five candidates")


def _read_layout(raw: Any) -> tuple[str, ...]:
    _check(
        isinstance(raw, dict)
        and set(raw) == {"snapshot", "placement", "route", "tie_break", "cache", "current", "old"}
        and all(_label(v) for v in raw.values())
        and raw["current"] != raw["old"]
    )
    return tuple(raw[key] for key in sorted(raw))


def verify(data: dict[str, Any]) -> dict[str, Any]:
    """Refuse unknown layouts or versions, and bound even empty matches in reports."""
    _check(set(data) == {"format", "plan", "observed"} and data["format"] == FORMAT)
    plan, observed = data["plan"], data["observed"]
    _check(isinstance(plan, dict) and set(plan) == {"layout", "shards", "queries", "ranks"})
    _check(isinstance(observed, dict) and set(observed) == {"layout", "rankers", "results"})
    n, queries, raw, actual = plan["shards"], plan["queries"], plan["ranks"], observed["results"]
    _check(type(n) is int and 1 <= n <= 16)
    _check(
        isinstance(queries, list)
        and 1 <= len(queries) <= 8
        and all(_identifier(q) for q in queries)
        and len(set(queries)) == len(queries)
    )
    _check(all(isinstance(x, list) and len(x) == len(queries) for x in (raw, actual)))
    placement: dict[int, int] = {}
    ranks = [_rank(row, n, placement) for row in raw]
    seen: dict[int, Result] = {}
    for i, ids in enumerate(actual):
        if ids is not None:
            _check(
                isinstance(ids, list)
                and len(ids) == 5
                and all(_identifier(v) for v in ids)
                and len(set(ids)) == 5
            )
            seen[i] = tuple(sorted(ids))

    allowed = plan["layout"]
    same = _read_layout(allowed) == _read_layout(observed["layout"])
    rankers = observed["rankers"]
    _check(isinstance(rankers, list) and all(_label(v) for v in rankers))
    if not same or not rankers or not set(rankers) <= {allowed["current"], allowed["old"]}:
        return {"status": "layout_unverified", "matches": [], "next_query": None}

    remaining = [
        mask
        for mask in range(1 << n)
        if all(top(ranks[i], mask) == result for i, result in seen.items())
    ]
    missing = [i for i in range(len(queries)) if i not in seen]
    costs: dict[int, int] = {}
    for i in missing:
        groups = Counter(top(ranks[i], mask) for mask in remaining)
        if len(groups) > 1:
            costs[queries[i]] = sum(size * (size - 1) // 2 for size in groups.values())
    probe = min(costs, key=costs.__getitem__) if costs else None
    if not remaining:
        status = "no_match"
    elif probe is not None:
        status = "probe"
    elif len(remaining) != 1:
        status = "unresolved"
    elif missing:
        # A unique partial match still lacks the other responses as a cross-check.
        status = "incomplete"
        probe = queries[missing[0]]
    else:
        status = "verify_workers"
    return {
        "status": status,
        "modeled": 1 << n,
        "tested": [queries[i] for i in seen],
        "missing": [queries[i] for i in missing],
        "match_count": len(remaining),
        "matches": [[j for j in range(n) if mask & (1 << j)] for mask in remaining[:16]],
        "next_query": probe,
        "pairs_after": costs.get(probe) if probe is not None else None,
    }

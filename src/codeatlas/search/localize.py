"""Suggest files to inspect, preserving the symbol evidence behind each suggestion."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from codeatlas.graph.store import GraphStore
from codeatlas.models import Symbol
from codeatlas.search.prose import prose_query, search_prose

_NOISE = frozenset("fix fixes fixed bug error when add support update issue".split())


@dataclass(frozen=True)
class Location:
    file: str
    line: int
    symbol: str
    evidence: tuple[str, ...]
    score: float


def words(text: str) -> set[str]:
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", text)
    return set(re.findall(r"[^\W_]+", split.lower())) - _NOISE


def rank_files(query: str, hits: list[Symbol], limit: int) -> list[Location]:
    """Keep each file once. Promote only explicit name or module matches."""
    tokens = words(prose_query(query))
    if not tokens or limit <= 0:
        return []
    whole = {s.lower() for s in re.findall(r"[a-zA-Z_]\w{2,}", query[:4096])} - _NOISE
    grouped: dict[str, list[tuple[float, Symbol, set[str]]]] = {}
    seen: set[str] = set()
    for rank, hit in enumerate(hits, 1):
        if hit.id in seen:
            continue
        seen.add(hit.id)
        stem = PurePosixPath(hit.file_path).stem.lower().strip("_")
        exact = {hit.name.lower(), stem} & whole
        # Only an entire identifier can move a file, never a generic token
        # from a long compound name. Original retrieval rank breaks ties.
        score = 1 / rank + 2 * len(exact)
        grouped.setdefault(hit.file_path, []).append((score, hit, exact))
    results = []
    for path, matches in grouped.items():
        matches.sort(key=lambda m: -m[0])
        score, best, evidence = matches[0]
        results.append(
            Location(
                file=path,
                line=best.span.start.line + 1,
                symbol=best.qualified_name,
                evidence=tuple(sorted(evidence)),
                score=round(score, 6),
            )
        )
    # Keep the five distinct files surfaced by the lexical baseline. Only the
    # ordering within that set changes. Lower hits stay in original file order.
    top = sorted(results[:5], key=lambda row: (-row.score, row.file))
    return (top + results[5:])[:limit]


def locate_files(
    store: GraphStore, query: str, *, limit: int = 5, prefer_identifiers: bool = False
) -> list[Location]:
    """Rank files for an issue title without reading the working tree or using a model."""
    if limit <= 0:
        return []
    kinds = ["function", "method", "class"]
    results = search_prose(store, query[:4096], limit=100, kind_filter=kinds)
    ranking = rank_files(query, results, 100)
    if not prefer_identifiers:
        order = dict.fromkeys(hit.file_path for hit in results)
        positions = {path: i for i, path in enumerate(order)}
        ranking.sort(key=lambda row: positions[row.file])
    return ranking[:limit]

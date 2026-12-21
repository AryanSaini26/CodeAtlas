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
    """Bound repeated evidence from a large module. Boost exact path and name matches."""
    tokens = words(prose_query(query))
    if not tokens or limit <= 0:
        return []
    grouped: dict[str, list[tuple[float, Symbol, set[str]]]] = {}
    seen: set[str] = set()
    for rank, hit in enumerate(hits, 1):
        if hit.id in seen:
            continue
        seen.add(hit.id)
        file_words = tokens & words(str(PurePosixPath(hit.file_path).with_suffix("")))
        names = tokens & words(hit.name)
        score = 6 / (rank + 5) + 1.5 * len(names) + 1.2 * len(file_words)
        grouped.setdefault(hit.file_path, []).append((score, hit, names | file_words))
    results = []
    for path, matches in grouped.items():
        matches.sort(key=lambda m: -m[0])
        score, best, evidence = matches[0]
        extra = sum(min(1.0, value) for value, _, _ in matches[1:3])
        results.append(
            Location(
                file=path,
                line=best.span.start.line + 1,
                symbol=best.qualified_name,
                evidence=tuple(sorted(evidence)),
                score=round(score + 0.15 * extra, 6),
            )
        )
    # Keep the five distinct files surfaced by the lexical baseline. Only the
    # ordering within that set changes. Lower hits stay in original file order.
    top = sorted(results[:5], key=lambda row: (-row.score, row.file))
    return (top + results[5:])[:limit]


def locate_files(store: GraphStore, query: str, *, limit: int = 5) -> list[Location]:
    """Rank files for an issue title without reading the working tree or using a model."""
    if limit <= 0:
        return []
    kinds = ["function", "method", "class"]
    results = search_prose(store, query[:4096], limit=100, kind_filter=kinds)
    return rank_files(query, results, limit)

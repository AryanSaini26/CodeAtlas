"""Bounded, intent-aware retrieval for symbols and their neighbours."""

from __future__ import annotations

import re

from codeatlas.graph.store import GraphStore
from codeatlas.models import Symbol, SymbolKind


def _terms(text: str) -> set[str]:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return set(re.findall(r"[a-z0-9]+", split.lower()))


def definitions(
    store: GraphStore,
    query: str,
    candidates: list[Symbol],
    *,
    expand: bool,
) -> list[Symbol]:
    """Keep qualified identities distinct and expand only a bounded first hop."""
    parts = _terms(query)
    if not parts:
        return []
    prefix = query.strip().lower()
    want_test = bool(parts & {"test", "tests", "testing"})
    want_callers = bool(parts & {"caller", "callers", "calls", "uses", "impact"})
    pool = {s.id: s for s in candidates}
    for word in sorted(parts, key=lambda w: (-len(w), w))[:8]:
        if len(word) >= 3:
            for sym in store.search(word, limit=12):
                pool.setdefault(sym.id, sym)

    # A good file hit can be an import. Revisit the actual declarations.
    paths = dict.fromkeys(s.file_path for s in pool.values())
    for path in list(paths)[:6]:
        for sym in store.get_symbols_in_file(path)[:500]:
            if parts & _terms(sym.qualified_name):
                pool.setdefault(sym.id, sym)
    order = {key: n for n, key in enumerate(pool)}
    neighbours: set[str] = set()

    def score(s: Symbol) -> float:
        if s.kind == SymbolKind.IMPORT:
            return -100.0
        name = s.name.lower()
        tokens = _terms(s.qualified_name)
        hits = parts & tokens
        value = 12 * len(hits) / max(1, len(tokens)) + 7 * len(hits)
        if s.qualified_name.lower() == prefix:
            value += 100
        elif name == prefix:
            value += 60
        elif name in prefix.split():
            value += 12
        if s.kind in {SymbolKind.CLASS, SymbolKind.METHOD, SymbolKind.FUNCTION}:
            value += 4
        if s.is_test != want_test:
            value -= 14
        if s.id in neighbours:
            value += 18 if want_callers else 3
        return value + 4 / (1 + order.get(s.id, len(order)))

    def rank() -> list[Symbol]:
        return sorted(pool.values(), key=lambda s: (-score(s), s.id))

    if expand:
        for seed in rank()[:5]:
            incoming = store.get_dependents(seed.id)[:12]
            outgoing = store.get_dependencies(seed.id)[:12]
            ids = [r.source_id for r in incoming] + [r.target_id for r in outgoing]
            for symbol_id in ids:
                neighbours.add(symbol_id)
                if symbol_id not in pool:
                    linked = store.get_symbol_by_id(symbol_id)
                    if linked is not None:
                        pool[symbol_id] = linked
    return [s for s in rank() if s.kind != SymbolKind.IMPORT][:60]

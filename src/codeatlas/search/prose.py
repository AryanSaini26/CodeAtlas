"""Build a bounded, literal FTS5 query from a natural-language description."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from codeatlas.graph.store import GraphStore
    from codeatlas.models import Symbol

_WORD = re.compile(r"[^\W_]+")
_SKIP = frozenset(
    "a an and are as at be by for from how in is it of on or that the this to with".split()
)


def prose_query(text: str) -> str:
    """Treat punctuation and query operators as text, never as FTS syntax."""
    words = dict.fromkeys(_WORD.findall(text[:4096].lower()))
    terms = [word for word in words if word not in _SKIP and len(word) <= 64]
    return " OR ".join(f'"{word}"' for word in terms[:16])


def search_prose(
    store: GraphStore,
    text: str,
    *,
    limit: int = 20,
    kind_filter: str | list[str] | None = None,
) -> list[Symbol]:
    """Use SQLite's term frequencies to rank partial matches without embeddings."""
    query = prose_query(text)
    if not query or limit <= 0:
        return []
    return store.search(query, limit=limit, kind_filter=kind_filter)

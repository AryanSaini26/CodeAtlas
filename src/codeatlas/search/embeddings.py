"""Embedding pipeline using sentence-transformers and FAISS for semantic search."""

from __future__ import annotations

from pathlib import Path

import faiss
import numpy as np
from numpy.typing import NDArray

from codeatlas.graph.store import GraphStore
from codeatlas.models import Symbol

DEFAULT_MODEL = "all-MiniLM-L6-v2"


def _symbol_text(sym: Symbol) -> str:
    """Build a searchable text representation of a symbol."""
    parts = [sym.qualified_name.replace(".", " "), sym.kind.value]
    if sym.signature:
        parts.append(sym.signature)
    if sym.docstring:
        parts.append(sym.docstring)
    return " ".join(parts)


class SemanticIndex:
    """FAISS-backed semantic search over code symbols."""

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self._model_name = model_name
        self._model: object | None = None
        self._index: faiss.Index | None = None
        self._symbol_ids: list[str] = []
        self._dimension: int = 0

    def _get_model(self) -> object:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self._model_name)
        return self._model

    def _encode(self, texts: list[str]) -> NDArray[np.float32]:
        model = self._get_model()
        embeddings: NDArray[np.float32] = model.encode(  # type: ignore[attr-defined]
            texts, normalize_embeddings=True, show_progress_bar=False
        )
        return embeddings.astype(np.float32)

    def build_from_store(self, store: GraphStore) -> int:
        """Build the FAISS index from all symbols in the graph store."""
        conn = store._conn
        rows = conn.execute(
            "SELECT id, name, qualified_name, kind, file_path, "
            "start_line, start_col, end_line, end_col, "
            "docstring, signature, decorators, language FROM symbols"
        ).fetchall()

        if not rows:
            return 0

        symbols = [store._row_to_symbol(r) for r in rows]
        texts = [_symbol_text(s) for s in symbols]
        self._symbol_ids = [s.id for s in symbols]

        embeddings = self._encode(texts)
        self._dimension = embeddings.shape[1]

        index = faiss.IndexFlatIP(self._dimension)
        index.add(embeddings)
        self._index = index

        return len(self._symbol_ids)

    def search(self, query: str, store: GraphStore, limit: int = 20) -> list[tuple[Symbol, float]]:
        """Search for symbols similar to the query text.

        Returns list of (symbol, similarity_score) tuples.
        """
        index = self._index
        if index is None or index.ntotal == 0:
            return []

        query_embedding = self._encode([query])
        scores, indices = index.search(query_embedding, min(limit, index.ntotal))

        results: list[tuple[Symbol, float]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            symbol_id = self._symbol_ids[idx]
            # A vector points at a qualified ID, not a short name. Looking up
            # "Class.method" in the name column silently drops method hits.
            sym = store.get_symbol_by_id(symbol_id)
            if sym is not None:
                results.append((sym, float(score)))

        return results

    def save(self, path: Path) -> None:
        """Save the FAISS index and metadata to disk."""
        if self._index is None:
            return
        faiss.write_index(self._index, str(path / "codeatlas.faiss"))
        ids_path = path / "codeatlas_ids.txt"
        ids_path.write_text("\n".join(self._symbol_ids))

    def load(self, path: Path) -> bool:
        """Load a previously saved FAISS index."""
        index_path = path / "codeatlas.faiss"
        ids_path = path / "codeatlas_ids.txt"
        if not index_path.exists() or not ids_path.exists():
            return False

        loaded_index = faiss.read_index(str(index_path))
        ids_text = ids_path.read_text().strip()
        self._symbol_ids = ids_text.split("\n") if ids_text else []
        if len(self._symbol_ids) != loaded_index.ntotal:
            self._index = None
            self._symbol_ids = []
            return False
        self._index = loaded_index
        self._dimension = int(loaded_index.d)
        return True

    @property
    def size(self) -> int:
        index = self._index
        return int(index.ntotal) if index is not None else 0

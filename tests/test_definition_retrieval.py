"""Keep fallback explicit and definitions separate from import hits."""

from pathlib import Path

from codeatlas.agent_context import build_context_pack
from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer
from codeatlas.search.definitions import definitions


def test_definition_retrieval(tmp_path: Path) -> None:
    (tmp_path / "billing.py").write_text(
        "def settle_balance():\n    return 1\n\ndef close_month():\n    return settle_balance()\n"
    )
    (tmp_path / "client.py").write_text("from billing import settle_balance\n")
    store = GraphStore()
    try:
        RepoIndexer(CodeAtlasConfig.find_and_load(tmp_path), store).index_full()
        assert definitions(store, "  ", [], expand=True) == []
        for expand in (False, True):
            pack = build_context_pack(
                store, "settle_balance", mode="fts", definitions_first=True, expand_graph=expand
            )
            hits = [entry["symbol"] for entry in pack["results"]]
            assert hits[0]["qualified_name"] == "settle_balance"
            assert all(hit["kind"] != "import" for hit in hits)
            assert len({hit["id"] for hit in hits}) == len(hits)
            assert pack["estimated_tokens"] <= 2000
            if expand:
                assert any(hit["name"] == "close_month" for hit in hits)
        small = build_context_pack(store, "settle_balance", budget_tokens=128, expand_graph=True)
        assert small["estimated_tokens"] <= 128
    finally:
        store.close()


def test_vector_lookup_uses_qualified_identity(tmp_path: Path) -> None:
    from unittest.mock import patch

    import numpy as np

    from codeatlas.search.embeddings import SemanticIndex

    (tmp_path / "payment.py").write_text("class Bill:\n    def pay(self):\n        pass\n")
    store = GraphStore()
    try:
        RepoIndexer(CodeAtlasConfig.find_and_load(tmp_path), store).index_full()
        index = SemanticIndex()
        with patch.object(index, "_encode", side_effect=lambda xs: np.ones((len(xs), 2), "f")):
            index.build_from_store(store)
            matches = index.search("pay", store)
            assert any(s.qualified_name == "Bill.pay" for s, _ in matches)
        index.save(tmp_path)
        (tmp_path / "codeatlas_ids.txt").write_text("missing")
        assert not index.load(tmp_path)
        assert index.size == 0
    finally:
        store.close()

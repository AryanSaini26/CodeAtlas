"""Check rollback and visibility using separate WAL connections."""

from pathlib import Path

import pytest

from codeatlas.graph.store import GraphStore
from codeatlas.models import FileInfo, ParseResult


def test_revision_visibility(tmp_path: Path) -> None:
    path = tmp_path / "index.db"
    result = ParseResult(file_info=FileInfo(path="unit.py", language="python", content_hash="v1"))
    with GraphStore(path) as writer, GraphStore(path) as reader:
        writer.upsert_parse_result(result)
        with pytest.raises(RuntimeError), writer.index_revision():
            writer.delete_file("unit.py")
            writer.resolve_imports()
            assert writer.get_file_info("unit.py") is None
            assert reader.get_file_info("unit.py") is not None
            raise RuntimeError("abort before commit")
        assert writer.get_file_info("unit.py") is not None
        with writer.index_revision():
            writer.delete_file("unit.py")
        assert reader.get_file_info("unit.py") is None

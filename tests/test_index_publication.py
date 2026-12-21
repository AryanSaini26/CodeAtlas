"""Publication invariants across batch boundaries, interrupts and process death."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer


def seed(root: Path, store: GraphStore) -> RepoIndexer:
    index = RepoIndexer(CodeAtlasConfig(repo_root=root), store)
    first = root / "a.py"
    first.write_text("def previous(): pass\n")
    index.index_full()
    first.write_text("def replacement(): pass\n")
    for i in range(50):
        (root / f"b{i:02}.py").write_text(f"def helper{i}(): pass\n")
    return index


def test_reader_observes_only_published_graph(tmp_path: Path) -> None:
    db = tmp_path / "index.db"
    with GraphStore(db) as writer, GraphStore(db) as reader:
        index = seed(tmp_path, writer)
        resolve = writer.resolve_imports

        def inspect() -> dict[str, int]:
            assert len(writer.list_files()) == 51
            assert len(reader.list_files()) == 1
            assert reader.search("previous") and not reader.search("replacement")
            return resolve()

        with patch.object(writer, "resolve_imports", side_effect=inspect):
            index.index_full()
        assert reader.search("replacement") and not reader.search("previous")
        assert len(reader.list_files()) == 51


@pytest.mark.parametrize("incremental", [True, False])
def test_failed_parse_rolls_back_earlier_batches(tmp_path: Path, incremental: bool) -> None:
    with GraphStore() as store:
        index = seed(tmp_path, store)
        parse = index._registry.parse_file

        def fail_last(path: Path):
            if path.name == "b49.py":
                raise OSError("read interrupted")
            return parse(path)

        with patch.object(index._registry, "parse_file", side_effect=fail_last):
            with pytest.raises(RuntimeError, match="revision"):
                (index.index_incremental if incremental else index.index_full)()
        assert len(store.list_files()) == 1
        assert store.search("previous") and not store.search("replacement")


def test_interrupt_releases_writer_and_rolls_back(tmp_path: Path) -> None:
    with GraphStore(tmp_path / "graph.db") as store:
        index = seed(tmp_path, store)
        with patch.object(store, "resolve_imports", side_effect=KeyboardInterrupt):
            with pytest.raises(KeyboardInterrupt):
                index.index_full()
        assert store.search("previous") and not store.search("replacement")
        assert index.index_full()["parsed"] == 51


@pytest.mark.parametrize("incremental", [True, False])
def test_prune_ignored_deleted_and_oversize_files(tmp_path: Path, incremental: bool) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    cfg = CodeAtlasConfig(repo_root=root)
    cfg.parser.max_file_size_kb = 1
    with GraphStore() as store:
        index = RepoIndexer(cfg, store)
        other = tmp_path / "sibling"
        other.mkdir()
        (other / "keep.py").write_text("def outside(): pass\n")
        RepoIndexer(CodeAtlasConfig(repo_root=other), store).index_full()
        for name in ("ignored", "deleted", "large"):
            (root / f"{name}.py").write_text(f"def {name}(): pass\n")
        index.index_full()
        (root / ".codeatlas-ignore").write_text("ignored.py\n")
        (root / "deleted.py").unlink()
        (root / "large.py").write_text("#" * 1025)
        run = index.index_incremental if incremental else index.index_full
        assert run()["removed"] == 3
        assert [f.path for f in store.list_files()] == [str(other / "keep.py")]
        assert not store.search("ignored")
        assert store.search("outside")


def test_process_death_during_full_rebuild(tmp_path: Path) -> None:
    db = tmp_path / "index.db"
    with GraphStore(db) as store:
        seed(tmp_path, store)
    script = """
import os, sys
from pathlib import Path
from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer
root = Path(sys.argv[1])
store = GraphStore(root / 'index.db')
write = store.upsert_batch
def crash(batch):
    write(batch)
    os._exit(73)
store.upsert_batch = crash
RepoIndexer(CodeAtlasConfig(repo_root=root), store).index_full()
"""
    child = subprocess.run([sys.executable, "-c", script, str(tmp_path)], timeout=30)
    assert child.returncode == 73
    with GraphStore(db) as recovered:
        assert len(recovered.list_files()) == 1
        assert recovered.search("previous") and not recovered.search("replacement")
        assert (
            RepoIndexer(CodeAtlasConfig(repo_root=tmp_path), recovered).index_full()["parsed"] == 51
        )


def test_missing_root_cannot_publish_empty_index(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    with GraphStore() as store:
        index = seed(root, store)
        root.rename(tmp_path / "moved")
        with pytest.raises(FileNotFoundError):
            index.index_full()
        assert store.search("previous")

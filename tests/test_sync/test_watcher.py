"""Tests for the file watcher."""

import time
from pathlib import Path

import pytest

from codeatlas.config import CodeAtlasConfig, GraphConfig
from codeatlas.graph.store import GraphStore
from codeatlas.sync.watcher import FileWatcher


@pytest.fixture
def tmp_repo(tmp_path: Path) -> Path:
    """Create a temporary repo with a Python file."""
    f = tmp_path / "hello.py"
    f.write_text('def greet():\n    return "hello"\n')
    return tmp_path


@pytest.fixture
def watcher_setup(tmp_repo: Path) -> tuple[FileWatcher, GraphStore]:
    config = CodeAtlasConfig(
        repo_root=tmp_repo,
        graph=GraphConfig(db_path=Path(":memory:")),
    )
    store = GraphStore(":memory:")
    watcher = FileWatcher(config, store)
    return watcher, store


def test_watcher_starts_and_stops(watcher_setup: tuple[FileWatcher, GraphStore]) -> None:
    watcher, _ = watcher_setup
    watcher.start(blocking=False)
    assert watcher.is_running
    watcher.stop()
    assert not watcher.is_running


def test_watcher_detects_new_file(
    watcher_setup: tuple[FileWatcher, GraphStore], tmp_repo: Path
) -> None:
    watcher, store = watcher_setup
    watcher.start(blocking=False)

    # Create a new Python file
    new_file = tmp_repo / "new_module.py"
    new_file.write_text("def new_func():\n    pass\n")

    # Wait for debounce + processing
    time.sleep(1.5)

    symbols = store.get_symbols_in_file(str(new_file))
    watcher.stop()

    assert len(symbols) >= 1
    assert any(s.name == "new_func" for s in symbols)


def test_watcher_detects_modification(
    watcher_setup: tuple[FileWatcher, GraphStore], tmp_repo: Path
) -> None:
    watcher, store = watcher_setup

    # First manually index the existing file
    existing = tmp_repo / "hello.py"
    from codeatlas.parsers import ParserRegistry

    registry = ParserRegistry()
    result = registry.parse_file(existing)
    if result:
        store.upsert_parse_result(result)

    watcher.start(blocking=False)

    # Modify the file
    existing.write_text('def greet():\n    return "hello"\n\ndef farewell():\n    return "bye"\n')

    time.sleep(1.5)

    symbols = store.get_symbols_in_file(str(existing))
    watcher.stop()

    names = {s.name for s in symbols}
    assert "farewell" in names


def test_watcher_detects_deletion(
    watcher_setup: tuple[FileWatcher, GraphStore], tmp_repo: Path
) -> None:
    watcher, store = watcher_setup

    existing = tmp_repo / "hello.py"
    from codeatlas.parsers import ParserRegistry

    registry = ParserRegistry()
    result = registry.parse_file(existing)
    if result:
        store.upsert_parse_result(result)

    watcher.start(blocking=False)

    existing.unlink()
    time.sleep(1.5)

    symbols = store.get_symbols_in_file(str(existing))
    watcher.stop()

    assert symbols == []


def test_watcher_ignores_non_code_files(
    watcher_setup: tuple[FileWatcher, GraphStore], tmp_repo: Path
) -> None:
    watcher, store = watcher_setup
    watcher.start(blocking=False)

    txt_file = tmp_repo / "notes.txt"
    txt_file.write_text("this is not code")

    time.sleep(1.5)

    symbols = store.get_symbols_in_file(str(txt_file))
    watcher.stop()

    assert symbols == []


def test_watcher_publishes_renames_atomic_saves_and_checkout(tmp_path: Path) -> None:
    import subprocess

    root = tmp_path / "project"
    root.mkdir()

    def git(*args: str) -> str:
        return (
            subprocess.check_output(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
                cwd=root,
            )
            .decode()
            .strip()
        )

    git("init", "-q")
    original = root / "hello.py"
    original.write_text("def original(): pass\n")
    git("add", ".")
    git("commit", "-qm", "first")
    first = git("rev-parse", "HEAD")
    db = tmp_path / "watch.db"

    with GraphStore(db) as store, GraphStore(db, read_only=True) as reader:

        def wait(name: str, filename: str, state: str, commit: str) -> None:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                with reader.read_snapshot():
                    meta = reader.watch_revision()
                    files = [Path(f.path).name for f in reader.list_files()]
                    if (
                        meta
                        and meta["head"] == commit
                        and meta["tracked_state"] == state
                        and files == [filename]
                        and reader.search(name)
                    ):
                        assert meta["event_lag_ms"] >= 0
                        return
                time.sleep(0.02)
            pytest.fail(f"Did not publish {name}. Last observation {meta}, {files}")

        watcher = FileWatcher(CodeAtlasConfig(repo_root=root), store)
        watcher.start(blocking=False)
        try:
            wait("original", original.name, "clean", first)
            temporary = root / "atomic.tmp"
            temporary.write_text("def replaced(): pass\n")
            temporary.replace(original)
            wait("replaced", original.name, "dirty", first)
            original.rename(root / "other.py")
            wait("replaced", "other.py", "dirty", first)
            git("add", "-A")
            git("commit", "-qm", "rename")
            wait("replaced", "other.py", "clean", git("rev-parse", "HEAD"))
            git("checkout", "-q", first)
            wait("original", original.name, "clean", first)
        finally:
            watcher.stop()


def test_event_during_publication_rolls_back_and_retries(tmp_path: Path) -> None:
    from unittest.mock import patch

    from watchdog.events import FileModifiedEvent

    from codeatlas.sync.watcher import _ChangeCollector, _ChangedDuringIndex

    source = tmp_path / "example.py"
    source.write_text("def first(): pass\n")
    with GraphStore() as store:
        batch = _ChangeCollector(CodeAtlasConfig(repo_root=tmp_path), store)
        batch.refresh(time.monotonic())
        source.write_text("def stale(): pass\n")
        resolve = store.resolve_imports

        def edit() -> dict[str, int]:
            source.write_text("def latest(): pass\n")
            batch.on_any_event(FileModifiedEvent(str(source)))
            return resolve()

        with patch.object(store, "resolve_imports", edit), pytest.raises(_ChangedDuringIndex):
            batch.refresh(time.monotonic())
        assert store.search("first") and not store.search("stale")
        batch.changed.clear()
        batch.refresh(time.monotonic())
        assert store.search("latest") and not store.search("first")
        batch.indexer.index_incremental()
        assert store.watch_revision() is None


def test_watch_refresh_matches_rebuild_at_100_checkpoints(tmp_path: Path) -> None:
    from codeatlas.indexer import RepoIndexer
    from codeatlas.sync.watcher import _ChangeCollector

    def snapshot(store: GraphStore) -> list[list[tuple]]:
        return [
            [tuple(row) for row in store._conn.execute(query)]
            for query in (
                "SELECT path,content_hash FROM files ORDER BY path",
                "SELECT * FROM symbols ORDER BY id",
                "SELECT source_id,target_id,kind,file_path,confidence FROM relationships ORDER BY 1,2,3,4,5",
                "SELECT id FROM symbols_fts WHERE symbols_fts MATCH 'target OR caller' ORDER BY id",
            )
        ]

    config = CodeAtlasConfig(repo_root=tmp_path)
    (tmp_path / "entry.py").write_text("from lib import target\ndef caller(): return target()\n")
    with GraphStore() as store:
        batch = _ChangeCollector(config, store)
        for i in range(100):
            tmp = tmp_path / "write.tmp"
            lib = tmp_path / "lib.py"
            alternate = tmp_path / "alias.py"
            if i % 4 < 2:
                tmp.write_text(f"def target(): return {i}\n")
                tmp.replace(lib)
            elif i % 4 == 2:
                lib.rename(alternate)
            else:
                alternate.unlink()
            batch.refresh(time.monotonic())
            with GraphStore() as fresh:
                RepoIndexer(config, fresh).index_full()
                assert snapshot(store) == snapshot(fresh), i

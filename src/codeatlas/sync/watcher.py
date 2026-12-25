"""Watchdog events invalidate a revision. A single worker publishes the next one."""

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer

console = Console(stderr=True)


def _revision(root: Path) -> tuple[str | None, str]:
    """Git's tracked state is evidence, not a hash of untracked source files."""

    def git(*args: str) -> bytes:
        return subprocess.check_output(
            ["git", "--no-optional-locks", *args], cwd=root, stderr=subprocess.DEVNULL, timeout=5
        )

    try:
        head = git("rev-parse", "--verify", "HEAD").decode().strip()
        dirty = git("status", "--porcelain", "-uno", "--", ".")
        return head, "dirty" if dirty else "clean"
    except (OSError, subprocess.SubprocessError):
        return None, "unknown"


class _ChangedDuringIndex(Exception):
    pass


class _ChangeCollector(FileSystemEventHandler):
    def __init__(self, config: CodeAtlasConfig, store: GraphStore, debounce: float = 0.15) -> None:
        self.root = config.repo_root.absolute()
        self.exclude = set(config.exclude_dirs)
        self.extensions = set(config.parser.include_extensions)
        self.indexer = RepoIndexer(config, store)
        self.store = store
        self.debounce = debounce
        self.changed = threading.Event()
        self.stopped = threading.Event()

    def _relevant(self, path: bytes | str, directory: bool) -> bool:
        p = Path(os.fsdecode(path)).absolute()
        if not p.is_relative_to(self.root):
            return False
        relative = p.relative_to(self.root)
        if relative.as_posix() == ".git/HEAD" or relative.parts[:3] == (".git", "refs", "heads"):
            return True
        if self.exclude.intersection(relative.parts):
            return False
        return (
            directory
            or p.suffix.lower() in self.extensions
            or p.name in {".gitignore", ".codeatlas-ignore"}
        )

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type not in {"created", "deleted", "modified", "moved"}:
            return
        if event.is_directory and event.event_type == "modified":
            return
        if any(
            self._relevant(p, event.is_directory) for p in (event.src_path, event.dest_path) if p
        ):
            self.changed.set()

    def refresh(self, started: float) -> None:
        head, state = _revision(self.root)

        def publish() -> None:
            if self.changed.is_set() or self.stopped.is_set():
                raise _ChangedDuringIndex
            self.store.record_watch(head, state, round((time.monotonic() - started) * 1000))

        self.indexer.index_incremental(before_commit=publish)

    def run(self) -> None:
        self.changed.set()  # Catch edits made before startup and while the observer attached.
        while not self.stopped.is_set():
            self.changed.wait()
            started = time.monotonic()
            while not self.stopped.is_set():
                self.changed.clear()
                if self.changed.wait(self.debounce):
                    continue
                try:
                    self.refresh(started)
                except _ChangedDuringIndex:
                    continue
                except Exception as exc:
                    console.print(f"Index unchanged. Retrying after error: {exc}", markup=False)
                    self.stopped.wait(2)
                    continue
                break


class FileWatcher:
    """Coalesce filesystem changes without overlapping writes to the same graph."""

    def __init__(self, config: CodeAtlasConfig, store: GraphStore) -> None:
        self._config = config
        self._store = store
        self._observer: Any = None

    def start(self, blocking: bool = True) -> None:
        if self.is_running:
            raise RuntimeError("Watcher already running")
        self._handler = _ChangeCollector(self._config, self._store)
        self._observer = Observer()
        self._observer.schedule(self._handler, str(self._config.repo_root), recursive=True)
        self._observer.start()
        self._worker = threading.Thread(target=self._handler.run, daemon=True)
        self._worker.start()
        console.print(f"Watching {self._config.repo_root} for changes (Ctrl+C to stop)")
        if blocking:
            try:
                while self.is_running:
                    self._observer.join(timeout=1)
            except KeyboardInterrupt:
                pass
            finally:
                self.stop()

    def stop(self) -> None:
        if self._observer is not None:
            self._handler.stopped.set()
            self._handler.changed.set()
            self._observer.stop()
            self._observer.join()
            self._worker.join()
            self._observer = None

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive() and self._worker.is_alive()

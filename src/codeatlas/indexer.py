"""Repository indexer - walks a repo and builds the knowledge graph."""

import hashlib
import os
import stat
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import IO

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.ignore import load_ignore_file
from codeatlas.models import ParseResult
from codeatlas.parsers import ParserRegistry

console = Console()

_WORKER_REGISTRY: ParserRegistry | None = None


def _parse_one(path_str: str) -> tuple[str, ParseResult | None, str | None]:
    """Worker-local parse. Instantiates a per-process ParserRegistry once.

    Must be module-level so `ProcessPoolExecutor` (spawn context) can pickle it.
    """
    global _WORKER_REGISTRY
    if _WORKER_REGISTRY is None:
        _WORKER_REGISTRY = ParserRegistry()
    try:
        return (path_str, _WORKER_REGISTRY.parse_file(Path(path_str)), None)
    except Exception as exc:
        return (path_str, None, str(exc))


class RepoIndexer:
    """Indexes an entire repository into the GraphStore."""

    def __init__(self, config: CodeAtlasConfig, store: GraphStore, workers: int = 1) -> None:
        self._config = config
        self._store = store
        self._registry = ParserRegistry()
        self._workers = max(1, workers)

    def index_full(self, resolve: bool = True) -> dict[str, int]:
        """Publish one complete graph, including removals and resolved imports."""
        return self._publish(full=True, resolve=resolve)

    def index_incremental(
        self, resolve: bool = True, *, before_commit: Callable[[], None] | None = None
    ) -> dict[str, int]:
        """Refresh changed files and remove paths now outside the indexing policy."""
        return self._publish(full=False, resolve=resolve, before_commit=before_commit)

    def _publish(
        self, *, full: bool, resolve: bool, before_commit: Callable[[], None] | None = None
    ) -> dict[str, int]:
        root = self._config.repo_root
        if not root.is_dir():
            raise FileNotFoundError(root)
        # Stage parser results before taking the writer. A concurrent publication
        # invalidates our inventory, so never apply a stale diff over a newer root.
        with tempfile.SpooledTemporaryFile(max_size=8 << 20, mode="w+b") as staged:
            revision = self._store.data_version()
            files = self._discover_files()
            tracked = {Path(f.path): f.content_hash for f in self._store.list_files()}
            removed = [p for p in tracked.keys() - set(files) if p.is_relative_to(root)]
            legacy = self._store.legacy_callers() if resolve and not full else set()
            changed: list[Path] = []
            for path in files:
                if not full:
                    try:
                        digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    except OSError:
                        # Keep the last indexed version of a temporarily unreadable file.
                        continue
                    if tracked.get(path) == digest and str(path) not in legacy:
                        continue
                changed.append(path)
            stats = self._index_files(
                changed, stage=staged, label="Full index" if full else "Incremental index"
            )
            if stats["errors"]:
                raise RuntimeError(f"Index revision aborted after {stats['errors']} parse errors")
            staged.seek(0)
            with self._store.index_revision():
                if self._store.data_version() != revision:
                    raise RuntimeError("Graph changed during indexing. Retry the index.")
                for path in removed:
                    self._store.delete_file(str(path))
                batch: list[ParseResult] = []
                for raw in staged:
                    batch.append(ParseResult.model_validate_json(raw))
                    if len(batch) >= 50:
                        self._store.upsert_batch(batch)
                        batch.clear()
                if batch:
                    self._store.upsert_batch(batch)
                if resolve and (full or changed or removed):
                    self._store.reset_targets()
                    self._store.resolve_imports()
                if before_commit is not None:
                    before_commit()
            if removed:
                stats["removed"] = len(removed)
        return stats

    def _discover_files(self) -> list[Path]:
        root = self._config.repo_root
        exclude = set(self._config.exclude_dirs)
        max_kb = self._config.parser.max_file_size_kb
        extensions = set(self._config.parser.include_extensions)
        ignore = load_ignore_file(root)

        def stop(error: OSError) -> None:
            # A failed directory scan must never look like a mass deletion.
            raise error

        result: list[Path] = []
        for parent, dirs, names in os.walk(root, onerror=stop):
            relative_parent = Path(parent).relative_to(root)
            dirs[:] = [
                d
                for d in dirs
                if d not in exclude and not ignore.can_prune((relative_parent / d).as_posix())
            ]
            for name in names:
                path = Path(parent) / name
                if path.suffix.lower() not in extensions or name in exclude:
                    continue
                if ignore.is_ignored((relative_parent / name).as_posix()):
                    continue
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_size <= max_kb * 1024:
                    result.append(path)
        return sorted(result)

    def _index_files(
        self, files: list[Path], label: str, batch_size: int = 50, *, stage: IO[bytes] | None = None
    ) -> dict[str, int]:
        stats: dict[str, int] = {"parsed": 0, "skipped": 0, "errors": 0}
        start = time.monotonic()
        batch: list[ParseResult] = []

        def _handle(path: str, result: ParseResult | None, err: str | None) -> None:
            if err is not None:
                console.print(f"[red]Error parsing {path}: {err}[/red]")
                stats["errors"] += 1
            elif result is not None:
                if stage is None:
                    batch.append(result)
                else:
                    stage.write(result.model_dump_json().encode() + b"\n")
                stats["parsed"] += 1
            else:
                stats["skipped"] += 1

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(f"{label}...", total=len(files))

            if self._workers > 1 and len(files) > 1:
                path_strs = [str(p) for p in files]
                chunk = max(1, min(16, len(files) // (self._workers * 4) or 1))
                with ProcessPoolExecutor(max_workers=self._workers) as pool:
                    for path_str, result, err in pool.map(_parse_one, path_strs, chunksize=chunk):
                        progress.update(task, description=f"{label}: {Path(path_str).name}")
                        _handle(path_str, result, err)
                        if len(batch) >= batch_size:
                            self._store.upsert_batch(batch)
                            batch.clear()
                        progress.advance(task)
            else:
                for path in files:
                    progress.update(task, description=f"{label}: {path.name}")
                    try:
                        result = self._registry.parse_file(path)
                        _handle(str(path), result, None)
                    except Exception as exc:
                        _handle(str(path), None, str(exc))
                    if len(batch) >= batch_size:
                        self._store.upsert_batch(batch)
                        batch.clear()
                    progress.advance(task)

            if batch:
                self._store.upsert_batch(batch)

        elapsed = time.monotonic() - start
        console.print(
            f"[green]{label} complete:[/green] "
            f"{stats['parsed']} parsed, {stats['skipped']} skipped, "
            f"{stats['errors']} errors in {elapsed:.2f}s"
        )
        return stats

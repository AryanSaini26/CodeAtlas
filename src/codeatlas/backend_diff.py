"""Compare static pytest exclusions to either parent and to observed CI results."""

from __future__ import annotations

import ast
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from codeatlas.backend_probe import LABEL
from codeatlas.backend_runs import read_runs
from codeatlas.backend_source import Case, cases
from codeatlas.revision_impact import pin

SCHEMA = "stratum.backend-diff.v1"
LIMIT = 10000


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True)
    if result.returncode:
        raise ValueError("Read the comparison from a Git root with all requested commits.")
    return result.stdout


def _policy(specs: tuple[str, ...]) -> dict[str, frozenset[str]]:
    backends: dict[str, frozenset[str]] = {}
    if not 1 <= len(specs) <= 16:
        raise ValueError("Choose 1 to 16 backends.")
    for spec in specs:
        name, eq, raw = spec.partition("=")
        excludes = frozenset(raw.split(",") if eq else ())
        if not LABEL.fullmatch(name) or name in backends or len(excludes) > 32:
            raise ValueError("Give each backend a distinct short name and up to 32 exclusions.")
        for mark in excludes:
            if not re.fullmatch(r"[A-Za-z_]\w{0,79}", mark) or mark in {
                "skip",
                "skipif",
                "parametrize",
                "xfail",
            }:
                raise ValueError("Supply custom unconditional markers as NAME=MARK[,MARK].")
        backends[name] = excludes
    return backends


def python_paths(
    repo: Path, refs: dict[str, str], files: tuple[str, ...], *, tests_only: bool
) -> list[str]:
    found = set(files)
    if not files:
        for parent, rev in refs.items():
            if parent == "head":
                continue
            raw = _git(
                repo,
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--name-only",
                "-z",
                rev,
                refs["head"],
                "--",
            )
            for path in raw.decode().split("\0"):
                if path.endswith(".py") and (
                    not tests_only
                    or re.fullmatch(r"test_.*\.py|.*_test\.py", path.rsplit("/", 1)[-1])
                ):
                    found.add(path)
    if not found:
        raise ValueError("No changed files in scope. Use --file to include a specific module.")
    if len(found) > 128:
        raise ValueError("Select up to 128 files with --file.")
    for path in found:
        if (
            not path.endswith(".py")
            or len(path.encode()) > 480
            or path.startswith("-")
            or not path.isprintable()
            or "::" in path
            or "\\" in path
            or {"..", ".", ""}.intersection(path.split("/"))
        ):
            raise ValueError("Use printable, repository-relative Python paths.")
    return sorted(found)


def python_trees(repo: Path, rev: str, paths: list[str]) -> Iterator[tuple[str, str, ast.Module]]:
    # Literal paths and raw Git objects avoid checkouts, working-tree changes and filters.
    names = _git(repo, "ls-tree", "-lz", rev, "--", *paths).decode()
    size = 0
    for line in names.split("\0")[:-1]:
        header, path = line.split("\t", 1)
        mode, kind, blob, length = header.split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError("Only regular Python files can be compared.")
        size += int(length)
        if size > 8 * 1024 * 1024 or int(length) > 512 * 1024:
            raise ValueError("Limit Python files to 512 KiB each and 8 MiB per revision.")
        raw = _git(repo, "cat-file", "blob", blob)
        try:
            tree = ast.parse(raw)
            yield path, blob, tree
        except (RecursionError, SyntaxError, UnicodeError) as exc:
            raise ValueError(f"Could not inspect {path}. Check its syntax and encoding.") from exc


def _snapshot(
    repo: Path, rev: str, paths: list[str], known: set[str]
) -> tuple[dict[str, Case], dict[str, str]]:
    rows: dict[str, Case] = {}
    blobs: dict[str, str] = {}
    for path, blob, tree in python_trees(repo, rev, paths):
        try:
            rows.update(cases(path, tree, known))
        except RecursionError as exc:
            raise ValueError("Test declarations exceed the nesting limit.") from exc
        blobs[path] = blob
    return rows, blobs


def change(old: str, new: str) -> str:
    if new == old:
        return "unchanged"
    if new == "absent":
        return "removed"
    if new == "unknown":
        return "inspect"
    if new == "skipped":
        return "added skipped" if old == "absent" else "excluded"
    if old == "absent":
        return "added"
    return "enabled"


def _next(changes: set[str], status: str, result: str) -> str:
    if status == "absent":
        return "review removal"
    if result in {"failed", "retry", "partial", "xfail", "xpass"}:
        return "review run"
    if result == "skipped":
        return "review skip"
    if result == "passed":
        return "review rule" if status == "skipped" else "observed"
    if changes == {"unchanged"} and status != "unknown":
        return "none"
    return "run" if result == "collected" else "collect"


def compare(
    repo: Path,
    base: str,
    head: str,
    specs: tuple[str, ...],
    *,
    peer: str | None = None,
    files: tuple[str, ...] = (),
    logs: tuple[Path, ...] = (),
    environment: str | None = None,
) -> dict[str, Any]:
    backends = _policy(specs)
    if (logs and not environment) or (environment is not None and not LABEL.fullmatch(environment)):
        raise ValueError("Set --environment to a short immutable runner and dependency ID.")
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Run backend-diff from the Git root.")
    refs = {"base": pin(repo, base)}
    if peer is not None:
        refs["peer"] = pin(repo, peer)
    refs["head"] = pin(repo, head)
    paths = python_paths(repo, refs, files, tests_only=True)
    known = {m for marks in backends.values() for m in marks}
    matrix: dict[str, dict[str, Case]] = {}
    sources: dict[str, dict[str, str]] = {}
    for key, rev in refs.items():
        matrix[key], sources[key] = _snapshot(repo, rev, paths, known)
    if any(not any(path in snap for snap in sources.values()) for path in paths):
        raise ValueError("A selected file is missing from all revisions.")
    nodes = sorted({node for snap in matrix.values() for node in snap})
    if not nodes or len(nodes) * len(backends) > LIMIT:
        raise ValueError("Select files defining 1 to 10,000 test/backend pairs.")
    runs = read_runs(logs, refs["head"], set(backends), environment or "")
    jobs = []
    rows = []
    for name, policy in backends.items():
        run = runs.get(name)
        queues: dict[str, list[str]] = {"collect": [], "run": []}
        for node in nodes:
            by_ref = {k: snap.get(node) for k, snap in matrix.items()}
            states = {k: c.state(policy) if c else "absent" for k, c in by_ref.items()}
            changes = {k: change(v, states["head"]) for k, v in states.items() if k != "head"}
            result = run.result(node) if run else "missing"
            action = _next(set(changes.values()), states["head"], result)
            if action in queues:
                queues[action].append(node)
            rows.append(
                dict(
                    backend=name,
                    node=node,
                    states=states,
                    changes=changes,
                    lines={k: c.line if c else None for k, c in by_ref.items()},
                    markers={k: list(c.marks) if c else [] for k, c in by_ref.items()},
                    result=result,
                    history=run.checks.get(node, []) if run else [],
                    action=action,
                )
            )
        for stage, selectors in queues.items():
            if selectors:
                jobs.append(dict(backend=name, stage=stage, selectors=selectors))
    return dict(
        schema=SCHEMA,
        refs=refs,
        environment=environment,
        sources=sources,
        backends={k: sorted(v) for k, v in backends.items()},
        rows=rows,
        jobs=jobs,
        runs={
            k: dict(run=r.name, missing=r.missing(), interrupted=r.interrupted)
            for k, r in runs.items()
        },
    )


def render(report: dict[str, Any]) -> str:
    lines = [
        "Backend test eligibility · advisory only. Keep required CI.",
        "  ".join(f"{key} {rev[:12]}" for key, rev in report["refs"].items()),
    ]
    for backend, run in report["runs"].items():
        lines.append(
            f"{backend} · run {run['run']} · missing shards {run['missing']} · interrupted {run['interrupted']}"
        )
    for row in report["rows"]:
        changes = ", ".join(f"{k} {v}" for k, v in row["changes"].items())
        lines.append(
            f"{row['backend']}  {row['node']}  {changes}  head {row['states']['head']}  evidence {row['result']}  next {row['action']}"
        )
    for job in report["jobs"]:
        lines.append(f"{job['backend']} · {job['stage']} · {len(job['selectors'])} selectors")
    return "\n".join(lines)

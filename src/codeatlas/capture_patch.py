"""Run trusted local Pytest selections and record the provenance of their patch audit."""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from codeatlas.coverage_plan import _git
from codeatlas.patch_audit import audit, markdown
from codeatlas.revision_impact import pin

# This module runs in the target's Python process. Collection alone can
# include skipped tests. Preserve outcome and phase for every selected ID.
HOOK = """
import json,os
items={}
def pytest_collection_finish(session):
    for item in session.items:
        if item.nodeid in items: raise ValueError('Duplicate node ID')
        items[item.nodeid]='not_run'
def pytest_runtest_logreport(report):
    if report.when=='call' or report.outcome!='passed':
        items[report.nodeid]='error' if report.failed and report.when!='call' else report.outcome
def pytest_sessionfinish(session,exitstatus):
    with open(os.environ['INVENTORY_FILE'],'w', encoding='utf8') as f:json.dump(items,f,sort_keys=True)
"""


def _file(root: Path, name: str) -> Path:
    path = Path(name.partition("::")[0])
    if (
        not name
        or path.is_absolute()
        or ".." in path.parts
        or name.startswith(("-", "@"))
        or not (root / path).exists()
    ):
        raise ValueError("Specify relative, tracked source and test paths.")
    return root / path


def _fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _python_files(source: Path) -> dict[str, str]:
    return {p.relative_to(source).as_posix(): _fingerprint(p) for p in source.rglob("*.py")}


def _command(root: Path, env: dict[str, str], args: list[str], log: Path, timeout: int) -> None:
    try:
        with log.open("ab") as output:
            res = subprocess.run(
                [sys.executable, "-m", *args],
                cwd=root,
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Capture timed out. Inspect {log}.") from exc
    if res.returncode:
        raise ValueError(f"Capture failed with exit {res.returncode}. Inspect {log}.")


def capture(
    repo: Path,
    base: str,
    source: str,
    early: tuple[str, ...],
    reference: tuple[str, ...],
    out: Path,
    timeout: int,
    *,
    check: bool = False,
) -> dict[str, Any]:
    """Run two selections in fresh trees at HEAD without changing a checkout."""
    try:
        packages = {pkg: version(pkg) for pkg in ("coverage", "pytest")}
    except PackageNotFoundError as exc:
        raise ValueError("Install pytest and coverage in this Python environment.") from exc
    if not early or not reference or not source or "::" in source or timeout < 1:
        raise ValueError("Supply both test selections, a source directory and a positive timeout.")
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Run from the Git root.")
    before, head = pin(repo, base), pin(repo, "HEAD")
    out = out.resolve()
    if out.exists():
        raise ValueError(f"Choose a new evidence directory. Already exists: {out}")
    archive = _git(repo, "archive", "--format=tar", head)
    manifest: dict[str, Any] = dict(
        schema="stratum.capture.v1",
        base=before,
        head=head,
        source=source,
        tree=_git(repo, "rev-parse", head + "^{tree}").decode().strip(),
        python=platform.python_version(),
        implementation=platform.python_implementation(),
        dependencies=packages,
        workers=1,
        shards=1,
        runs={},
    )
    for name, selectors in (("early", early), ("full", reference)):
        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch)
            root = tmp / "checkout"
            with tarfile.open(fileobj=io.BytesIO(archive)) as snapshot:
                if any(not (item.isfile() or item.isdir()) for item in snapshot):
                    raise ValueError("A plain Git snapshot without links is required.")
                snapshot.extractall(root, filter="data")
            src = _file(root, source)
            if not src.is_dir():
                raise ValueError("Specify a source directory.")
            # Validate both selections before executing even the first test.
            for arg in (*early, *reference):
                try:
                    _file(root, arg)
                except ValueError as exc:
                    raise ValueError(f"Invalid test path at HEAD: {arg}. {exc}") from exc
            initial = _python_files(root)
            if not initial:
                raise ValueError("No Python sources.")
            # Git archive respects export-ignore and export-subst. Never label
            # absent or substituted Python as the original source revision.
            tracked = _git(repo, "ls-tree", "-r", "-z", head).decode().strip("\x00")
            expected = {}
            for entry in tracked.split("\x00"):
                if not entry:
                    continue
                meta, filename = entry.split("\t", 1)
                if filename.endswith(".py"):
                    expected[filename] = meta.split()[2]
            missing = sorted(set(expected) - set(initial))
            if missing:
                raise ValueError(f"Python file absent from Git archive: {missing[0]}")
            for file, oid in expected.items():
                data = (root / file).read_bytes()
                blob = b"blob " + str(len(data)).encode() + b"\0" + data
                if hashlib.new("sha1" if len(oid) == 40 else "sha256", blob).hexdigest() != oid:
                    raise ValueError("Exported Python differs from Git.")
            if set(initial) != set(expected):
                raise ValueError("Snapshot differs from Git.")
            if not any(src.rglob("*.py")):
                raise ValueError(f"No Python files in source directory at HEAD: {source}")
            if check:
                return {
                    "head": head,
                    "base": before,
                    "dependencies": packages,
                    "files": len(expected),
                }
            config = out / "coverage.ini"
            if name == "early":
                out.mkdir(parents=True, exist_ok=False)
                config.write_text(f"[run]\nbranch = True\ncontext = {head}\n", encoding="utf8")
                manifest["configuration_sha256"] = _fingerprint(config)
            (tmp / "stratum_inventory.py").write_text(HOOK, encoding="utf8")
            inventory = out / f"{name}.tests.json"
            report = out / f"{name}.json"
            log = out / f"{name}.log"
            env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG") if k in os.environ}
            env.update(
                HOME=scratch,
                PYTHONDONTWRITEBYTECODE="1",
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                PYTHONPATH=os.pathsep.join(map(str, (tmp, root / "src", root))),
                COVERAGE_FILE=str(tmp / ".coverage"),
                INVENTORY_FILE=str(inventory),
            )
            args = [
                "coverage",
                "run",
                "--rcfile",
                str(config),
                "--source",
                source,
                "-m",
                "pytest",
                "-q",
                "-o",
                "addopts=",
                "-p",
                "no:cacheprovider",
                "-p",
                "stratum_inventory",
                *selectors,
            ]
            _command(root, env, args, log, timeout)
            if _python_files(root) != initial:
                raise ValueError("Python files changed during the run.")
            _command(
                root,
                env,
                ["coverage", "json", "--rcfile", str(config), "--show-contexts", "-o", str(report)],
                log,
                timeout,
            )
            results = json.loads(inventory.read_text(encoding="utf8"))
            if (
                not results
                or "passed" not in results.values()
                or set(results.values()) - {"skipped", "passed"}
            ):
                raise ValueError("Missing or incomplete test outcomes.")
            manifest["runs"][name] = dict(
                selectors=list(selectors),
                report_sha256=_fingerprint(report),
                inventory_sha256=_fingerprint(inventory),
                passed=list(results.values()).count("passed"),
                skipped=list(results.values()).count("skipped"),
            )
    if _fingerprint(config) != manifest["configuration_sha256"]:
        raise ValueError("Coverage settings changed.")
    for name, entry in manifest["runs"].items():
        if (
            _fingerprint(out / f"{name}.json") != entry["report_sha256"]
            or _fingerprint(out / f"{name}.tests.json") != entry["inventory_sha256"]
        ):
            raise ValueError("Captured evidence changed.")
    result = audit(repo, before, head, out / "full.json", out / "early.json")
    (out / "patch.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    summary = markdown(result) + "\n\n"
    for name, row in manifest["runs"].items():
        summary += f"- {name.capitalize()} · {row['passed']} passed, {row['skipped']} skipped\n"
    summary += f"- Python {manifest['python']} · one worker · {result['counts']['excluded_lines']} excluded changed lines\n"
    (out / "summary.md").write_text(summary, encoding="utf8")
    manifest["audit_sha256"] = _fingerprint(out / "patch.json")
    (out / "capture.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
    return result

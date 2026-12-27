"""Rename every non-typing top-level import in three packaging modules, one at a time."""

from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from benchmarks.early_batch.replay import HERE, git

from codeatlas.coverage_plan import manifest, plan

BASE = "85442b8032cb7bae72866dfd7782234a98dd2fb7"
MODULES = ("specifiers", "requirements", "markers")
TESTS = [f"tests/test_{name}.py" for name in MODULES]
LIMIT = 3


def cases(path):
    original = path.read_bytes()
    for stmt in ast.parse(original).body:
        if not isinstance(stmt, (ast.ImportFrom, ast.Import)):
            continue
        if isinstance(stmt, ast.ImportFrom) and stmt.module in {"typing", "__future__"}:
            continue
        for alias in stmt.names:
            assert alias.lineno == alias.end_lineno and alias.name != "*"
            lines = original.splitlines(keepends=True)
            line = lines[alias.lineno - 1]
            rename = f"{alias.name} as _renamed_binding".encode()
            lines[alias.lineno - 1] = (
                line[: alias.col_offset] + rename + line[alias.end_col_offset :]
            )
            yield alias.asname or alias.name, b"".join(lines)


def run(out, label, targets, record=False, checkout=None):
    repo = checkout or out / "repo"
    report = out / f"{label}.json"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PYTEST_", "COVERAGE_", "COV_CORE_"))
    }
    env.update(
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join([str(repo / "src"), str(HERE), env.get("PYTHONPATH", "")]),
        STUDY_REPORT=str(report),
        COVERAGE_FILE=str(out / ".coverage"),
    )
    args = [
        sys.executable,
        "-m",
        "pytest",
        "--tb=no",
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "study_clock",
    ]
    if record:
        config = out / "baseline.ini"
        config.write_text(f"[run]\ncontext = {BASE}\n")
        args.extend(
            [
                "-p",
                "pytest_cov.plugin",
                "--cov=packaging",
                "--cov-context=test",
                f"--cov-config={config}",
                "--cov-report=",
            ]
        )
    with (out / f"{label}.log").open("w") as log:
        status = subprocess.run(
            [*args, *targets], cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180
        )
        if record:
            status.check_returncode()
    if status.returncode == 2 and "during collection" in Path(log.name).read_text():
        return None
    if status.returncode not in (0, 1) or not report.exists():
        raise RuntimeError(log.name)
    outcomes = json.loads(report.read_bytes())
    if not record:
        report.unlink()
    failures = {node for node, (outcome, _) in outcomes.items() if outcome == "failed"}
    assert outcomes and bool(failures) == bool(status.returncode)
    return set(outcomes), failures


def widest(contexts):
    counts = Counter()
    for labels in contexts.values():
        counts.update({label[len(BASE) + 1 : -4] for label in labels if label.endswith("|run")})
    return sorted(counts, key=lambda node: (-counts[node], node))[:LIMIT]


def measure(job):
    out, module, name, source, broad = job
    path = f"src/packaging/{module}.py"
    label = f"{module}-{name}"
    print(label, flush=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        root = Path(temp)
        git(root, "clone", "-q", "--no-checkout", str(out / "repo"), "repo")
        repo = root / "repo"
        git(repo, "checkout", "-q", "--detach", BASE)
        (repo / path).write_bytes(source)
        git(repo, "commit", "-qam", f"Seed a renamed import in {label}")
        head = git(repo, "rev-parse", "HEAD")
        picks = {"widest": broad}
        for strategy in ("greedy", "impact"):
            request = manifest(
                plan(repo, BASE, head, out / f"{module}.json", LIMIT, ranking=strategy)
            )
            assert not request["changed_tests"]
            picks[strategy] = request["selectors"]
        # Freeze all selectors before looking at any head outcomes.
        initial = run(out, label + "-one", TESTS, checkout=repo)
        assert initial == run(out, label + "-two", TESTS, checkout=repo)
        row = dict(module=module, binding=name, head=head, selectors=picks)
        if initial is None:
            row["status"] = "collection_error"
        else:
            nodes, failures = initial
            assert nodes == set(json.loads((out / "prior.json").read_bytes()))
            row.update(status="failed" if failures else "unaffected", new_failures=len(failures))
            detections = {}
            for method, targets in picks.items():
                if targets:
                    observed, found = run(out, label + "-" + method, targets, checkout=repo)
                    assert observed == set(targets) and found == failures & observed
                else:
                    found = set()
                detections[method] = sorted(found)
            row["detected"] = detections
        (out / f"{label}.row").write_text(json.dumps(row))
        return row


def evaluate(out, workers):
    jobs = []
    for module in MODULES:
        path = f"src/packaging/{module}.py"
        report = out / f"{module}.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--show-contexts",
                "--include",
                path,
                "-o",
                str(report),
            ],
            env=dict(os.environ, COVERAGE_FILE=str(out / ".coverage")),
            cwd=out / "repo",
            check=True,
        )
        broad = widest(json.loads(report.read_bytes())["files"][path]["contexts"])
        jobs.extend(
            (out, module, name, source, broad) for name, source in cases(out / "repo" / path)
        )
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(measure, jobs))
    data = dict(
        base=BASE,
        tests=TESTS,
        suite_size=len(json.loads((out / "prior.json").read_bytes())),
        selector_limit=LIMIT,
        cases=rows,
    )
    (out / "mutations.json").write_text(json.dumps(data, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Local packaging Git clone")
    parser.add_argument("output", type=Path, help="New directory for isolated checkouts and logs")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    repo = out / "repo"
    git(out, "clone", "-q", "--local", "--no-checkout", str(args.project.resolve()), "repo")
    git(repo, "checkout", "-q", "--detach", BASE)
    _, failed = run(out, "prior", TESTS, record=True)
    assert not failed
    evaluate(out, args.workers)


if __name__ == "__main__":
    main()

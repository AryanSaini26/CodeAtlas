"""Replay pure additions in independent, disposable checkouts. Requires Git and pytest-cov."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.early_batch.replay import HERE

from codeatlas.coverage_plan import manifest, plan

PROJECTS = {
    "toolz": (
        "pytoolz/toolz",
        "451af60dec590a6010e2babdbf391ea8f815122f",
        "toolz/dicttoolz.py",
        [
            "toolz/tests/test_dicttoolz.py",
            "toolz/tests/test_curried.py",
            "toolz/tests/test_curried_doctests.py",
        ],
    ),
    "jmespath": (
        "jmespath/jmespath.py",
        "2812594e69d43098ef60f81f4efc404c071b0418",
        "jmespath/functions.py",
        ["tests/test_functions.py", "tests/test_compliance.py"],
    ),
}


def git(repo, *args):
    env = dict(
        os.environ,
        GIT_AUTHOR_DATE="2026-12-27T00:00:00Z",
        GIT_COMMITTER_DATE="2026-12-27T00:00:00Z",
    )
    return subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=Replay",
            "-c",
            "user.email=replay@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        text=True,
        cwd=repo,
        env=env,
    ).strip()


def generate(source, key, guarded):
    """One new return before every non-null return of a public operation."""
    tree = ast.parse(source)
    functions = sorted(
        (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)), key=lambda n: n.lineno
    )
    for fn in functions:
        if key == "toolz" and fn.name.startswith("_"):
            continue
        if key == "jmespath" and not fn.name.startswith("_func_"):
            continue
        for node in sorted(
            (n for n in ast.walk(fn) if isinstance(n, ast.Return)), key=lambda n: n.lineno
        ):
            if node.value is None or (
                isinstance(node.value, ast.Constant) and node.value.value is None
            ):
                continue
            lines = source.splitlines(keepends=True)
            assert lines[node.lineno - 1].lstrip().startswith("return ")
            stmt = "return None"
            if guarded:
                # The first data argument, skipping receiver and callback slots.
                args = [
                    a.arg
                    for a in fn.args.args
                    if a.arg not in {"self", "func", "predicate", "expref"}
                ]
                value = args[0] if args else fn.args.vararg.arg
                stmt = f"if not {value}: return None"
            lines.insert(node.lineno - 1, " " * node.col_offset + stmt + "\n")
            yield node.lineno, fn.name, "".join(lines)


def run(folder, targets, label, record=False):
    directory = folder / "repo"
    args = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=no",
        "-p",
        "no:cacheprovider",
        "-p",
        "study_clock",
    ]
    output = folder / f"{label}.json"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_")) and k != "JMESPATH_TEST"
    }
    env.update(
        PYTHONPATH=str(HERE),
        PYTHONHASHSEED="0",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONDONTWRITEBYTECODE="1",
        STUDY_REPORT=str(output),
        COVERAGE_FILE=str(folder / ".coverage"),
    )
    if record:
        args += [
            "-p",
            "pytest_cov.plugin",
            "--cov=" + folder.name,
            "--cov-context=test",
            f"--cov-config={folder / 'base.ini'}",
            "--cov-report=",
        ]
    with (folder / f"{label}.log").open("w") as log:
        status = subprocess.run(
            [*args, *targets],
            env=env,
            cwd=directory,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
    if status.returncode not in (0, 1):
        raise RuntimeError(log.name)
    outcomes = {node: event[0] for node, event in json.loads(output.read_bytes()).items()}
    assert outcomes and set(outcomes.values()) <= {"passed", "failed"}
    assert ("failed" in outcomes.values()) == bool(status.returncode)
    return outcomes


def prepare(out, name, clones, guarded):
    full_name, base, path, tests = PROJECTS[name]
    folder = out / name
    folder.mkdir()
    directory = folder / "repo"
    origin = (
        str(clones / full_name.split("/")[1]) if clones else f"https://github.com/{full_name}.git"
    )
    git(folder, "clone", "-q", "--no-checkout", origin, "repo")
    git(directory, "checkout", "-q", "--detach", base)
    (folder / "base.ini").write_text(f"[run]\ncontext = {base}\n")
    control = run(folder, tests, "prior", True)
    assert set(control.values()) == {"passed"}
    coverage = folder / "coverage.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "json",
            "--show-contexts",
            "--include=" + path,
            "--data-file=" + str(folder / ".coverage"),
            "-o",
            str(coverage),
        ],
        cwd=directory,
        check=True,
    )
    counts = Counter()
    for values in json.loads(coverage.read_bytes())["files"][path]["contexts"].values():
        counts.update({v[len(base) + 1 : -4] for v in values if v.endswith("|run")})
    widest = min(counts, key=lambda node: (-counts[node], node))
    assert widest in control
    decisions = []
    for line, func, mutation in generate((directory / path).read_text(), name, guarded):
        git(directory, "checkout", "-q", "--detach", base)
        (directory / path).write_text(mutation)
        git(directory, "commit", "-qam", f"Seed premature return in {path} before line {line}")
        head = git(directory, "rev-parse", "HEAD")
        git(directory, "branch", f"seed-{line}", head)
        plans = {"widest": [widest]}
        for ranking in ("impact", "anchors"):
            result = plan(directory, base, head, coverage, 1, ranking=ranking)
            assert result["old_lines"] == result["selected"] == 0 and result["added_lines"] == 1
            plans[ranking] = manifest(result)["selectors"]
            assert set(plans[ranking]) <= control.keys()
        decisions.append(dict(line=line, function=func, head=head, selectors=plans))
    git(directory, "checkout", "-q", "--detach", base)
    assert len({row["line"] for row in decisions}) == len(decisions)
    data = dict(
        name=name,
        project=full_name,
        base=base,
        source=path,
        tests=tests,
        count=len(control),
        cases=decisions,
    )
    (folder / "decisions.json").write_text(json.dumps(data, indent=2) + "\n")
    print(name, len(control), "tests", len(decisions), "mutations planned", flush=True)


def evaluate(out, name):
    folder = out / name
    directory = folder / "repo"
    data = json.loads((folder / "decisions.json").read_bytes())
    control = set(json.loads((folder / "prior.json").read_bytes()))
    for row in data["cases"]:
        label = str(row["line"])
        git(directory, "checkout", "-q", "--detach", row["head"])
        first = run(folder, data["tests"], label + "-one")
        assert set(first) == control and first == run(folder, data["tests"], label + "-two")
        failures = sorted(n for n, v in first.items() if v == "failed")
        row["failed"] = len(failures)
        row["failure_digest"] = hashlib.sha256(json.dumps(failures).encode()).hexdigest()
        row["hits"] = {}
        for method, selectors in row["selectors"].items():
            actual = run(folder, selectors, label + "-" + method) if selectors else {}
            assert actual == {selector: first[selector] for selector in selectors}
            row["hits"][method] = sum(outcome == "failed" for outcome in actual.values())
        print(name, label, len(failures), row["hits"], flush=True)
    git(directory, "checkout", "-q", "--detach", data["base"])
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--clones", type=Path, help="Local parents of toolz/ and jmespath.py/")
    parser.add_argument("--guarded", action="store_true", help="Insert a conditional early return")
    parser.add_argument("--stage", choices=["plan", "evaluate", "both"], default="both")
    opts = parser.parse_args()
    out = opts.out.resolve()
    out.mkdir(exist_ok=True)
    if opts.stage != "evaluate":
        for key in PROJECTS:
            prepare(out, key, opts.clones.resolve() if opts.clones else None, opts.guarded)
    if opts.stage != "plan":
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(pool.map(lambda key: evaluate(out, key), PROJECTS))
        (out / "results.json").write_text(json.dumps(records, indent=2) + "\n")

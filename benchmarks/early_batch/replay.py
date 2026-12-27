"""Replay exact historical failures and transparent seeded faults on local Git copies."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from codeatlas.coverage_plan import manifest, plan

HERE = Path(__file__).resolve().parent
METHODS = ("normal", "changed", "individual", "greedy")
LIMIT = 3
BUDGETS_MS = (1000, 2000)


@dataclass(frozen=True)
class Case:
    project: str
    base: str
    head: str = ""
    # Exact substitutions for the seeded cases. Empty left side creates a file.
    edits: tuple[tuple[str, str, str], ...] = ()

    @property
    def name(self):
        return self.project + ("-history" if self.head else "-seed")


CLICK = "308cc08a711f1ec372fd7fa5acca8e8a1a04ee70"
HUMANIZE = "fb3322a74bad97cda90e601f64959a649bc33001"
MORE = "94b15e6794082216f3151d139b3f09422d446196"
CASES = (
    Case("click", CLICK, "4336a5d3eaf5500a6f3041b30c7887361dea5737"),
    Case("humanize", HUMANIZE, "f425205cee88d6d77021f78a92619d3f4909c8b6"),
    Case("more-itertools", MORE, "20c41eae5e58e5a92edd3756c42a705a42294c19"),
    Case(
        "click",
        CLICK,
        edits=(
            (
                "click/formatting.py",
                "min(widths[0], col_max) + col_spacing",
                "min(widths[0], col_max) + 1",
            ),
        ),
    ),
    Case(
        "humanize",
        HUMANIZE,
        edits=(
            ("src/humanize/filesize.py", "(gnu or binary)", "(binary or gnu)"),
            ("src/humanize/filesize.py", '"%d Byte"', '"%d Bytes"'),
            ("src/humanize/filesize.py", '"%dB"', '"%db"'),
        ),
    ),
    Case(
        "more-itertools",
        MORE,
        edits=(
            ("more_itertools/more.py", "return iterable[-1]", "return iterable[0]"),
            (
                "more_itertools/more.py",
                "return default\n\n\ndef last(",
                "return None\n\n\ndef last(",
            ),
            (
                "tests/test_fallback.py",
                "",
                "from more_itertools import first\ndef test_one(): assert first([1]) == 1\n",
            ),
        ),
    ),
)


def git(repo, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.email=study@example.org",
            "-c",
            "user.name=Study",
            *args,
        ],
        env=dict(
            os.environ,
            GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
            GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
        ),
        cwd=repo,
        text=True,
    ).strip()


def prepare(repo, case):
    if case.head:
        git(repo, "checkout", "-q", "--detach", case.head)
    else:
        for path, old, new in case.edits:
            target = repo / path
            if old:
                text = target.read_text()
                assert text.count(old) == 1, (path, old)
                target.write_text(text.replace(old, new))
            else:
                with target.open("x") as f:
                    f.write(new)
            git(repo, "add", path)
        git(repo, "commit", "-qm", "Deliberate regression for " + case.project)
    head = git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD^") == case.base
    assert not git(repo, "status", "--porcelain")
    return head


def test(out, case, label, selectors, started, baseline=False):
    repo = out / "repo"
    results = out / f"{label}.json"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_"))
    }
    env.update(
        PYTHONPATH=os.pathsep.join([str(repo / "src"), str(HERE), env.get("PYTHONPATH", "")]),
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        STUDY_REPORT=str(results),
        COVERAGE_FILE=str(out / ".coverage"),
    )
    args = ["pytest", "-q", "--color=no", "-p", "no:cacheprovider", "-p", "study_clock"]
    if case.project == "click":
        # Legacy callback tests require warnings to reach the test's CLI output.
        args.extend(["-p", "no:warnings"])
    if case.project == "more-itertools" and case.head:
        args.extend(["--doctest-modules"])
        if not selectors:
            args.extend(["more_itertools", "tests"])
    if baseline:
        config = out / "baseline.ini"
        config.write_text(f"[run]\ncontext = {case.base}\n")
        args.extend(
            [
                "-p",
                "pytest_cov.plugin",
                "--cov=" + case.project.replace("-", "_"),
                "--cov-context=test",
                f"--cov-config={config}",
                "--cov-report=",
            ]
        )
    with (out / f"{label}.log").open("w") as log:
        result = subprocess.run(
            [sys.executable, "-m", *args, *selectors],
            cwd=repo,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
        if result.returncode not in (0, 1) or not results.exists():
            raise RuntimeError(f"Inspect {log.name} for collection or execution errors")
        if baseline:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "coverage",
                    "json",
                    "--show-contexts",
                    "-o",
                    str(out / "base.json"),
                ],
                cwd=repo,
                env=env,
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
    duration = (time.monotonic_ns() - started) / 1e6
    observed = json.loads(results.read_bytes())
    failures = {
        node: (reported - started) / 1e6
        for node, (status, reported) in observed.items()
        if status == "failed"
    }
    assert observed and bool(failures) == bool(result.returncode)
    assert all(0 < t <= duration for t in failures.values())
    return {"ms": round(duration, 1), "tests": len(observed), "failures": failures}


def replay(root, projects, case, repeats):
    print(case.name, flush=True)
    out = root / case.name
    out.mkdir()
    repo = out / "repo"
    git(out, "clone", "-q", "--local", "--no-checkout", str(projects / case.project), "repo")
    git(repo, "checkout", "-q", "--detach", case.base)
    plain = test(out, case, "plain", [], time.monotonic_ns())
    prior = test(out, case, "baseline", [], time.monotonic_ns(), baseline=True)
    existing = set(prior.pop("failures"))
    assert existing == set(plain.pop("failures"))
    assert prior["tests"] == plain["tests"]
    head = prepare(repo, case)
    methods = {name: [] for name in METHODS}
    requests = {}
    for i in range(repeats):
        for name in METHODS[i:] + METHODS[:i]:
            started = time.monotonic_ns()
            selectors = []
            if name != "normal":
                source = None if name == "changed" else out / "base.json"
                request = manifest(plan(repo, case.base, head, source, LIMIT, ranking=name))
                selectors = request["changed_tests"] + request["selectors"]
                if name == "greedy" and i == 0:
                    (out / "plan.json").write_text(json.dumps(request, indent=2))
            elapsed = round((time.monotonic_ns() - started) / 1e6, 1)
            assert requests.setdefault(name, selectors) == selectors
            if name != "normal" and not selectors:
                run = {"ms": elapsed, "tests": 0, "failures": {}}
            else:
                run = test(out, case, f"{name}-{i}", selectors, started)
            methods[name].append(dict(plan_ms=elapsed, **run))
    assert not git(repo, "status", "--porcelain")
    expected = set(methods["normal"][0]["failures"]) - existing
    assert expected, "No reproducible new failure"
    collection = list(json.loads((out / "normal-0.json").read_bytes()))
    summary = {}
    for name, runs in methods.items():
        found = set(runs[0]["failures"]) - existing
        assert found <= expected
        ordered = (
            collection
            if name == "normal"
            else [
                node
                for target in requests[name]
                for node in collection
                if target == node or target == node.partition("::")[0]
            ]
        )
        for i, run in enumerate(runs):
            if run["tests"]:
                assert list(json.loads((out / f"{name}-{i}.json").read_bytes())) == ordered
            assert len(ordered) == run["tests"]
            assert (set(run["failures"]) - existing) == found
            times = [value for node, value in run.pop("failures").items() if node in found]
            run["first_ms"] = round(min(times), 1) if times else None
            run["by_budget"] = [sum(value <= cap for value in times) for cap in BUDGETS_MS]
        summary[name] = {"request": requests[name], "found": sorted(found), "runs": runs}
    print(
        len(expected), "new failures", {n: len(r["found"]) for n, r in summary.items()}, flush=True
    )
    return dict(
        case=case.name,
        base=case.base,
        head=head,
        plain=plain,
        prior=prior,
        existing=sorted(existing),
        methods=summary,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "projects", type=Path, help="Local clones named click, humanize, more-itertools"
    )
    parser.add_argument("output", type=Path, help="New directory outside any checkout")
    parser.add_argument("--repeats", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True)
    cases = []
    for case in CASES:
        cases.append(replay(root, args.projects.resolve(), case, args.repeats))
        report = dict(budgets_ms=BUDGETS_MS, selector_limit=LIMIT, cases=cases)
        (root / "results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Run paired CodeTrials jobs on both endpoints of the original six changes."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from benchmarks.early_batch.replay import CASES, LIMIT, git, prepare

from codeatlas.coverage_plan import manifest, plan


def jobs(out, case, ct, side, selection):
    repo = out / "repo"
    request = out / f"{side}-request.json"
    request.write_text(json.dumps(selection, indent=2))
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_"))
    }
    env.update(
        PYTHONPATH=os.pathsep.join([str(repo / "src"), str(ct / "src"), env.get("PYTHONPATH", "")]),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if case.project == "click":
        env["PYTEST_ADDOPTS"] = "-p no:warnings"
    if case.name == "more-itertools-history":
        env["PYTEST_ADDOPTS"] = "--doctest-modules more_itertools tests"
    command = [
        sys.executable,
        str(ct / "examples/jobs/run.py"),
        str(request),
        str(out / side),
        "--commit",
        selection["head"],
        "--run",
        f"{case.name}-{side}",
        "--configuration",
        "linux-py312",
        "--attempts",
        "2",
    ]
    with (out / f"{side}.log").open("w") as log:
        result = subprocess.run(
            command, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=log, timeout=300
        )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Inspect {log.name}")
    report = json.loads(result.stdout)
    assert report["status"] in ("passed", "not_clean")
    assert not report["problems"] and not report["recovered"]
    assert report["commit"] == selection["head"]
    assert report["verified_jobs"] == report["expected_jobs"]
    assert (
        report["comparison"]["failed_every_full_attempt"] == report["comparison"]["full_failures"]
    )
    return report


def execute(stage, root, source, ct, case, limit):
    print(stage, case.name, flush=True)
    out = root / case.name
    repo = out / "repo"
    if stage == "base":
        out.mkdir(parents=True)
        git(out, "clone", "-q", "--local", "--no-checkout", str(source / case.project), "repo")
        git(repo, "checkout", "-q", "--detach", case.base)
        jobs(
            out,
            case,
            ct,
            "base",
            manifest(plan(repo, case.base, case.base, None, ranking="changed")),
        )
        prepare(repo, case)
        return
    coverage = source / case.name / "base.json"
    selection = manifest(plan(repo, case.base, "HEAD", coverage, limit, ranking="impact"))
    current = jobs(out, case, ct, "head" if limit == LIMIT else f"head-{limit}", selection)
    prior = json.loads((out / "base/review.json").read_bytes())
    return {
        "case": case.name,
        "request": selection,
        "base_jobs": prior["verified_jobs"],
        "head_jobs": current["verified_jobs"],
        "base_failures": prior["comparison"]["full_failures"],
        "comparison": current["comparison"],
        "result_digests": {
            side: {key: value["result_sha256"] for key, value in report["jobs"].items()}
            for side, report in [("base", prior), ("head", current)]
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["base", "head"])
    parser.add_argument(
        "source", type=Path, help="Project clones for base, original replay output for head"
    )
    parser.add_argument("output", type=Path)
    parser.add_argument("codetrials", type=Path)
    parser.add_argument("--limit", type=int, choices=(LIMIT, 5), default=LIMIT)
    args = parser.parse_args()
    root = args.output.resolve()
    ct = args.codetrials.resolve()
    records = [
        execute(args.stage, root, args.source.resolve(), ct, case, args.limit) for case in CASES
    ]
    if args.stage == "head":
        summary = {"codetrials": git(ct, "rev-parse", "HEAD"), "cases": records}
        target = "verification.json" if args.limit == LIMIT else f"verification-{args.limit}.json"
        (root / target).write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()

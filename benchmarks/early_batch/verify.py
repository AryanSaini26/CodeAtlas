"""Re-run the greedy and full batches with CodeTrials and compare exact outcomes."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def verify(root, ct, case):
    name = case["case"]
    print(name, flush=True)
    work = root / name
    repo = work / "repo"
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
    if name.startswith("click"):
        env["PYTEST_ADDOPTS"] = "-p no:warnings"
    if name == "more-itertools-history":
        env["PYTEST_ADDOPTS"] = "--doctest-modules more_itertools tests"
    command = [
        sys.executable,
        str(ct / "examples/jobs/run.py"),
        "../plan.json",
        "../proof",
        "--commit",
        case["head"],
        "--run",
        name,
        "--configuration",
        "linux-py312",
        "--attempts",
        "2",
    ]
    start = time.monotonic_ns()
    with (work / "proof.log").open("w") as log:
        result = subprocess.run(
            command, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=log, timeout=300
        )
    elapsed = round((time.monotonic_ns() - start) / 1e6, 1)
    if result.returncode != 1:
        raise RuntimeError(f"Expected observed test failures, inspect {log.name}")
    report = json.loads(result.stdout)
    assert report["status"] == "not_clean" and not report["problems"] and not report["recovered"]
    assert report["commit"] == case["head"]
    assert report["verified_jobs"] == report["expected_jobs"]
    comparison = report["comparison"]
    assert comparison["failed_every_full_attempt"] == comparison["full_failures"]
    for batch, method in [("early", "greedy"), ("full", "normal")]:
        expected = case["methods"][method]
        assert set(comparison[f"{batch}_failures"]) - set(case["existing"]) == set(
            expected["found"]
        )
        if expected["runs"][0]["tests"]:
            original = list(json.loads((work / f"{method}-0.json").read_bytes()))
            for attempt in (1, 2):
                outcomes = report["jobs"][f"{batch}-1-{attempt}"]["tests"]
                assert list(outcomes) == original
                assert {
                    node for node, status in outcomes.items() if status in {"failed", "error"}
                } == set(comparison[f"{batch}_failures"])
    return {
        "case": name,
        "head": case["head"],
        "elapsed_ms": elapsed,
        "verified_jobs": report["verified_jobs"],
        "comparison": comparison,
        "jobs": {
            job: {key: value for key, value in row.items() if key != "tests"}
            for job, row in report["jobs"].items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Completed replay.py directory")
    parser.add_argument("codetrials", type=Path, help="Local CodeTrials checkout")
    args = parser.parse_args()
    root, ct = args.output.resolve(), args.codetrials.resolve()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ct, text=True).strip()
    cases = json.loads((root / "results.json").read_bytes())["cases"]
    verified = [verify(root, ct, case) for case in cases]
    data = {"codetrials": revision, "cases": verified}
    (root / "verified.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()

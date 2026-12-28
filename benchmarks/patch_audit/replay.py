"""Exercise six real upstream changes in isolated, local clones."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# A named test first, then a separately executed test subset at the same revision.
ITERS = "toolz/tests/test_itertoolz.py"
FUNCS = "toolz/tests/test_functoolz.py"
PARSER = "tests/test_parser.py"
SEARCH = "tests/test_search.py"
COMPLIANCE = "tests/test_compliance.py"
WRAP = "tests/test_textwrap.py"
CASES = [
    (
        "empty",
        "pytoolz/toolz",
        "d2eba0374a452c2b18fe188b04527e22bda3548c",
        ITERS + "::test_interpose_empty",
        [ITERS],
    ),
    (
        "length",
        "pytoolz/toolz",
        "5a7e078c941c990dcaca53ac6920e5d5c0b1475f",
        ITERS + "::test_partition_all",
        [ITERS],
    ),
    (
        "annotations",
        "pytoolz/toolz",
        "a1e25cbd2c398b534f0736f5838e416202b0cb28",
        FUNCS + "::test_compose_annotations",
        [FUNCS],
    ),
    (
        "cache",
        "jmespath/jmespath.py",
        "9d91fa0e6d64f3ca7f11c96fbe4cbe55a35202ac",
        PARSER + "::TestParser::test_field",
        [PARSER, COMPLIANCE],
    ),
    (
        "comparison",
        "jmespath/jmespath.py",
        "9eb120d75cab800117c2e6649f27e3a37a9b7748",
        SEARCH + "::TestPythonSpecificCases::test_can_compare_strings",
        [SEARCH, COMPLIANCE],
    ),
    (
        "wrapping",
        "jquast/wcwidth",
        "dfe8a44bed5c95d62be48dfc7a5e057d1b2d842a",
        WRAP + "::test_wrap_mandatory_breaks",
        [WRAP],
    ),
]


def git(path, *args):
    return subprocess.check_output(["git", *args], cwd=path, text=True).strip()


def measure(root, clones, case):
    name, project, head, early, tests = case
    folder = root / name
    folder.mkdir()
    origin = clones / project.split("/")[1]
    repo = folder / "repo"
    git(folder, "clone", "-q", "--no-checkout", "--local", str(origin), "repo")
    git(repo, "checkout", "-q", "--detach", head)
    base = git(repo, "rev-parse", "HEAD^")
    module = project.split("/")[1].split(".")[0]
    config = folder / "config.ini"
    config.write_text("[run]\ncontext = " + head + "\nbranch = True\n")
    counts = {}
    for batch, selectors in [("early", [early]), ("full", tests)]:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PYTEST_", "COV_CORE_", "COVERAGE_")) and k != "JMESPATH_TEST"
        }
        env.update(
            PYTHONPATH=str(repo),
            PYTHONDONTWRITEBYTECODE="1",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            WCWIDTH_PYTHON="1",
            PYTHONHASHSEED="0",
            COVERAGE_FILE=str(folder / (batch + ".cov")),
        )
        with (folder / (batch + ".log")).open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "--tb=short",
                    "-p",
                    "no:cacheprovider",
                    "-c",
                    str(config),
                    "--rootdir",
                    str(repo),
                    "-p",
                    "pytest_cov.plugin",
                    "--cov=" + module,
                    "--cov-config",
                    str(config),
                    "--cov-report=",
                    *selectors,
                ],
                check=True,
                cwd=repo,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=150,
            )
        summary = (folder / (batch + ".log")).read_text().splitlines()[-1]
        print(name, batch, summary, flush=True)
        counts[batch] = int(re.search(r"(\d+) passed", summary)[1])
        subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--show-contexts",
                "--rcfile",
                str(config),
                "-o",
                str(folder / (batch + ".json")),
            ],
            check=True,
            cwd=repo,
            env=env,
            stdout=subprocess.DEVNULL,
        )
    return dict(
        name=name,
        project=project,
        base=base,
        head=head,
        early=early,
        reference=tests,
        passed=counts,
    )


def summarize(root):
    from codeatlas.patch_audit import audit

    records = []
    for record in json.loads((root / "runs.json").read_bytes()):
        folder = root / record["name"]
        result = audit(
            folder / "repo",
            record["base"],
            record["head"],
            folder / "full.json",
            folder / "early.json",
        )
        assert record["head"] == result["head"] and record["base"] == result["base"]
        records.append({**record, "files": result["files"], "counts": result["counts"]})
        print(record["name"], result["counts"])
    (root / "results.json").write_text(json.dumps(records, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--clones", type=Path, help="Directory holding the three local repositories"
    )
    parser.add_argument("--stage", choices=["measure", "summarize", "both"], default="both")
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(exist_ok=True)
    if args.stage != "summarize":
        if args.clones is None:
            parser.error("Provide --clones for measurements")
        with ThreadPoolExecutor(max_workers=3) as pool:
            runs = list(pool.map(lambda c: measure(root, args.clones.resolve(), c), CASES))
        (root / "runs.json").write_text(json.dumps(runs, indent=2) + "\n")
    if args.stage != "measure":
        summarize(root)

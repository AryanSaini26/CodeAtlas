"""Measure the contribution of call extraction on historical test/source co-changes."""

import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from codeatlas.investigation.report import investigate  # noqa: E402
from codeatlas.search.source import package_source  # noqa: E402


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo)


def test_id(path, before, after):
    """Choose a changed function body already present on both sides."""

    def cases(body):
        try:
            tree = ast.parse(body)
        except (ValueError, SyntaxError, RecursionError):
            return {}
        found = {}

        def walk(nodes, prefix):
            for node in nodes:
                if isinstance(node, ast.ClassDef):
                    walk(node.body, prefix + node.name + "::")
                if isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and node.name.startswith("test_"):
                    found[prefix + node.name] = ast.dump(node)

        walk(tree.body, path + "::")
        return found

    old, new = cases(before), cases(after)
    return next((key for key in sorted(old.keys() & new.keys()) if old[key] != new[key]), None)


def measure(repo, head, count, *, paired=False, public=False):
    if not 1 <= count <= 500:
        raise ValueError("Choose 1 to 500 first-parent commits")
    sha = (
        git(repo, "rev-parse", "--verify", "--end-of-options", head + "^{commit}").decode().strip()
    )
    commits = (
        git(repo, "rev-list", "--first-parent", "--parents", f"-{count + 1}", sha)
        .decode()
        .splitlines()
    )
    if len(commits) <= count:
        raise ValueError("Fetch enough first-parent history, including the last parent")
    skipped = Counter()
    rows = []
    for record in commits[:count]:
        ids = record.split()
        if len(ids) < 2:
            skipped["no_parent"] += 1
            continue
        commit, base = ids[:2]
        paths = (
            git(
                repo,
                "diff",
                "--no-ext-diff",
                "--no-renames",
                "--diff-filter=M",
                "--name-only",
                "-z",
                base,
                commit,
                "--",
                "*.py",
            )
            .decode()
            .split("\0")
        )
        tests = sorted(p for p in paths if re.search(r"(?:^|/)(?:test_[^/]*|[^/]+_test)\.py$", p))
        targets = {p for p in paths if package_source(p)} - set(tests)
        if not tests or not targets:
            skipped["no_source_or_test"] += 1
            continue
        selector = None
        for path in tests:
            before, after = (git(repo, "show", f"{ref}:{path}") for ref in (base, commit))
            if max(len(before), len(after)) <= 2_000_000:
                selector = test_id(path, before, after)
            if selector:
                break
        if not selector:
            skipped["no_changed_existing_test"] += 1
            continue
        row = {}
        for flag, key in [(False, "selector"), (True, "calls")]:
            data = json.loads(investigate(repo, selector, ref=base, use_test_calls=flag))
            row[key] = next(
                (i for i, lead in enumerate(data["leads"], 1) if lead["path"] in targets), None
            )
        if paired:
            alt = json.loads(investigate(repo, selector, ref=base, keep_test_lead=True))
            row["paired"] = next(
                (i for i, lead in enumerate(alt["leads"], 1) if lead["path"] in targets), None
            )
        if public:
            row["commit"] = commit
            row["test"] = selector
            row["targets"] = sorted(targets)
        rows.append(row)
    return {
        "format": "stratum.cochange.v1",
        "scanned": count,
        "skipped": dict(skipped),
        "ranks": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--paired", action="store_true", help="Also score --keep-test-lead")
    parser.add_argument(
        "--public",
        action="store_true",
        help="Include commit IDs, test names and paths for public projects only",
    )
    options = parser.parse_args()
    try:
        print(
            json.dumps(
                measure(
                    options.repo,
                    options.head,
                    options.count,
                    paired=options.paired,
                    public=options.public,
                ),
                separators=(",", ":"),
            )
        )
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))

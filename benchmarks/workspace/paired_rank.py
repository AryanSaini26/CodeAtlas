"""Compare the same file budgets, keeping gains and regressions separate."""

import json
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from codeatlas.investigation.issue_search import locate
from codeatlas.investigation.workspace_search import build, snapshot


def report(rows):
    if not rows or len({r["issue"] for r in rows}) != len(rows):
        raise ValueError("Expected unique reports")
    for scope in ("all", "path-free", "transfer"):
        subset = [
            r
            for r in rows
            if scope == "all"
            or (not r["explicit_path"] if scope == "path-free" else r["group"] == scope)
        ]
        if not subset:
            continue
        for k in (1, 5):

            def hit(row, method):
                return bool(set(row["gold"]).intersection(row[method][:k]))

            for baseline in ("weighted", "fused"):
                changes = [int(hit(r, "declarations")) - int(hit(r, baseline)) for r in subset]
                if any(r["explicit_path"] and r["declarations"] != r["fused"] for r in subset):
                    raise ValueError("Path ranking changed")
                print(
                    "DECLARATIONS",
                    scope,
                    len(subset),
                    "top",
                    k,
                    baseline,
                    sum(hit(r, baseline) for r in subset),
                    "candidate",
                    sum(hit(r, "declarations") for r in subset),
                    "gains",
                    changes.count(1),
                    "losses",
                    changes.count(-1),
                )


def replay():
    cases = json.loads(Path(__file__).with_name("title_cases.json").read_text())
    rows = []
    for case in cases:
        # A depth-limited fetch mutates Git's shallow boundary for the entire repo.
        # Give each fix its own boundary, even for consecutive fixes in one project.
        with tempfile.TemporaryDirectory() as folder:
            repo, fix = case["repo"], case["fix"]
            if repo not in {
                "pallets/click",
                "pallets/werkzeug",
                "psf/black",
                "python-attrs/attrs",
            } or not re.fullmatch("[0-9a-f]{40}", fix):
                raise ValueError("Invalid source")
            root = Path(folder)

            def git(*args):
                return (
                    subprocess.check_output(["git", *args], cwd=root, timeout=180).decode().strip()
                )

            git("init", "--bare", "-q")
            git("fetch", "--no-tags", "--depth=2", "-q", f"https://github.com/{repo}.git", fix)
            base = git("rev-parse", fix + "^")
            with closing(sqlite3.connect(":memory:")) as db:
                build(db, base, snapshot(root, base))
                hits = {
                    k: [x["path"] for x in locate(db, base, case["title"], signal=mode)]
                    for k, mode in [
                        ("weighted", "bm25"),
                        ("fused", None),
                        ("declarations", "definitions"),
                    ]
                }
            # Read changed paths only after every ranking has been frozen.
            gold = git("diff", "--name-only", "--diff-filter=MD", base, fix).splitlines()
            rows.append(
                dict(
                    issue=f"{repo}#{case['issue']}",
                    group="titles",
                    gold=gold,
                    explicit_path=False,
                    **hits,
                )
            )
            print(
                rows[-1]["issue"], {k: int(bool(set(gold) & set(v[:1]))) for k, v in hits.items()}
            )
    report(rows)


if __name__ == "__main__":
    replay()

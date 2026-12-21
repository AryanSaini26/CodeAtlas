"""Frozen pre-change search evaluation. Never import the target repository."""

import csv
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from issue_search import PATH, locate, traceback_matches
from workspace_search import build, package_source, search, snapshot

REPOS = {
    "python-attrs/cattrs": "150d96fa9ed27bafd5e7be744e236e6e1efc214d",
    "pypa/twine": "ecad921d4a44091bf01d5b9ec8833d51bfdf58eb",
    "marshmallow-code/marshmallow": "91094c2c2ce05ac4a1a3f8d4748843e6c928d3a4",
    "scrapy/parsel": "f458edd33e54dc0986e0a918fafa9a39788f73c3",
}


def cases(root, repo, tip):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], text=True).splitlines()

    if not root.exists():
        root.mkdir(parents=True)
        git("init", "--bare", "-q")
        git("fetch", "--no-tags", "--depth=310", f"https://github.com/{repo}.git", tip)
    count = 0
    for line in git("log", "--first-parent", "--no-merges", "-220", "--format=%H%x09%P%x09%s", tip):
        sha, base, title = line.split("\t", 2)
        if not base or not title.strip():
            continue
        gold = [
            p
            for p in git(
                "diff", "--name-only", "--diff-filter=MD", "--no-renames", base, sha, "--", "*.py"
            )
            if package_source(p)
        ]
        if not gold:
            continue
        sources = list(snapshot(root, base))
        if not set(gold) <= {p for p, _ in sources}:
            continue
        # Fixed developer shortcut: grep for the longest identifier-like token.
        token = max(re.findall(r"[A-Za-z_]\w*", title), key=len, default="")
        grep = []
        if token:
            result = subprocess.run(
                ["git", "-C", root, "grep", "-ilF", "-e", token, base, "--", "*.py"],
                capture_output=True,
                text=True,
            )
            if result.returncode not in (0, 1):
                raise RuntimeError(result.stderr)
            allowed = {p for p, _ in sources}
            grep = [p for s in result.stdout.splitlines() if (p := s.split(":", 1)[1]) in allowed][
                :5
            ]
        with closing(sqlite3.connect(":memory:")) as db:
            build(db, base, sources)
            yield dict(
                repo=repo,
                sha=sha,
                base=base,
                title=title,
                gold=gold,
                files=len(sources),
                grep=grep,
                token=token,
                explicit=bool(PATH.search(title)),
                text=search(db, base, title)["source"],
                fused=[r["path"] for r in locate(db, base, title)],
            )
        count += 1
        if count == 25:
            break


def summary(rows):
    for label in [*REPOS, "all"]:
        group = [r for r in rows if label == "all" or r["repo"] == label]
        print(label, len(group), "explicit", sum(r["explicit"] for r in group))
        for k in (1, 5):
            hits = {
                m: [bool(set(r["gold"]).intersection(r[m][:k])) for r in group]
                for m in ("grep", "text", "fused")
            }
            diff = [x - y for x, y in zip(hits["fused"], hits["text"])]
            print(
                k,
                {m: sum(h) for m, h in hits.items()},
                "wins/losses",
                diff.count(1),
                diff.count(-1),
            )


def split():
    issues = {r["issue"]: r for r in json.loads(Path("queries.json").read_text())}
    with Path(__file__).with_name("comparison.csv").open() as f:
        ranks = list(csv.DictReader(f))
    assert len(issues) == len(ranks) == 680
    for r in ranks:
        q = issues[r["issue"]]
        assert q["sha"] == r["revision"] and q["group"] == r["group"]
        r["explicit"] = bool(PATH.search(q["body"].strip()[:16384]))
    for group in ("verified", "transfer"):
        for explicit in (True, False):
            subset = [r for r in ranks if r["group"] == group and r["explicit"] == explicit]
            print(
                group,
                explicit,
                len(subset),
                *[
                    sum(0 < int(r[m]) <= k for r in subset)
                    for k in (1, 5)
                    for m in ("body", "fused")
                ],
            )


def probes():
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, "v", ((f"0:src/service{i}/api.py", b"") for i in range(10000)))
        for mode in ("index", "scan"):
            if mode == "scan":
                db.execute("DROP TABLE aliases")
            samples = []
            for i in range(101):
                t = time.perf_counter_ns()
                assert list(traceback_matches(db, [f"tmp/service{i}/api.py"])) == [
                    f"0:src/service{i}/api.py"
                ]
                samples.append((time.perf_counter_ns() - t) / 1000)
            print(mode, "median us", sorted(samples)[50])


if __name__ == "__main__":
    if sys.argv[1:] == ["split"]:
        split()
    elif sys.argv[1:] == ["probes"]:
        probes()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(sys.argv[1] if len(sys.argv) > 1 else tmp)
            rows = [
                r
                for repo, tip in REPOS.items()
                for r in cases(root / repo.split("/")[-1], repo, tip)
            ]
            summary(rows)
            Path("heldout.json").write_text(json.dumps(rows, sort_keys=True) + "\n")

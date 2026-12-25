"""Pre-fix GitHub issue retrieval. Read only source blobs and issue text."""

import hashlib
import json
import math
import sqlite3
import statistics
import subprocess
import sys
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

from issue_search import PATH, SQL, _query, locate
from workspace_search import build, snapshot

HERE = Path(__file__).parent
METHODS = ("bm25", "fused", "symbols", "imports", "both")


def measure(case, root, text, offset):
    rev = case["base"]
    gold = set(case["gold"])
    with closing(sqlite3.connect(":memory:")) as db:
        files = list(snapshot(root, rev))
        if not gold <= {p for p, _ in files}:
            return {"excluded": "missing original file"}
        build(db, rev, files)

        def run(m):
            if m == "bm25":
                q = _query(text)
                return [r[0] for r in db.execute(SQL, (q,))][:5] if q else []
            signal = None if m == "fused" else m
            return [hit["path"] for hit in locate(db, rev, text, signal=signal)]

        data = {"explicit": bool(PATH.search(text)), "files": len(files)}
        for method in METHODS[offset:] + METHODS[:offset]:
            hits = run(method)
            assert len(set(hits)) == len(hits) <= 5
            times = []
            for _ in range(5):
                start = time.perf_counter_ns()
                again = run(method)
                times.append((time.perf_counter_ns() - start) / 1000)
                assert again == hits
            tracemalloc.start()
            assert run(method) == hits
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            data[method] = dict(
                rank=next((i for i, p in enumerate(hits, 1) if p in gold), 0),
                us=round(statistics.median(times)),
                peak=peak,
                first=hits[:1],
            )
        return data


def report(rows):
    for explicit in (False, True):
        group = [r for r in rows if r.get("explicit") is explicit]
        print("path", explicit, len(group))
        for m in METHODS:

            def p95(field):
                return sorted(r[m][field] for r in group)[math.ceil(0.95 * len(group)) - 1]

            ranks = [r[m]["rank"] for r in group]
            diffs = [int(r[m]["rank"] == 1) - int(r["fused"]["rank"] == 1) for r in group]
            if ranks:
                print(
                    m,
                    ranks.count(1),
                    sum(bool(i) for i in ranks),
                    round(statistics.mean(1 / i if i else 0 for i in ranks), 3),
                    p95("us"),
                    max(r[m]["peak"] for r in group),
                    diffs.count(1),
                    diffs.count(-1),
                )
    for r in rows:
        if not r.get("excluded") and r["fused"]["rank"] == 1 and r["both"]["rank"] != 1:
            print("lost", r["repo"], r["issue"], r["both"]["first"], r["gold"])


def replay(root):
    rows = json.loads((HERE / "signals.json").read_text())
    for i, r in enumerate(rows):
        if r.get("excluded"):
            continue
        repo = root / r["repo"].split("/")[-1]
        if not repo.exists():
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--bare",
                    "--single-branch",
                    "https://github.com/" + r["repo"] + ".git",
                    repo,
                ],
                check=True,
            )
        if (
            subprocess.check_output(
                ["git", "-C", repo, "rev-parse", r["sha"] + "^"], text=True
            ).strip()
            != r["base"]
        ):
            raise ValueError("incorrect parent")
        raw = json.loads(
            subprocess.check_output(["gh", "api", f"repos/{r['repo']}/issues/{r['issue']}"])
        )
        text = (raw["title"] + "\n" + (raw["body"] or ""))[:16384].strip()
        if hashlib.sha256(text.encode()).hexdigest() != r["digest"]:
            raise ValueError(f"issue edited: {r['url']}")
        result = measure(r, repo, text, i % 5)
        for m in METHODS:
            assert result[m]["rank"] == r[m]["rank"], r["url"]
        r.update(result)
    report(rows)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        report(json.loads((HERE / "signals.json").read_text()))
    else:
        replay(Path(sys.argv[1]))

"""Cross-check optional signals on the original 680 tasks and prove baseline parity."""

import csv
import json
import sys
from contextlib import closing
from multiprocessing import Pool
from pathlib import Path
from sqlite3 import connect

from issue_search import PATH, locate
from workspace_search import build, snapshot

METHODS = ("fused", "symbols", "imports", "both")


def score(q):
    revision = q["sha"]
    text = q["body"]
    target = set(q["gold"])
    row = [q["issue"], int(bool(PATH.search(text.strip()[:16384])))]
    repo = Path(sys.argv[2]) / q["repo"].split("/")[-1]
    with closing(connect(":memory:")) as db:
        build(db, revision, snapshot(repo, revision))
        for method in METHODS:
            signal = None if method == "fused" else method
            hits = locate(db, revision, text, limit=10, signal=signal)
            row.append(next((i for i, h in enumerate(hits, 1) if h["path"] in target), 0))
    return row


def report(path):
    with Path(path).open() as f:
        rows = list(csv.DictReader(f))
    with Path("benchmarks/workspace/equal_budget.csv").open() as f:
        baseline = {r["issue"]: r for r in csv.DictReader(f)}
    assert len(rows) == len({r["issue"] for r in rows}) == len(baseline) == 680
    for r in rows:
        ref = baseline[r["issue"]]
        assert all(0 <= int(r[k]) <= 10 for k in METHODS)
        assert r["fused"] == ref["fused"] and r["explicit"] == ref["explicit"]
    for flag in ("0", "1", None):
        group = [r for r in rows if flag is None or r["explicit"] == flag]
        for m in METHODS:
            ranks = [int(r[m]) for r in group]
            pairs = [
                int(v == 1) - int(r["fused"] == "1") for r, v in zip(group, ranks, strict=True)
            ]
            print(
                flag,
                len(group),
                m,
                [sum(0 < v <= k for v in ranks) for k in (1, 5, 10)],
                pairs.count(1),
                pairs.count(-1),
                round(sum(1 / v if v else 0 for v in ranks) / len(group), 4),
            )


if __name__ == "__main__":
    if len(sys.argv) == 4:
        with Pool(4) as pool, Path(sys.argv[3]).open("w") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["issue", "explicit", *METHODS])
            for row in pool.imap(score, json.loads(Path(sys.argv[1]).read_text())):
                writer.writerow(row)
                f.flush()
    report(sys.argv[-1])

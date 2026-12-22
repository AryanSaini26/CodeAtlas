"""Score the same issue on a pre-change revision. Read Git blobs only."""

import csv
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from issue_search import PATH, rankings
from workspace_search import build, snapshot

METHODS = ("bm25", "fused", "mixed")
FIELDS = ["group", "issue", "revision", "explicit", *METHODS, *[m + "_size" for m in METHODS]]


def measure(q, mirrors):
    revision = q["sha"]
    root = mirrors / q["repo"].split("/")[-1]
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, revision, snapshot(root, revision))
        hits = rankings(db, revision, q["body"])
    assert hits["fused"][:5] == hits["mixed"][:5]
    row = dict(
        group=q["group"],
        issue=q["issue"],
        revision=revision,
        explicit=int(bool(PATH.search(q["body"].strip()[:16384]))),
    )
    for m in METHODS:
        paths = hits[m]
        assert len(paths) == len(set(paths)) <= 10
        row[m] = next((i for i, p in enumerate(paths, 1) if p in q["gold"]), 0)
        row[m + "_size"] = len(paths)
    return row


def verify(rows):
    with Path(__file__).with_name("comparison.csv").open() as f:
        expected = {r["issue"]: r for r in csv.DictReader(f)}
    assert len(rows) == len(expected) == len({r["issue"] for r in rows}) == 680
    for row in rows:
        prior = expected[row["issue"]]
        assert prior["group"] == row["group"] and prior["revision"] == row["revision"]
        for m in METHODS:
            rank = int(row[m])
            assert 0 <= rank <= int(row[m + "_size"]) <= 10
            ref = "body" if m == "bm25" else "fused"
            assert (rank if rank <= 5 else 0) == int(prior[ref]), (row, prior)
    for group in ("verified", "transfer"):
        for explicit in (None, 0, 1):
            sub = [
                r
                for r in rows
                if r["group"] == group and (explicit is None or int(r["explicit"]) == explicit)
            ]
            print(group, explicit, len(sub))
            for m in METHODS:
                ranks = [int(r[m]) for r in sub]
                print(
                    m,
                    [sum(0 < i <= k for i in ranks) for k in (1, 5, 10)],
                    "MRR@10",
                    round(sum(1 / i for i in ranks if i) / len(sub), 4),
                    "vs fused@10",
                    dict(Counter(bool(i) - bool(int(r["fused"])) for i, r in zip(ranks, sub))),
                )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with Path(sys.argv[1]).open() as f:
            verify(list(csv.DictReader(f)))
    else:
        from functools import partial
        from multiprocessing import Pool

        queries, mirrors, processes, out = sys.argv[1:]
        with Pool(int(processes)) as pool, Path(out).open("w") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            for row in pool.imap(
                partial(measure, mirrors=Path(mirrors)), json.loads(Path(queries).read_text())
            ):
                writer.writerow(row)
                f.flush()

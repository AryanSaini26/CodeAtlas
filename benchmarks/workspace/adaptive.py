"""Run with the same queries and git mirrors as context_eval.py."""

import csv
import json
import sys
from contextlib import closing
from multiprocessing import Pool
from pathlib import Path
from sqlite3 import connect

from context_eval import intersects, targets
from context_pack import encode, pack
from issue_search import rankings
from syntax_windows import adaptive
from workspace_search import build, snapshot


def evaluate(q):
    repo = Path(sys.argv[2]) / q["repo"].split("/")[-1]
    rev, query = q["sha"], q["body"]
    raw = dict(snapshot(repo, rev))
    with closing(connect(":memory:")) as db:
        build(db, rev, raw.items())
        hits = rankings(db, rev, query)
    paths = hits["fused"][:5]
    src = {p: v.decode(errors="replace") for p, v in raw.items()}
    inputs = [(p, src[p]) for p in paths]
    samples = [pack(query, inputs[:1], 8192), adaptive(query, inputs, 8192)]
    target, _, _ = targets(q["patch"], src)
    return [
        q["issue"],
        int(bool(target)),
        *[int(intersects(s, target)) for s in samples],
        len(encode(samples[1])),
    ]


def report(p):
    rows = list(csv.DictReader(Path(p).open()))
    assert len({r["issue"] for r in rows}) == len(rows)
    assert all(int(r["bytes"]) <= 8192 for r in rows)
    print(len(rows), "issues", sum(int(r["eligible"]) for r in rows), "eligible")
    for a, b in [("0", "1"), ("1", "0"), ("1", "1"), ("0", "0")]:
        print(a, b, sum(r["baseline"] == a and r["adaptive"] == b for r in rows))


if __name__ == "__main__":
    if len(sys.argv) == 4:
        with Pool(3) as pool, Path(sys.argv[-1]).open("w") as handle:
            out = csv.writer(handle, lineterminator="\n")
            out.writerow(["issue", "eligible", "baseline", "adaptive", "bytes"])
            for row in pool.imap(evaluate, json.loads(Path(sys.argv[1]).read_text())):
                out.writerow(row)
                handle.flush()
    report(sys.argv[-1])

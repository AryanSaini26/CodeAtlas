"""Compare a last-local-path shortcut and one literal ripgrep query at each base commit."""

import csv
import json
import sqlite3
import subprocess
import sys
from bisect import bisect
from collections import Counter
from contextlib import closing
from functools import partial
from multiprocessing import Pool
from pathlib import Path

from context_pack import terms
from issue_search import PATH, rankings, traceback_matches
from workspace_search import build, snapshot


def literal(db, text):
    # Count matching lines, breaking ties by path. Stream files, never check them out.
    term = next(iter(terms(text)), None)
    if not term:
        return []
    ends, paths = [], []
    data = bytearray()
    for name, body in db.execute("SELECT path,body FROM docs ORDER BY path"):
        paths.append(name)
        ends.append((ends[-1] if ends else 0) + body.count("\n") + 1)
        data.extend(body.encode())
        data.append(10)
    run = subprocess.run(
        ["rg", "--no-config", "--color=never", "-anFw", "--", term, "-"],
        input=data,
        capture_output=True,
    )
    if run.returncode not in (0, 1):
        raise RuntimeError(run.stderr)
    counts = Counter(
        paths[bisect(ends, int(line.split(b":", 1)[0]) - 1)]
        for line in run.stdout.split(b"\n")
        if line
    )
    return sorted(counts, key=lambda name: (-counts[name], name))[:10]


def measure(q, mirrors):
    text = q["body"].strip()[:16384]
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, q["sha"], snapshot(mirrors / q["repo"].split("/")[-1], q["sha"]))
        hits = rankings(db, q["sha"], text)
        last = list(
            dict.fromkeys(
                p for token in reversed(PATH.findall(text)) for p in traceback_matches(db, [token])
            )
        )[:10]
        hits.update(last=last, rg=literal(db, text))
    row = dict(
        issue=q["issue"],
        revision=q["sha"],
        explicit=int(bool(PATH.search(text))),
        local=int(bool(last)),
    )
    for name, paths in hits.items():
        row[name] = next((i for i, p in enumerate(paths, 1) if p in q["gold"]), 0)
    return row


if __name__ == "__main__":
    queries, mirrors, workers, out = sys.argv[1:]
    with Pool(int(workers)) as pool, Path(out).open("w") as stream:
        rows = pool.imap(
            partial(measure, mirrors=Path(mirrors)), json.loads(Path(queries).read_text())
        )
        writer = csv.DictWriter(
            stream,
            fieldnames="issue revision explicit local bm25 fused mixed last rg".split(),
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            stream.flush()

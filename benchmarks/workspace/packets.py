"""Replay the shipped JSON packet. No patch, future tree or label enters investigate()."""

import csv
import json
import sys
from functools import partial
from multiprocessing import Pool
from pathlib import Path

from context_eval import intersects, targets

from codeatlas.investigation.report import investigate
from codeatlas.investigation.workspace_search import snapshot

FIELDS = (
    "issue revision bytes top1 top5 local last_hit differs eligible visible test_hint caller_hint".split()
)


def evaluate(q, mirrors):
    repo = mirrors / q["repo"].split("/")[-1]
    rev = q["sha"]
    raw = investigate(repo, q["body"], ref=rev, budget=8192)
    packet = json.loads(raw)
    assert len(raw) <= 8192 and packet["commit"] == rev and not packet["shortened"]
    paths = [lead["path"] for lead in packet["leads"]]
    assert len(paths) == len(set(paths)) <= 5
    top = packet["leads"][0] if paths else {}
    sources = {p: data.decode(errors="replace") for p, data in snapshot(repo, rev)}
    for window in packet["excerpts"]:
        start = window["start"] - 1
        assert window["path"] in paths and start >= 0
        assert (
            sources[window["path"]].split("\n")[start : start + len(window["lines"])]
            == window["lines"]
        )
    lines, _, _ = targets(q["patch"], sources)
    return [
        q["issue"],
        rev,
        len(raw),
        int(bool(set(paths[:1]) & set(q["gold"]))),
        int(bool(set(paths) & set(q["gold"]))),
        int(bool(packet["last_local_path"])),
        int(packet["last_local_path"] in q["gold"]),
        int(packet["disagrees"]),
        int(bool(lines)),
        int(intersects(packet["excerpts"], lines)),
        int(bool(top.get("tests"))),
        int(bool(top.get("possible_callers"))),
    ]


if __name__ == "__main__":
    queries, mirrors, workers, destination = sys.argv[1:]
    with Pool(int(workers), maxtasksperchild=30) as pool, Path(destination).open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for row in pool.imap(
            partial(evaluate, mirrors=Path(mirrors)), json.loads(Path(queries).read_text())
        ):
            writer.writerow(row)
            f.flush()

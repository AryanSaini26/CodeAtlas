"""Replay issue-only rankings and score against old-side changed lines afterwards."""

import csv
import json
import re
import subprocess
import sys
from collections import Counter
from contextlib import closing
from multiprocessing import Pool
from pathlib import Path
from sqlite3 import connect
from time import perf_counter_ns

from context_pack import encode, pack, terms
from issue_search import rankings
from workspace_search import IDENT, build, snapshot

METHODS = ("rg", "definitions", "bm25", "fused")
CAP = 8192


def targets(diff, source):
    """Match whole old-side hunks. Do not guess when an offset is ambiguous."""
    locations = set()
    relocated = skipped = 0
    for section in re.split(r"(?m)^diff --git ", diff):
        name = re.search(r"(?m)^--- a/(.*)$", section)
        if not name or name[1] not in source:
            continue
        old = name[1]
        lines = [s.rstrip("\r") for s in source[old].split("\n")]
        for hunk in re.split(r"(?m)^@@ ", section)[1:]:
            header, _, body = hunk.partition("\n")
            match = re.match(r"-(\d+)(?:,(\d+))? \+", header)
            if not match:
                raise ValueError("invalid hunk header")
            offset = int(match[1]) - 1
            raw = [s for s in body.split("\n") if s.startswith((" ", "-"))]
            block = [s[1:].rstrip("\r") for s in raw]
            removed = [i for i, s in enumerate(raw) if s.startswith("-") and s[1:].strip()]
            if not removed:
                continue
            if len(block) != int(match[2] or 1):
                skipped += 1
                continue
            if lines[offset : offset + len(block)] != block:
                matches = [
                    i
                    for i, line in enumerate(lines)
                    if line == block[0] and lines[i : i + len(block)] == block
                ]
                if len(matches) != 1:
                    skipped += 1
                    continue
                offset = matches[0]
                relocated += 1
            locations.update((old, offset + i + 1) for i in removed)
    return locations, relocated, skipped


def controls(query, source):
    weights = terms(query)
    if not weights:
        return [], []
    # Stream the same committed blobs through a single rg process. Use NUL
    # separators between files, never shell out with issue text as a command.
    data = bytearray()
    offsets = []
    symbols = Counter()
    for path, body in source.items():
        names = set(IDENT.findall(body))
        score = sum(weights.get(n, 0) for n in names)
        if score:
            symbols[path] = score
        data.extend(body.encode())
        data.append(0)
        offsets.append((len(data), path))
    cmd = ["rg", "--no-config", "-a", "-F", "-w", "-o", "-b", "--no-filename"]
    for token in weights:
        cmd += ["-e", token]
    r = subprocess.run([*cmd, "-"], input=data, capture_output=True, timeout=30)
    if r.returncode not in (0, 1):
        raise RuntimeError(r.stderr[:500])
    counts = Counter()
    i = 0
    seen = set()
    for row in r.stdout.splitlines():
        offset, term = row.split(b":", 1)
        while int(offset) >= offsets[i][0]:
            i += 1
        path = offsets[i][1]
        if (path, term) not in seen:
            counts[path] += weights[term.decode()]
            seen.add((path, term))

    def top(scores):
        return sorted(scores, key=lambda p: (-scores[p], p))[:10]

    return top(counts), top(symbols)


def intersects(excerpts, target):
    return any(
        (r["path"], r["start"] + i) in target for r in excerpts for i in range(len(r["lines"]))
    )


def measure(q):
    revision, query = q["sha"], q["body"]
    repo = Path(sys.argv[2]) / q["repo"].split("/")[-1]
    raw = dict(snapshot(repo, revision))
    src = {k: v.decode(errors="replace") for k, v in raw.items()}
    with closing(connect(":memory:")) as db:
        build(db, revision, raw.items())
        ranks = rankings(db, revision, query)
    ranks["rg"], ranks["definitions"] = controls(query, src)
    packed, focused = {}, {}
    for method in METHODS:
        focused[method] = pack(query, [(p, src[p]) for p in ranks[method][:1]], CAP)
        start = perf_counter_ns()
        packed[method] = pack(query, [(p, src[p]) for p in ranks[method][:5]], CAP)
        if method == "fused":
            elapsed = (perf_counter_ns() - start) // 1000
    # Only now read patch information.
    target, moved, skipped = targets(q["patch"], src)
    row = dict(
        issue=q["issue"],
        eligible=int(bool(target)),
        pack_us=elapsed,
        relocated=moved,
        skipped=skipped,
    )
    for method in METHODS:
        row[method] = next((i for i, p in enumerate(ranks[method], 1) if p in q["gold"]), 0)
        row[method + "_focused"] = int(intersects(focused[method], target))
        row[method + "_line"] = int(intersects(packed[method], target))
        row[method + "_bytes"] = len(encode(packed[method]))
    row["full_bytes"] = sum(len(raw[p]) for p in ranks["fused"][:5])
    row["full_line"] = int(any(p in ranks["fused"][:5] for p, _ in target))
    return row


def report(path):
    with Path(path).open() as handle:
        rows = list(csv.DictReader(handle))
    with Path(__file__).with_name("equal_budget.csv").open() as handle:
        ref = {r["issue"]: r for r in csv.DictReader(handle)}
    assert len(rows) == len(ref) == len({r["issue"] for r in rows}) == 680
    for r in rows:
        assert all(ref[r["issue"]][m] == r[m] for m in ("fused", "bm25"))
        assert all(0 < int(r[m + "_bytes"]) <= CAP for m in METHODS)
        assert (
            max(int(r["fused_focused"]), int(r["fused_line"]))
            <= int(r["full_line"])
            <= int(r["eligible"])
        )
    print("eligible", sum(int(r["eligible"]) for r in rows))
    for m in METHODS:
        print(
            m,
            [sum(0 < int(r[m]) <= k for r in rows) for k in (1, 5, 10)],
            "focused",
            sum(int(r[m + "_focused"]) for r in rows),
            "line",
            sum(int(r[m + "_line"]) for r in rows),
        )
    for key in ("full_line", "full_bytes", "fused_bytes", "pack_us"):
        values = sorted(int(r[key]) for r in rows)
        print(key, "sum", sum(values), "p50", values[339], "p95", values[645])


if __name__ == "__main__":
    if len(sys.argv) == 4:
        with Pool(3) as pool, Path(sys.argv[3]).open("w") as handle:
            writer = None
            for row in pool.imap(measure, json.loads(Path(sys.argv[1]).read_text())):
                if writer is None:
                    writer = csv.DictWriter(handle, fieldnames=list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                handle.flush()
    report(sys.argv[-1])

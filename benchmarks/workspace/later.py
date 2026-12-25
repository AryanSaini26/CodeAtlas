"""Replay frozen issue titles. Use PYTHONPATH=src:tools and an MCP-enabled checkout."""

import csv
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns

from context_eval import targets
from paths import literal

from codeatlas.investigation.context_pack import encode
from codeatlas.investigation.issue_search import PATH, rankings, traceback_matches
from codeatlas.investigation.report import investigate
from codeatlas.investigation.syntax_windows import adaptive
from codeatlas.investigation.workspace_search import build, snapshot
from codeatlas.mcp_profiles import select_leads

CAP = 8192
METHODS = ("literal", "last", "bm25", "full", "lean")
HERE = Path(__file__).parent


def retrieve(method, root, revision, title):
    if method in ("full", "lean"):
        raw = investigate(root, title, ref=revision, budget=CAP)
        packet = json.loads(raw)
        assert packet["commit"] == revision
        if method == "lean":
            return select_leads(root, packet, CAP)
        return raw
    issue = title.strip().replace("\\", "/")
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, revision, snapshot(root, revision))
        if method == "literal":
            paths = literal(db, issue)
        elif method == "last":
            paths = list(
                dict.fromkeys(
                    path
                    for token in reversed(PATH.findall(issue))
                    for path in traceback_matches(db, [token])
                )
            )
        elif method == "bm25":
            paths = rankings(db, revision, issue)["bm25"]
        else:
            raise ValueError(method)
        candidates = [
            (path, db.execute("SELECT body FROM docs WHERE path=?", (path,)).fetchone()[0])
            for path in paths[:5]
        ]
        # Preserve every ranked path even if the first excerpt fills the cap.
        packet = {"leads": [{"path": p} for p, _ in candidates], "excerpts": []}
        available = CAP - len(encode(packet)) + len(encode([]))
        packet["excerpts"] = adaptive(issue, candidates, available)
        return encode(packet)


def first_visible(windows, source, lines):
    ordinal = first = 0
    for window in windows:
        if "lines" not in window:
            continue
        path = window["path"]
        start = window["start"]
        offset = start - 1
        assert offset >= 0
        assert source[path].split("\n")[offset : offset + len(window["lines"])] == window["lines"]
        for i in range(len(window["lines"])):
            ordinal += 1
            if not first and (path, start + i) in lines:
                first = ordinal
    return first


def measure(case, title, mirrors, index):
    path = mirrors / case["repo"].split("/")[1]
    rev, merge = case["parent"], case["merge"]
    assert hashlib.sha256(title.encode()).hexdigest() == case["title_sha256"]
    assert all(re.fullmatch("[0-9a-f]{40}", h) for h in (rev, merge))
    results = {}
    # Rotate order so the first filesystem read is shared across methods.
    shift = index % len(METHODS)
    for method in METHODS[shift:] + METHODS[:shift]:
        prior = None
        times = []
        for attempt in range(2):
            start = perf_counter_ns()
            raw = retrieve(method, path, rev, title)
            times.append((perf_counter_ns() - start) // 1000)
            if attempt:
                assert raw == prior
            prior = raw
        assert len(raw) <= CAP
        packet = json.loads(raw)
        leads = packet["leads"]
        windows = leads if method == "lean" else packet["excerpts"]
        results[method] = (len(raw), [lead["path"] for lead in leads], windows, times)

    # Only after every method has returned are patch targets read.
    source = {p: b.decode(errors="replace") for p, b in snapshot(path, rev)}

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=path)

    assert git("rev-parse", merge + "^1").decode().strip() == rev
    diff = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--diff-filter=MDT"]
    files = set(git(*diff, "--name-only", "-z", rev, merge).decode().split("\0")) & source.keys()
    patch = git(*diff, "--unified=0", rev, merge, "--", "*.py").decode(errors="replace")
    lines, shifted, skipped = targets(patch, source)
    assert not shifted and not skipped
    for method in METHODS:
        size, paths, windows, times = results[method]
        assert len(paths) <= (2 if method == "lean" else 5)
        rank = next((i for i, p in enumerate(paths, 1) if p in files), 0)
        yield [
            case["repo"],
            case["issue"],
            method,
            len(files),
            len(lines),
            size,
            len(paths),
            rank,
            first_visible(windows, source, lines),
            *times,
        ]


if __name__ == "__main__":
    query_file, mirrors, output = map(Path, sys.argv[1:])
    titles = json.loads(query_file.read_text())
    with (HERE / "later.csv").open() as stream, output.open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            "repo issue method eligible_files old_lines bytes leads rank first_line initial_us repeat_us".split()
        )
        for i, case in enumerate(csv.DictReader(stream)):
            issue = case["repo"] + "#" + case["issue"]
            writer.writerows(measure(case, titles[issue], mirrors, i))
            out.flush()

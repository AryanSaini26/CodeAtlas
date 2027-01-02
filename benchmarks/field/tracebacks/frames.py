"""Evaluate issue text from local JSONL. Never import the target project or publish report text."""

import csv
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from codeatlas.investigation.context_pack import retrieve
from codeatlas.investigation.issue_search import locate
from codeatlas.investigation.report import investigate
from codeatlas.investigation.workspace_search import build, snapshot


def cases(project, data):
    rule = re.compile(
        r"""File ["']([^"'\n]+?/""" + project + r"""/[^"'\n]+?\.py)["'], line (\d+)"""
    )
    count = 0
    for issue, title, body in data:
        matches = rule.findall(body.replace("\\", "/"))
        if matches:
            file, n = matches[-1]
            path = project + "/" + file.rsplit("/" + project + "/", 1)[1]
            yield issue, (title + "\n" + body).strip()[:16384], path, int(n), len(matches)
            count += 1
            if count == 12:
                break


def includes(rows, target, n):
    return any(
        row["path"] == target and row["start"] <= n < row["start"] + len(row["lines"])
        for row in rows
    )


def evaluate(project, data):
    root = Path(project)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    db = sqlite3.connect(":memory:")
    files = dict(snapshot(root, sha))
    build(db, sha, files.items())
    for num, issue, path, n, frames in cases(project, data):
        target = next((s for s in (path, "src/" + path) if s in files), None)
        valid = target is not None and 1 <= n <= len(files[target].splitlines())
        hits = locate(db, sha, issue, limit=1)
        top = bool(hits and hits[0]["path"] == target)
        small = retrieve(db, sha, issue, hits, 256)
        result = json.loads(investigate(root, issue, budget=8192))
        lead = result["leads"][0]["path"] if result["leads"] else None
        yield [
            project,
            sha,
            num,
            frames,
            int(valid),
            int(top),
            int(valid and includes(small, target, n)),
            int(bool(target and lead == target)),
            int(valid and includes(result["excerpts"], target, n)),
        ]
    db.close()


if __name__ == "__main__":
    with open(sys.argv[1], "w", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            "project revision issue frames range_ok api_first api_256_line cli_first cli_8192_line".split()
        )
        for name in ("textual", "beets", "streamlink"):
            rows = list(
                evaluate(
                    name, [json.loads(s) for s in Path(name + ".jsonl").read_text().splitlines()]
                )
            )
            writer.writerows(rows)
            output.flush()
            print(name, len(rows), [sum(col) for col in list(zip(*rows))[4:]], flush=True)

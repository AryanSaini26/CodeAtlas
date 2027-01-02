"""Post-hoc study of the backslash-path subset. Uses only Git objects and issue text."""

import csv
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from frames import includes
from replay import HERE, REPOS, fetch

from codeatlas.investigation.context_pack import retrieve
from codeatlas.investigation.issue_search import locate
from codeatlas.investigation.workspace_search import build, snapshot


def report(project, number):
    if "--local" not in sys.argv:
        return fetch(REPOS[project], number)
    for line in Path(project + ".jsonl").read_text().splitlines():
        data = json.loads(line)
        if int(data[0]) == number:
            return data
    raise ValueError(number)


def score(row):
    issue, pr, before, after = row
    project = "textual" if issue == "5797" else "streamlink"
    if not before:
        return [project, issue, "", "", "", "", "", "", "", "", ""]
    _, title, body = report(project, int(issue))
    pattern = r"""File ["']([^"'\n]+?/""" + project + r"""/[^"'\n]+?\.py)["'], line (\d+)"""
    frames = re.findall(pattern, body.replace("\\", "/"))
    query = (title + "\n" + body).strip()[:16384]
    root = Path(project)
    with closing(sqlite3.connect(":memory:")) as db:
        files = dict(snapshot(root, before, tests=True))
        build(db, before, files.items())
        hits = locate(db, before, query, limit=5)
        paths = [h["path"] for h in hits]
        small = retrieve(db, before, query, hits[:1], 256)
    # The merged change is only consulted after the top five have been chosen.
    changed = set(
        subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", before, after, "--", "*.py"],
            cwd=root,
            text=True,
        ).splitlines()
    )

    def frame(match):
        path, line = match
        rel = project + "/" + path.rsplit("/" + project + "/", 1)[1]
        return next((p for p in (rel, "src/" + rel) if p in files), ""), int(line)

    first, last = frame(frames[0]), frame(frames[-1])
    rank = next((i for i, p in enumerate(paths, 1) if p in changed), "")
    return [
        project,
        issue,
        pr,
        first[0],
        last[0],
        paths[0] if paths else "",
        int(includes(small, *first)),
        int(includes(small, *last)),
        len(changed),
        len(changed.intersection(files)),
        rank,
    ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "project issue pr first_frame last_frame top_file first_line last_line "
        "changed_py existing_py first_changed_rank_at_5".split()
    )
    with (HERE / "windows.csv").open() as source:
        rows = csv.reader(source)
        next(rows)
        for row in rows:
            writer.writerow(score(row))

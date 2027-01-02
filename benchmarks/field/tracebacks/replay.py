"""Replay the public case list from a scratch directory. No issue bodies leave memory."""

import argparse
import csv
import io
import json
import subprocess
import urllib.request
from pathlib import Path

import frames

REPOS = {
    "textual": "Textualize/textual",
    "beets": "beetbox/beets",
    "streamlink": "streamlink/streamlink",
}
HERE = Path(__file__).resolve().parent


def checkout(project, rev):
    if not Path(project).exists():
        subprocess.run(["git", "init", "-q", project], check=True)
        url = "https://github.com/" + REPOS[project] + ".git"
        subprocess.run(["git", "-C", project, "fetch", "-q", "--depth=1", url, rev], check=True)
        subprocess.run(["git", "-C", project, "checkout", "-q", "--detach", rev], check=True)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip()
    if actual != rev:
        raise ValueError("Use an empty directory or the pinned checkout for " + project)


def fetch(repo, n):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues/{int(n)}",
        headers={"User-Agent": "stratum-public-frame-replay"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        row = json.load(response)
    return int(n), row["title"], (row["body"] or "")[:16384]


def run(version):
    with (HERE / (version + ".csv")).open() as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(reader.fieldnames)
    for project, repo in REPOS.items():
        selected = [r for r in rows if r["project"] == project]
        checkout(project, selected[0]["revision"])
        data = [fetch(repo, r["issue"]) for r in selected]
        writer.writerows(frames.evaluate(project, data))
    expected = (HERE / (version + ".csv")).read_text()
    if output.getvalue() != expected:
        raise SystemExit(
            "The replay differs. Check for edited issue text or an incorrect source revision."
        )
    print(f"Matched {len(rows)} {version} rows.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=["parent", "current"])
    run(parser.parse_args().version)

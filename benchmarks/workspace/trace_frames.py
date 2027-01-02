"""Score synthetic one-frame reports against committed Python files without importing them."""

import argparse
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from codeatlas.investigation.context_pack import encode, retrieve
from codeatlas.investigation.issue_search import locate
from codeatlas.investigation.workspace_search import build, snapshot
from codeatlas.search.source import package_source


def replay(repo: Path) -> None:
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    samples = [(p, b) for p, b in snapshot(repo, sha) if package_source(p) and b]
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, sha, samples)
        for platform in ("windows", "posix"):
            cases = top = classic = adaptive = 0
            for path, data in samples:
                lines = data.decode(errors="replace").splitlines()
                eligible = [
                    n
                    for n, line in enumerate(lines, 1)
                    if line.strip() and len(line.encode()) < 120
                ]
                if len(eligible) < 20:
                    continue
                cases += 1
                n = eligible[len(eligible) // 2]
                filename = "/tmp/CI Jobs/checkout/" + path
                if platform == "windows":
                    filename = ("C:/CI Jobs/checkout/" + path).replace("/", "\\")
                issue = f'File "{filename}", line {n}'
                hits = locate(db, sha, issue)
                if not hits or hits[0]["path"] != path:
                    continue
                top += 1
                for mode in (False, True):
                    rows = retrieve(db, sha, issue, hits[:1], 256, adaptive_mode=mode)
                    if len(encode(rows)) > 256:
                        raise RuntimeError("Oversized excerpt")
                    for row in rows:
                        i = n - row["start"]
                        if 0 <= i < len(row["lines"]) and row["lines"][i] == lines[n - 1]:
                            classic += not mode
                            adaptive += mode
                            break
            print(sha, platform, f"{cases=} {top=} {classic=} {adaptive=}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repositories", type=Path, nargs="+")
    for repo in parser.parse_args().repositories:
        replay(repo)

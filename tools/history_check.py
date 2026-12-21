"""Score Stratum on a local Git history. Only revision metadata and Python blobs are read."""

import argparse
import io
import json
import os
import subprocess
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from codeatlas.search.source import package_source, rank_source

PINS = {
    "python-poetry/poetry": "2ff8206a5117bd6cc945eb024426497224580d87",
    "celery/celery": "372ea194d3d616c7ab84e8e083000592f765c5ce",
    "encode/django-rest-framework": "b905818fc23a9fa3d4d8ddce77d424fd24b8d87a",
}


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, timeout=120)


def snapshot(root, parent):
    packed = git(root, "archive", "--format=tar", parent, "--", "*.py")
    with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
        for item in archive:
            if item.isfile() and package_source(item.name) and item.size <= 2_000_000:
                with archive.extractfile(item) as f:
                    yield item.name, f.read()


def rank(paths, truth):
    return next((i for i, path in enumerate(paths, 1) if path in truth), 0)


def score(root, parent, head, title):
    changed = git(root, "diff", "--name-only", "--no-renames", "--diff-filter=MDT",
                  "-z", parent, head, "--").decode(errors="replace").split("\0")
    truth = {p for p in changed if package_source(p)}
    if not truth:
        return None
    sources = list(snapshot(root, parent))
    eligible = {path for path, _ in sources}
    # The baseline and query see only the parent and its history.
    recent = git(root, "log", "-20", "--no-merges", "--name-only", "-z", "--format=",
                 parent, "--", "*.py").decode(errors="replace").split("\0")
    counts = Counter(p for p in recent if p in eligible)
    baseline = sorted(counts, key=lambda p: (-counts[p], p))[:5]
    ranked = rank_source(sources, title)
    return dict(parent=parent, commit=head, files=len(eligible), targets=len(truth),
                stratum=rank(ranked, truth), recent=rank(baseline, truth))


def history(root, ref, limit):
    sha = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    log = git(root, "log", "--no-merges", "-250", "--format=%P %H %s", sha)
    rows = []
    checked = 0
    for entry in log.decode(errors="replace").splitlines():
        parts = entry.split(" ", 2)
        if len(parts) != 3 or not parts[0]:
            continue
        checked += 1
        row = score(root, *parts)
        if row is not None:
            rows.append(row)
        if len(rows) >= limit:
            break
    return dict(revision=sha, inspected=checked, eligible=len(rows),
                top1=sum(r["stratum"] == 1 for r in rows),
                top5=sum(bool(r["stratum"]) for r in rows),
                recent5=sum(bool(r["recent"]) for r in rows), rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--limit", type=int, choices=range(1, 101), default=20)
    parser.add_argument("--public", action="store_true", help="Fetch pinned public histories")
    parser.add_argument("--pr", action="store_true", help="Use BASE and TITLE from the environment")
    args = parser.parse_args()
    if args.pr:
        base = git(args.repo, "rev-parse", "--verify", "--end-of-options",
                   os.environ["BASE"] + "^{commit}").decode().strip()
        head = git(args.repo, "rev-parse", "HEAD").decode().strip()
        row = score(args.repo, base, head, os.environ["TITLE"])
        print(json.dumps(row or {"eligible": False}))
    elif args.public:
        results = {}
        for name, pin in PINS.items():
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                git(root, "init", "-q")
                subprocess.run(["git", "fetch", "-q", "--no-tags", "--depth=400",
                                f"https://github.com/{name}.git", pin],
                               cwd=root, timeout=300, check=True)
                report = history(root, pin, args.limit)
                if report["eligible"] != args.limit:
                    raise ValueError(f"Insufficient eligible commits for {name}")
                results[name] = report
                print("HISTORY", name, {k: v for k, v in report.items() if k != "rows"}, flush=True)
        Path("history.json").write_text(json.dumps(results, indent=2) + "\n")
    else:
        print(json.dumps(history(args.repo, "HEAD", args.limit), indent=2))


if __name__ == "__main__":
    main()

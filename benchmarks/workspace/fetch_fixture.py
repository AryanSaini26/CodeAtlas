"""Retry a rate-limited benchmark download without changing the pinned input."""

import subprocess
import sys
import time


def fetch_fixture(directory: str, repo: str, sha: str) -> None:
    args = ["git", "fetch", "-q", "--depth=1", "--no-tags", f"https://github.com/{repo}.git", sha]
    delays = (30, 90)
    for attempt in range(len(delays) + 1):
        result = subprocess.run(args, cwd=directory, stderr=subprocess.PIPE, text=True, timeout=600)
        if not result.returncode:
            return
        print(result.stderr, file=sys.stderr)
        if "error: 429" not in result.stderr or attempt == len(delays):
            result.check_returncode()
        print(f"Rate limited fetching {repo}. Waiting {delays[attempt]} seconds.", file=sys.stderr)
        time.sleep(delays[attempt])

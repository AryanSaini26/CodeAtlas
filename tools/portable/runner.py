"""Entry point shared by the downloadable zipapp and dependency-free wheel."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from .investigation import command
from .investigation.replay import replay, summary
from .investigation.report import investigate

REPORT = "refund_total ignores delivery for returned items\nValueError at shop/checkout.py:4"
ORIGINAL = """def refund_total(items, delivery):
    subtotal = sum(items)
    return subtotal
"""


def demo(root: Path) -> None:
    """Create two synthetic local revisions. Never execute the example source."""

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    git("init", "-q", "--template=")
    git("config", "user.name", "Stratum Demo")
    git("config", "user.email", "demo@example.invalid")
    shop = root / "shop"
    shop.mkdir()
    (shop / "__init__.py").touch()
    (shop / "checkout.py").write_text(
        "def check(actual, expected):\n    if actual == expected:\n"
        "        return\n    raise ValueError('missing fee')\n"
    )
    for message, extra in [("Original", ""), ("Include delivery", " + delivery")]:
        (shop / "returns.py").write_text(ORIGINAL.rstrip() + extra + "\n")
        git("add", ".")
        git("commit", "-qm", message)
    packet = json.loads(investigate(root, REPORT, ref="HEAD^", limit=2))
    print("STRATUM   /   Local Python investigation")
    print("\nExample   A refund is missing the $5 delivery fee.")
    print("          Synthetic fixture  ·  2 local Git revisions")
    print("\nTrace     " + packet["last_local_path"])
    for rank, lead in enumerate(packet["leads"], 1):
        print(f"Lead {rank}    {lead['path']}:{lead['line']}  {lead['symbol']}()")
    result = replay(root, REPORT, "HEAD", limit=2, budget=8192)
    print("\nReplay    " + summary(result))
    diff = subprocess.check_output(
        ["git", "diff", "--no-color", "--no-ext-diff", "HEAD^", "HEAD"], cwd=root, text=True
    )
    print("\nPatch     " + git_changed_path(diff))
    for line in diff.splitlines():
        if line.startswith(("- ", "+ ")):
            print("          " + line)


def git_changed_path(diff: str) -> str:
    return next(line[6:] for line in diff.splitlines() if line.startswith("+++ b/"))


def main() -> None:
    if sys.argv[1:] == ["--version"]:
        from . import __version__

        print("stratum-trace", __version__)
        return
    if sys.argv[1:] == ["--demo"]:
        # A caller may be inside a Git hook. Never inherit its repository or index.
        inherited = {k: v for k, v in os.environ.items() if k.startswith("GIT_")}
        try:
            for key in inherited:
                del os.environ[key]
            os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            with tempfile.TemporaryDirectory(prefix="stratum-") as folder:
                demo(Path(folder))
        except (OSError, subprocess.CalledProcessError, sqlite3.Error) as exc:
            sys.exit(f"Demo failed. Check Git, SQLite FTS5 and temporary storage: {exc}")
        finally:
            os.environ.pop("GIT_CONFIG_NOSYSTEM", None)
            os.environ.pop("GIT_CONFIG_GLOBAL", None)
            os.environ.update(inherited)
        return
    command.main(prog="stratum-trace", portable=True)

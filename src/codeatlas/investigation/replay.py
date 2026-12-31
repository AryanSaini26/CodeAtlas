"""Score a finished investigation against one later fix. Return counts only."""

import json
import subprocess
from pathlib import Path
from typing import Any

from .context_pack import encode
from .report import investigate
from .workspace_search import snapshot


def replay(
    root: Path,
    issue: str,
    fix: str,
    *,
    budget: int = 8192,
    limit: int = 5,
    definitions: bool = False,
    use_test_calls: bool = True,
    keep_test_lead: bool = False,
) -> bytes:
    """Resolve one parent, freeze exactly the usual result, then read the change."""

    def git(*args: str) -> bytes:
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True)
        if proc.returncode:
            raise ValueError("Use a local fix commit with its parent available.")
        return proc.stdout

    commit = git("rev-parse", "--verify", "--end-of-options", fix + "^{commit}").decode().strip()
    history = git("rev-list", "--parents", "-n", "1", commit).decode().split()
    if len(history) != 2:
        raise ValueError("Choose a single-parent fix. Fetch more history for a shallow clone.")
    base = history[1]
    packet = json.loads(
        investigate(
            root,
            issue,
            ref=base,
            budget=budget,
            limit=limit,
            definitions=definitions,
            use_test_calls=use_test_calls,
            keep_test_lead=keep_test_lead,
        )
    )
    # Inspect the fix only after the ordinary packet is complete. No future
    # filenames, commit messages, patch text or test changes enter retrieval.
    changed = set(
        git(
            "diff",
            "--no-ext-diff",
            "--no-renames",
            "--name-only",
            "-z",
            "--diff-filter=MDT",
            base,
            commit,
            "--",
        ).split(b"\0")
    )
    eligible = {path for path, _ in snapshot(root, base) if path.encode() in changed}
    leads = packet["leads"]
    rank = next((i for i, row in enumerate(leads, 1) if row["path"] in eligible), None)
    last = packet["last_local_path"]
    return encode(
        {
            "schema": 1,
            "eligible_files": len(eligible),
            "returned": len(leads),
            "first_hit_rank": rank,
            "last_path_hit": last in eligible if last and eligible else None,
            "disagrees": packet["disagrees"],
            "shortened": packet["shortened"],
        }
    )


def summary(raw: bytes) -> str:
    data: dict[str, Any] = json.loads(raw)
    if not data["eligible_files"]:
        return "Unscored · No existing indexed package file changed."
    rank = data["first_hit_rank"]
    outcome = (
        f"First changed file at rank {rank}" if rank else "No changed file in the returned leads"
    )
    shortcut = {None: "unavailable", True: "hit", False: "miss"}[data["last_path_hit"]]
    return f"{outcome} · {data['returned']} leads · last local path {shortcut}"

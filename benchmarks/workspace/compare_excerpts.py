"""Check the paired denominators and measure how concentrated the gains are."""

import csv
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent


def read(name):
    with (HERE / name).open(encoding="utf8", newline="") as source:
        return list(csv.DictReader(source))


def unique(rows):
    indexed = {r["issue"]: r for r in rows}
    if len(indexed) != len(rows) or not indexed or "" in indexed:
        raise ValueError("Expected nonempty, unique issue IDs")
    return indexed


def compare(candidate, reference):
    base, trial = unique(reference), unique(candidate)
    if base.keys() != trial.keys():
        raise ValueError("Issue populations differ")
    by_repo = defaultdict(Counter)
    total = Counter()
    for issue, row in trial.items():
        old = base[issue]
        eligible, before, after = (row[k] for k in ("eligible", "baseline", "adaptive"))
        if (eligible, before) != (old["eligible"], old["fused_focused"]):
            raise ValueError(f"Changed eligibility or baseline for {issue}")
        if {eligible, before, after} - {"0", "1"} or not 0 < int(row["bytes"]) <= 8192:
            raise ValueError(f"Invalid flag or byte budget for {issue}")
        if eligible == "0" and (before, after) != ("0", "0"):
            raise ValueError(f"Hit on an unscorable issue: {issue}")
        repo, _, number = issue.rpartition("-")
        if not repo or not number.isdecimal():
            raise ValueError(f"Invalid issue ID: {issue}")
        outcome = (
            "unscored"
            if eligible == "0"
            else {"00": "miss", "01": "gain", "10": "loss", "11": "both"}[before + after]
        )
        by_repo[repo][outcome] += 1
        total[outcome] += 1
    return total, by_repo


if __name__ == "__main__":
    all_rows, projects = compare(read("adaptive.csv"), read("context.csv"))
    print("repo,eligible,gains,losses,net_after_excluding_repo")
    for repo, counts in sorted(projects.items()):
        remaining = all_rows - counts
        print(
            repo,
            counts.total() - counts["unscored"],
            counts["gain"],
            counts["loss"],
            remaining["gain"] - remaining["loss"],
            sep=",",
        )

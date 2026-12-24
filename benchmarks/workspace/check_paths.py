"""Check identity, alignment, rank bounds and the paired last-path comparison."""

import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def load(name):
    with (HERE / name).open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({row["issue"] for row in rows}) == 680
    return {row["issue"]: row for row in rows}


def report(rows):
    prior = load("equal_budget.csv")
    assert prior.keys() == rows.keys()
    for key, row in rows.items():
        assert all(
            row[f] == prior[key][f] for f in ("revision", "explicit", "bm25", "fused", "mixed")
        )
        assert 0 <= int(row["local"]) <= int(row["explicit"]) <= 1
        assert all(0 <= int(row[m]) <= 10 for m in ("last", "rg", "bm25", "fused"))
        assert row["local"] == "1" or row["last"] == "0"
    for label, subset in [
        ("all", list(rows.values())),
        ("no path", [r for r in rows.values() if r["explicit"] == "0"]),
        ("local", [r for r in rows.values() if r["local"] == "1"]),
    ]:
        print(label, len(subset))
        for m in ("last", "rg", "bm25", "fused"):
            print(m, [sum(0 < int(r[m]) <= k for r in subset) for k in (1, 3, 5, 10)])
        print("last@1, fused@1", Counter((r["last"] == "1", r["fused"] == "1") for r in subset))


if __name__ == "__main__":
    report(load("paths.csv"))

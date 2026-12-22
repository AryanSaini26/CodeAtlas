"""Replay coverage from first-relevant ranks. A zero means outside the top five."""

import csv
import json
from pathlib import Path


def coverage(rows):
    primary = sum(int(r["fused"]) > 0 for r in rows)
    rescued = [r["issue"] for r in rows if int(r["fused"]) == 0 < int(r["body"])]
    return dict(issues=len(rows), primary=primary, expanded=primary+len(rescued),
                still_missing=len(rows)-primary-len(rescued), recovered=rescued)


def main():
    with Path(__file__).with_name("comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len({r["issue"] for r in rows}) or not all(
        0 <= int(r[key]) <= 5 for r in rows for key in ("body", "fused")
    ):
        raise ValueError("Invalid ranks or duplicate issue")
    print(json.dumps({k: coverage([r for r in rows if r["group"] == k])
                      for k in sorted({r["group"] for r in rows})}, indent=2))


if __name__ == "__main__":
    main()

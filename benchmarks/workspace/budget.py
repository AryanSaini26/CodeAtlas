"""Compare file coverage at fixed inspection budgets on paired historical ranks."""

import argparse
import csv
import json
from pathlib import Path


def report(rows, limit):
    if not 1 <= limit <= 5:
        raise ValueError("Expected a budget between one and five files")
    cases = {}
    for row in rows:
        issue = row["issue"].strip()
        if not issue or issue in cases:
            raise ValueError("Expected a unique issue for each pair")
        pair = int(row["lexical"]), int(row["fused"])
        if not all(0 <= rank <= 5 for rank in pair):
            raise ValueError("Expected top-five ranks or zero for a miss")
        cases[issue] = pair
    if not cases:
        raise ValueError("No paired observations")
    left, right = (
        {key for key, pair in cases.items() if 0 < pair[i] <= limit} for i in (0, 1)
    )
    return dict(
        budget=limit,
        issues=len(cases),
        lexical=len(left),
        fused=len(right),
        gained=sorted(right - left),
        lost=sorted(left - right),
        both=len(left & right),
        neither=len(cases.keys() - (left | right)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, choices=range(1, 6), default=1)
    parser.add_argument(
        "--group", choices=["verified", "transfer", "all"], default="all"
    )
    parser.add_argument("--fail-on-loss", action="store_true")
    args = parser.parse_args()
    with Path(__file__).with_name("comparison.csv").open(encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if args.group in ("all", r["group"])]
    result = report(rows, args.files)
    print(json.dumps(result, indent=2))
    if args.fail_on_loss and result["lost"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

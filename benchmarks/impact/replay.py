"""Reuse the frozen six-case harness. Add one strategy and rotate five times."""

import argparse
import json
from pathlib import Path

from benchmarks.early_batch import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "projects", type=Path, help="Same three trusted local Git clones as the original replay"
    )
    parser.add_argument("output", type=Path, help="New directory outside all checkouts")
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True)
    methods = (*replay.METHODS, "impact")
    replay.METHODS = methods
    records = []
    for case in replay.CASES:
        result = replay.replay(root, args.projects.resolve(), case, len(methods))
        old = result["methods"]["greedy"]
        impact = result["methods"]["impact"]
        assert impact["request"][: len(old["request"])] == old["request"]
        records.append(result)
    data = dict(budgets_ms=replay.BUDGETS_MS, selector_limit=replay.LIMIT, cases=records)
    (root / "results.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Counterfactual membership at adjacent budgets, without claiming elapsed times."""

import json
import sys
from pathlib import Path

from codeatlas.coverage_plan import manifest, plan


def score(root, case, budget, ranking):
    out = root / case["case"]
    result = plan(
        out / "repo", case["base"], case["head"], out / "base.json", budget, ranking=ranking
    )
    request = manifest(result)
    if budget == 3:
        assert (
            request["changed_tests"] + request["selectors"] == case["methods"][ranking]["request"]
        )
    full = case["methods"]["normal"]["found"]
    included = [
        node
        for node in full
        if node.partition("::")[0] in request["changed_tests"] or node in request["selectors"]
    ]
    return dict(
        case=case["case"], extra=len(request["selectors"]), found=len(included), total=len(full)
    )


def main():
    root = Path(sys.argv[1])
    data = json.loads((root / "results.json").read_bytes())
    for budget in (1, 3, 5, 10):
        for rank in ("greedy", "individual", "impact"):
            results = [score(root, case, budget, rank) for case in data["cases"]]
            print(
                budget,
                rank,
                "added",
                sum(r["extra"] for r in results),
                "found",
                sum(r["found"] for r in results),
                "per case",
                [r["found"] for r in results],
            )


if __name__ == "__main__":
    main()

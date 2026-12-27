"""Print comparable per-case medians and aggregate deadline counts from a replay."""

import json
import sys
from pathlib import Path
from statistics import median


def summarize(directory):
    data = json.loads((directory / "results.json").read_bytes())
    cases = data["cases"]
    print("Median milliseconds to first new failure, with no detection shown as a dash")
    names = list(cases[0]["methods"])
    print("case", *names, "plain_base", "covered_base")
    for case in cases:
        first = []
        for name in names:
            times = [run["first_ms"] for run in case["methods"][name]["runs"]]
            first.append("-" if times[0] is None else round(median(times), 1))
        print(case["case"], *first, case["plain"]["ms"], case["prior"]["ms"])
    print("method", "selected", "new_failures", "cases", *data["budgets_ms"], "plan_ms", "total_ms")
    for name in names:
        rows = [case["methods"][name] for case in cases]
        selected = sum(row["runs"][0]["tests"] for row in rows)
        found = sum(len(row["found"]) for row in rows)
        detected = sum(bool(row["found"]) for row in rows)
        timely = [
            sum(run["by_budget"][i] for row in rows for run in row["runs"])
            for i in range(len(data["budgets_ms"]))
        ]
        costs = [
            round(sum(median(run[field] for run in row["runs"]) for row in rows), 1)
            for field in ("plan_ms", "ms")
        ]
        print(name, selected, found, detected, *timely, *costs)
    print(
        "Base ms without and with coverage",
        *(round(sum(case[key]["ms"] for case in cases), 1) for key in ("plain", "prior")),
    )
    if (directory / "verified.json").exists():
        proof = json.loads((directory / "verified.json").read_bytes())["cases"]
        print(
            "Verified jobs",
            sum(row["verified_jobs"] for row in proof),
            "wall ms",
            round(sum(row["elapsed_ms"] for row in proof), 1),
        )


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))

"""Generate the offline replay from real planner outputs, including losing orders."""

import json
from pathlib import Path

from codeatlas.downstream import STRATEGIES, Evidence, Policy, load, replay

ROOT = Path(__file__).resolve().parent


def data(family):
    folder = ROOT / family
    policy = Policy.model_validate(load(folder / "policy.json"))
    base = Evidence.model_validate(load(folder / "base.json"))
    candidate = Evidence.model_validate(load(folder / "candidate.json"))
    rows = {}
    steps = {}
    previous = None
    for budget in range(100, 5001, 100):
        states = {}
        for strategy in STRATEGIES:
            result = replay(policy, base, candidate, budget, strategy)
            queue = []
            for item in result["selected"] + result["excluded"]:
                key = item["consumer"] + "/" + item["name"]
                rows[key] = {
                    k: item[k]
                    for k in (
                        "package",
                        "version",
                        "name",
                        "calls",
                        "baseline",
                        "candidate",
                        "verdict",
                        "startup_ms",
                        "test_ms",
                    )
                }
                if item["excluded"] is None:
                    queue.append([key, item["cost_ms"], item["actual_end_ms"]])
            stats = result["replay"]
            states[strategy] = dict(
                queue=queue,
                found=stats["found"],
                first=stats["first_ms"],
                known=stats["known"],
                estimate=result["estimated_ms"],
            )
        if previous != states:
            steps[budget] = states
        previous = states
    return {"checks": rows, "steps": steps}


def export():
    result = {family: data(family) for family in ("httpx", "click")}
    return (
        "window.stratumReplays = "
        + json.dumps(result, separators=(",", ":"), sort_keys=True)
        + ";\n"
    )


if __name__ == "__main__":
    (ROOT.parents[1] / "docs/downstream/records.js").write_text(export())

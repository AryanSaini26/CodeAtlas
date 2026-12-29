"""Re-score the recorded checks with later consumer fixes removed from the queue."""

import argparse
import hashlib
import json
from collections import defaultdict
from math import ceil
from pathlib import Path

from codeatlas.downstream import STRATEGIES, Evidence, Policy, load, replay

ROOT = Path(__file__).resolve().parent
# Later fixes are useful controls. They were unavailable to an upstream reviewer.
LATER = {
    ("httpx", "openai-1.55.3"),
    ("click", "typer-0.18.0"),
    ("cli-help", "typer-0.16.0"),
    ("login-security", "flask_login-0.6.2"),
    ("login-urls", "flask_login-0.6.3"),
}


def identity(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def recorded(include_controls):
    for family in ("httpx", "click"):
        folder = ROOT / family
        policy = Policy.model_validate(load(folder / "policy.json"))
        if not include_controls:
            policy.consumers = {
                k: v for k, v in policy.consumers.items() if (family, k) not in LATER
            }
        sides = []
        for side in ("base", "candidate"):
            evidence = Evidence.model_validate(load(folder / f"{side}.json"))
            sides.append(
                Evidence(runs=[r for r in evidence.runs if r.consumer in policy.consumers])
            )
        yield family, policy, *sides


def matrix(include_controls, warm):
    data = load(ROOT / "matrix.json")
    lock = dict(
        line.split(" --hash=sha256:")
        for line in (ROOT / "matrix-wheels.txt").read_text().splitlines()
    )
    groups = defaultdict(list)
    for r in data["rows"]:
        groups[r["upstream"], r["base"]["version"], r["head"]["version"]].append(r)
    for (family, base, head), rows in groups.items():
        consumers = {}
        reports = {"base": [], "head": []}
        for row in rows:
            package = row["consumer"]
            cid = f"{package}-{row['version']}"
            if not include_controls and (row["case"], cid) in LATER:
                continue
            env = identity([data["environment"], row["dependencies"]])
            wheel = lock[f"{package}=={row['version']}"]
            consumers[cid] = dict(
                package=package,
                version=row["version"],
                wheel=wheel,
                environment=env,
                tests=[row["case"]],
                priority=len(rows) - len(consumers),
            )
            for side, entries in reports.items():
                version = row[side]["version"]
                for i, attempt in enumerate(row[side]["attempts"], 1):
                    trial = attempt["warm"] if warm else attempt
                    state = trial["state"]
                    # First call includes imports. The warm run reuses the same worker.
                    ms = max(1, ceil(trial["probe_us"] / 1000))
                    start = (
                        0
                        if warm
                        else max(
                            0,
                            ceil(
                                (
                                    attempt["process_us"]
                                    - attempt["warm"]["probe_us"]
                                    - attempt["probe_us"]
                                )
                                / 1000
                            ),
                        )
                    )
                    check = dict(
                        name=row["case"],
                        ms=ms,
                        state="pass" if state == "pass" else "fail",
                        signature=None if state == "pass" else state,
                    )
                    entries.append(
                        dict(
                            consumer=cid,
                            attempt=i,
                            wheel=wheel,
                            environment=env,
                            upstream=lock[f"{family}=={version}"],
                            startup_ms=start,
                            checks=[check],
                        )
                    )
        # These import probes have no direct function trace. Preserve that absence.
        policy = Policy.model_validate(
            dict(
                schema="stratum.downstream.v1",
                package=family,
                base=lock[f"{family}=={base}"],
                head=lock[f"{family}=={head}"],
                symbols=[f"{family}.module_import"],
                consumers=consumers,
            )
        )
        yield (
            f"{family}-{head}",
            policy,
            Evidence.model_validate({"runs": reports["base"]}),
            Evidence.model_validate({"runs": reports["head"]}),
        )


def study(budget, include_controls=False, warm=False):
    groups = list(matrix(include_controls, warm))
    if not warm:
        groups.extend(recorded(include_controls))
    results = {}
    for rank in STRATEGIES:
        records = {
            label: replay(policy, before, after, budget, rank)
            for label, policy, before, after in groups
        }
        results[rank] = {
            "found": sum(row["replay"]["found"] for row in records.values()),
            "known": sum(row["replay"]["known"] for row in records.values()),
            "compatible": sum(
                item["verdict"] == "unchanged"
                for row in records.values()
                for item in row["selected"] + row["excluded"]
            ),
            "unresolved": sum(row["replay"]["unknown"] for row in records.values()),
            "planned_ms": sum(row["estimated_ms"] for row in records.values()),
            "replayed_ms": sum(row["replay"]["elapsed_ms"] for row in records.values()),
            "releases": {k: v["replay"] for k, v in records.items()},
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-ms", default=1000, type=int)
    parser.add_argument("--include-controls", action="store_true", help="Also admit later fixes.")
    parser.add_argument(
        "--warm", action="store_true", help="Extra matrix only, second probe on the same worker."
    )
    args = parser.parse_args()
    print(json.dumps(study(args.budget_ms, args.include_controls, args.warm), indent=2))

"""Reconcile independent full runs with the two-attempt receipts and show case counts."""

import argparse
import json
from collections import Counter
from pathlib import Path

from benchmarks.early_batch.summarize import summarize


def report(root):
    cases = json.loads((root / "results.json").read_bytes())["cases"]
    pairs = json.loads((root / "verification.json").read_bytes())["cases"]
    jobs = 0
    for case, pair in zip(cases, pairs, strict=True):
        request = pair["request"]
        assert case["case"] == pair["case"]
        assert case["base"] == request["base"] and case["head"] == request["head"]
        assert case["existing"] == pair["base_failures"]
        old = set(case["existing"])
        evidence = pair["comparison"]
        assert evidence["failed_every_full_attempt"] == evidence["full_failures"]
        assert set(evidence["full_failures"]) - old == set(case["methods"]["normal"]["found"])
        assert set(evidence["early_failures"]) - old == set(case["methods"]["impact"]["found"])
        assert (
            case["methods"]["impact"]["request"] == request["changed_tests"] + request["selectors"]
        )
        for side in ["base", "head"]:
            count = pair[side + "_jobs"]
            assert count == len(pair["result_digests"][side])
            jobs += count
    print("Jobs in matching comparisons", jobs)
    wider = json.loads((root / "verification-5.json").read_bytes())["cases"]
    extra_jobs = 0
    extra_tests = 0
    signals = 0
    for case, same, wide in zip(cases, pairs, wider, strict=True):
        request = wide["request"]
        assert request["base"] == case["base"] and request["head"] == case["head"]
        assert wide["result_digests"]["base"] == same["result_digests"]["base"]
        assert wide["comparison"]["full_failures"] == same["comparison"]["full_failures"]
        assert len(request["selectors"]) <= 5
        earlier = same["request"]["selectors"]
        assert request["selectors"][: len(earlier)] == earlier
        extra_jobs += len(wide["result_digests"]["head"])
        extra_tests += wide["comparison"]["selected_tests"]
        signals += len(set(wide["comparison"]["early_failures"]) - set(case["existing"]))
    print(
        "Wider run, reusing baseline jobs",
        extra_jobs,
        "fresh jobs",
        extra_tests,
        "selected IDs",
        signals,
        "new failures",
    )
    summarize(root)
    holdout = json.loads((root / "mutations.json").read_bytes())
    rows = holdout["cases"]
    assert len({(row["module"], row["binding"]) for row in rows}) == len(rows)
    print("Renamed bindings", len(rows), "test subset", holdout["suite_size"])
    print(dict(Counter(row["status"] for row in rows)))
    affected = [r for r in rows if r["status"] == "failed"]
    for method in ["greedy", "widest", "impact"]:
        hits = sum(bool(row["detected"][method]) for row in affected)
        misses = [
            row["module"] + "." + row["binding"] for row in affected if not row["detected"][method]
        ]
        selected = sum(len(row["selectors"][method]) for row in affected)
        failed = sum(len(row["detected"][method]) for row in affected)
        print(
            method,
            "mutations found",
            hits,
            "selected IDs",
            selected,
            "failed IDs",
            failed,
            "misses",
            misses,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).parent)
    report(parser.parse_args().directory)

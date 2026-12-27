"""Combine paired runs, check the published records and recount the misses."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/try/insertions.json"
MODES = ("early", "guarded")
METHODS = ("impact", "widest", "anchors")


def snapshot(early, guarded):
    """Share only matching inputs and choices. Each head keeps its own result."""
    records = []
    for project, other in zip(early, guarded, strict=True):
        cases = project.pop("cases")
        paired = other.pop("cases")
        assert project == other
        records.append(dict(**project, cases=[]))
        for first, second in zip(cases, paired, strict=True):
            common = {k: first.pop(k) for k in ("line", "function", "selectors")}
            assert common == {k: second.pop(k) for k in common}
            records[-1]["cases"].append(dict(**common, early=first, guarded=second))
    return records


def validate(records):
    heads = set()
    assert {p["name"] for p in records} == {"toolz", "jmespath"}
    for p in records:
        rows = p["cases"]
        assert rows and len(rows) == len({r["line"] for r in rows})
        assert re.fullmatch(r"[a-f0-9]{40}", p["base"])
        assert len({r["selectors"]["widest"][0] for r in rows}) == 1
        for row in rows:
            selectors = row["selectors"]
            assert set(selectors) == set(METHODS) and not selectors["impact"]
            for mode in MODES:
                outcome = row[mode]
                assert re.fullmatch(r"[a-f0-9]{40}", outcome["head"])
                assert outcome["head"] not in heads
                heads.add(outcome["head"])
                assert re.fullmatch(r"[a-f0-9]{64}", outcome["failure_digest"])
                assert 0 <= outcome["failed"] <= p["count"]
                hits = outcome["hits"]
                assert set(hits) == set(METHODS)
                for method in METHODS:
                    assert 0 <= hits[method] <= len(selectors[method]) <= 1
                    assert hits[method] <= outcome["failed"]
                    if selectors[method] == selectors["widest"]:
                        assert hits[method] == hits["widest"]


def summarize(rows, mode):
    failures = [r for r in rows if r[mode]["failed"]]
    stats = {
        "cases": len(rows),
        "failing_changes": len(failures),
        "failing_test_ids": sum(r[mode]["failed"] for r in rows),
    }
    for method in METHODS:
        stats[method] = {
            "selected": sum(len(r["selectors"][method]) for r in rows),
            "detected": sum(r[mode]["hits"][method] for r in failures),
        }
    stats["missed_lines"] = [r["line"] for r in failures if not r[mode]["hits"]["anchors"]]
    return stats


def report(records):
    validate(records)
    for mode in MODES:
        for project in records:
            print(project["name"], mode, summarize(project["cases"], mode))
        print("Total", mode, summarize([r for p in records for r in p["cases"]], mode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", type=Path, nargs=2, metavar=("EARLY", "GUARDED"))
    parser.add_argument("--out", type=Path, help="Write combined records from --pair")
    options = parser.parse_args()
    if options.pair:
        records = snapshot(*(json.loads(path.read_bytes()) for path in options.pair))
    else:
        if options.out:
            parser.error("--out requires --pair")
        records = json.loads(EVIDENCE.read_bytes())
    report(records)
    if options.out:
        options.out.write_text(json.dumps(records, indent=2) + "\n")

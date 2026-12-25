"""Validate frozen paired results and print descriptive statistics."""

import csv
import math
from pathlib import Path

ROOT = Path(__file__).parent
METHODS = ["literal", "last", "bm25", "full", "lean"]


def wilson(hits, count):
    z = 1.96
    centre = hits + z * z / 2
    margin = z * math.sqrt(hits * (count - hits) / count + z * z / 4)
    return "–".join(f"{100 * x / (count + z * z):.1f}%" for x in (centre - margin, centre + margin))


def quantile(values, p):
    return sorted(values)[math.ceil(len(values) * p) - 1]


def summary():
    with (ROOT / "later.csv").open() as stream:
        frozen = list(csv.DictReader(stream))
    keys = [(r["repo"], r["issue"]) for r in frozen]
    assert len(keys) == len(set(keys)) == len({r["merge"] for r in frozen}) == 50
    assert len({r["repo"] for r in frozen}) == 5
    with (ROOT / "later-results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert [(r["repo"], r["issue"], r["method"]) for r in rows] == [
        (repo, number, method) for repo, number in keys for method in METHODS
    ]
    results = {}
    for method in METHODS:
        cases = [
            {k: int(v) for k, v in r.items() if k not in {"repo", "issue", "method"}}
            for r in rows
            if r["method"] == method
        ]
        for c in cases:
            assert 0 < c["bytes"] <= 8192 and 0 <= c["rank"] <= c["leads"] <= (
                2 if method == "lean" else 5
            )
            assert not c["first_line"] or (c["rank"] and c["old_lines"])
            assert not c["rank"] or c["eligible_files"]
            assert c["initial_us"] > 0 and c["repeat_us"] > 0
        results[method] = cases
    full = results["full"]
    print(
        "Eligible files / old lines",
        sum(bool(c["eligible_files"]) for c in full),
        sum(bool(c["old_lines"]) for c in full),
    )
    for method, cases in results.items():
        pairs = list(zip(full, cases, strict=True))
        assert all(
            a["old_lines"] == b["old_lines"] and a["eligible_files"] == b["eligible_files"]
            for a, b in pairs
        )
        if method == "lean":
            assert all((a["rank"] if a["rank"] <= 2 else 0) == b["rank"] for a, b in pairs)
        hits = sum(c["rank"] == 1 for c in cases)
        visible = [c["first_line"] for c in cases if c["first_line"]]
        print(
            method,
            "first",
            hits,
            wilson(hits, len(cases)),
            "any",
            sum(bool(c["rank"]) for c in cases),
            "visible",
            len(visible),
            "ordinal p50",
            quantile(visible, 0.5) if visible else "–",
            "invoked",
            sum(bool(c["leads"]) for c in cases),
        )
        for label, test in [
            ("first", lambda c: c["rank"] == 1),
            ("visible", lambda c: c["first_line"] > 0),
        ]:
            print(
                label,
                "full only",
                sum(test(a) and not test(b) for a, b in pairs),
                "other only",
                sum(test(b) and not test(a) for a, b in pairs),
            )
        for key in ["bytes", "initial_us", "repeat_us"]:
            print(key, *[quantile([c[key] for c in cases], p) for p in (0.50, 0.95)])
    return results


if __name__ == "__main__":
    summary()

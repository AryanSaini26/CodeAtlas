"""Check the published per-line evidence offline. No test execution required."""

import json
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[2] / "docs" / "try" / "patches.json"


def recap(records):
    counts = {key: Counter() for key in ("passed", "statements", "branches")}
    assert len({r["head"] for r in records}) == len(records)
    for record in records:
        counts["passed"].update(record["passed"])
        detail = record["counts"]
        assert record["files"] and all(row["status"] == "compared" for row in record["files"])
        assert detail["added_lines"] == sum(row["added_lines"] for row in record["files"])
        for key in ("statements", "branches"):
            measured = Counter()
            for row in record["files"]:
                seen = set()
                for state, values in row[key].items():
                    points = {tuple(x) if key == "branches" else x for x in values}
                    assert not seen & points and len(points) == len(values)
                    measured[state] += len(points)
                    seen.update(points)
                if key == "statements":
                    assert (
                        len(seen) + len(row["excluded"]) + row["non_statement_lines"]
                        == row["added_lines"]
                    )
                else:
                    assert all(
                        a in {n for group in row["statements"].values() for n in group}
                        for a, _ in seen
                    )
            assert dict(measured) == detail[key]
            counts[key].update(measured)
    return {k: dict(v) for k, v in counts.items()}


if __name__ == "__main__":
    print(json.dumps(recap(json.loads(EVIDENCE.read_bytes())), indent=2))

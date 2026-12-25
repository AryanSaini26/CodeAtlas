"""The public replay must remain paired and internally consistent without network access."""

import csv
import json
import runpy
from pathlib import Path


def test_frozen_issue_replay() -> None:
    root = Path(__file__).parents[1] / "benchmarks"
    work = root / "workspace"
    check = runpy.run_path(str(work / "check_later.py"))
    results = check["summary"]()
    with (work / "later.csv").open() as stream:
        frozen = list(csv.DictReader(stream))
    known = {
        (row["repo"], int(row["issue"]))
        for name in ("signals.json", "title_cases.json")
        for row in json.loads((work / name).read_text())
    }
    seen = {row[1] for row in json.loads((root / "transfer/location-ranks.json").read_text())}
    assert all((r["repo"], int(r["issue"])) not in known for r in frozen)
    assert all(r["parent"] not in seen and r["merge"] not in seen for r in frozen)
    assert len(results["full"]) == len(results["lean"]) == 50
    # These counts are also displayed on the static replay page.
    for name, first, visible in [("bm25", 18, 10), ("full", 17, 10), ("lean", 17, 9)]:
        cases = results[name]
        assert sum(r["rank"] == 1 for r in cases) == first
        assert sum(r["old_lines"] > 0 for r in cases) == 39
        assert sum(r["first_line"] > 0 for r in cases) == visible

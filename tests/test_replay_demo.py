"""Check the shipped packet denominators against the historical outcomes."""

import csv
import json
from pathlib import Path


def test_replay_comparison_matches_packets() -> None:
    root = Path(__file__).parents[1]
    script = (root / "docs/try/replay.js").read_text()
    displayed = json.loads(script.split("const outcomes = ")[1].split(";")[0])
    with (root / "benchmarks/workspace/packets.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for name, cases in {
        "all": rows,
        "split": [r for r in rows if r["differs"] == "1"],
        "missing": [r for r in rows if r["local"] == "0"],
    }.items():
        counts = [sum(int(r[k]) for r in cases) for k in ("top1", "top5", "eligible", "visible")]
        assert displayed[name] == [len(cases), *counts]

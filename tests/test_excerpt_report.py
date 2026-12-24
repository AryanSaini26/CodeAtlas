"""Keep the two recorded evaluations aligned even if CSV rows move."""

from pathlib import Path
from runpy import run_path

import pytest

REPORT = run_path(str(Path(__file__).parents[1] / "benchmarks/workspace/compare_excerpts.py"))


def test_frozen_excerpt_population():
    read = REPORT["read"]
    rows, projects = REPORT["compare"](read("adaptive.csv")[::-1], read("context.csv"))
    assert rows == {"both": 165, "gain": 62, "loss": 15, "miss": 288, "unscored": 150}
    # An installed traceback omits the src/ prefix of the checked-out tree.
    recovered = next(
        row for row in read("adaptive.csv") if row["issue"] == "pytest-dev__pytest-5631"
    )
    assert recovered["baseline"] == recovered["adaptive"] == "1"
    assert len(projects) == 12
    assert sum(r["gain"] > r["loss"] for r in projects.values()) == 7
    assert projects["django__django"]["gain"] - projects["django__django"]["loss"] == 23


@pytest.mark.parametrize(
    "override",
    [{"bytes": "0"}, {"bytes": "8193"}, {"baseline": "1"}, {"adaptive": "1"}, {"issue": "q-2"}],
)
def test_bad_pairs(override: dict[str, str]):
    old = dict(issue="q-1", eligible="0", fused_focused="0")
    row = dict(issue="q-1", eligible="0", baseline="0", adaptive="0", bytes="32")
    for rows in [[row | override], [row, row], []]:
        with pytest.raises(ValueError):
            REPORT["compare"](rows, [old])

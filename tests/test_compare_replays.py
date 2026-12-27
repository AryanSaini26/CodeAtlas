"""End-to-end paired evaluation with two real rank reversals and a docs-only change."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from codeatlas.investigation.replay import replay

TOOL = Path(__file__).resolve().parents[1] / "tools" / "compare_replays.py"
REPORT = "refund_fee() private"
CASES = [{"fix": ref, "report": REPORT} for ref in ("HEAD~2", "HEAD~1", "HEAD")]


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Unit",
            "-c",
            "user.email=test@example.org",
            *args,
        ],
        text=True,
    ).strip()


@pytest.fixture()
def history(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    shop = tmp_path / "shop"
    shop.mkdir()
    checkout, rates = shop / "checkout.py", shop / "rates.py"
    checkout.write_text("def refund(): return refund_fee()\n")
    # Long module favours the shorter caller in BM25. Only rates defines refund_fee.
    policy = "# shipping policy\n" * 60
    rates.write_text("def refund_fee(): return 4\n" + policy)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    rates.write_text("def refund_fee(): return 3\n" + policy)
    git(tmp_path, "commit", "-qam", "private rates fix")
    checkout.write_text("def refund(): return refund_fee() + 1\n")
    git(tmp_path, "commit", "-qam", "private caller fix")
    (tmp_path / "notes").write_text("no source changes")
    git(tmp_path, "add", "notes")
    git(tmp_path, "commit", "-qm", "notes")
    checkout.write_text("dirty changes")
    return tmp_path


def run(repo: Path, cases: object, *args: str) -> subprocess.CompletedProcess[str]:
    file = repo / "failures.json"
    file.write_text(json.dumps(cases))
    return subprocess.run(
        [sys.executable, "-IS", str(TOOL), str(file), "--repo", str(repo), *args],
        cwd=repo.parent,
        capture_output=True,
        text=True,
    )


def test_equal_totals_can_hide_a_regression(history: Path) -> None:
    result = run(history, CASES, "--json", "--limit", "2", "--bytes", "1024", "--fail-on-loss")
    assert result.returncode == 1, result.stderr
    assert not result.stderr
    assert json.loads(result.stdout) == {
        "schema": 1,
        "bytes": 1024,
        "scored": 2,
        "coverage": [
            dict(files=1, default=1, definitions=1, gained=[1], lost=[2]),
            dict(files=2, default=2, definitions=2, gained=[], lost=[]),
        ],
        "cases": [
            dict(case=1, eligible_files=1, default=2, definitions=1),
            dict(case=2, eligible_files=1, default=1, definitions=2),
            dict(case=3, eligible_files=0, default=None, definitions=None),
        ],
    }
    text = run(history, CASES)
    assert text.returncode == 0
    assert "Scored 2 of 3" in text.stdout and "No eligible files in cases 3" in text.stdout
    assert "private" not in text.stdout and ".py" not in text.stdout


def test_scores_returned_packets_only(history: Path) -> None:
    result = run(history, CASES[:1], "--json", "--limit", "1", "--fail-on-loss")
    assert result.returncode == 0, result.stderr
    row = json.loads(result.stdout)["cases"][0]
    for mode, key in [(False, "default"), (True, "definitions")]:
        single = replay(history, REPORT, "HEAD~2", limit=1, definitions=mode)
        assert row[key] == json.loads(single)["first_hit_rank"]
    assert row["default"] is None and row["definitions"] == 1
    # A path bypasses the declaration boost.
    result = run(history, [dict(fix="HEAD~1", report="shop/checkout.py")], "--json")
    assert all(not (r["gained"] or r["lost"]) for r in json.loads(result.stdout)["coverage"])


def test_a_tight_byte_budget_can_hide_a_ranked_hit(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    shop = tmp_path / "shop"
    shop.mkdir()
    for index in range(10):
        (shop / f"region_{index}.py").write_text("def refund_fee(): return 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    (shop / "region_9.py").write_text("def refund_fee(): return 2\n")
    git(tmp_path, "commit", "-qam", "fix")
    for budget, rank in [(1024, None), (8192, 10)]:
        result = run(tmp_path, CASES[-1:], "--json", "--limit", "10", "--bytes", str(budget))
        assert result.returncode == 0, result.stderr
        row = json.loads(result.stdout)["cases"][0]
        assert row["eligible_files"] == 1 and row["default"] == row["definitions"] == rank


def test_invalid_or_empty_comparison_cannot_pass_a_gate(history: Path) -> None:
    repeated = CASES[:1] + [dict(fix=git(history, "rev-parse", "HEAD~2"), report="other")]
    for cases, message in [
        ([], "nonempty"),
        ([dict(fix="HEAD", report="")], "Case 1 needs"),
        (repeated, "Case 2 repeats"),
        ([dict(fix="private-missing-ref", report=REPORT)], "local fix"),
        ([dict(fix="HEAD~3", report=REPORT)], "single-parent"),
        (CASES[-1:], "No scorable"),
    ]:
        result = run(history, cases, "--fail-on-loss")
        assert result.returncode == 2 and message in result.stderr
        assert "private" not in result.stderr and "Traceback" not in result.stderr

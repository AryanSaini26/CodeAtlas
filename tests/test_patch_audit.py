"""Git endpoint + real and synthetic coverage.py reports for the patch review command."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.patch_audit import audit, markdown, render


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=Example", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        text=True,
    ).strip()


def commit(repo: Path) -> str:
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "fixture")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    root.mkdir()
    git(root, "init", "-q")
    (root / "price.py").write_text("def price(sale):\n    cost = 4\n    return cost\n")
    commit(root)
    (root / "price.py").write_text(
        "def price(sale):\n    cost = 4\n    if sale:\n        cost -= 1\n    return cost\n"
    )
    (root / "test_price.py").write_text("raise AssertionError('do not run')\n")
    commit(root)
    return root


def measure(repo: Path, name: str, calls: str) -> Path:
    sha = git(repo, "rev-parse", "HEAD")
    script = repo / "exercise.py"
    script.write_text("from price import price\n" + calls + "\n")
    output = repo / (name + ".json")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COV_CORE_", "COVERAGE_"))}
    env.update(COVERAGE_FILE=str(repo / (name + ".data")), PYTHONDONTWRITEBYTECODE="1")
    for args in [
        ["run", "--branch", "--context", sha, "--source=price", "exercise.py"],
        ["json", "--show-contexts", "-o", str(output)],
    ]:
        subprocess.run(
            [sys.executable, "-m", "coverage", *args],
            env=env,
            cwd=repo,
            check=True,
            capture_output=True,
        )
    return output


def invoke(repo: Path, full: Path, *args: str):
    return CliRunner().invoke(
        cli,
        ["patch-audit", "--repo", str(repo), "--base", "HEAD^", "--full-json", str(full), *args],
    )


def test_real_fully_hit_statements_can_hide_an_untaken_exit(checkout: Path) -> None:
    early = measure(checkout, "first", "assert price(True) == 3")
    full = measure(checkout, "all", "assert price(True) == 3\nassert price(False) == 4")
    (checkout / "price.py").write_text("raise RuntimeError('ignore dirty working tree')")
    partial = invoke(checkout, early, "--fail-on-gap")
    assert partial.exit_code == 1, partial.output
    assert "2/2 in reference run" in partial.output and "1/2 in reference run" in partial.output
    assert "3 → 5" in partial.output and "Review separately" in partial.output
    assert invoke(checkout, early).exit_code == 0
    complete = invoke(
        checkout, full, "--early-json", str(early), "--format", "json", "--fail-on-gap"
    )
    assert complete.exit_code == 0, complete.output
    evidence = json.loads(complete.output)
    assert evidence["schema"] == "stratum.patch-audit.v1" and not evidence["has_gaps"]
    assert evidence["files"][0]["statements"]["both"] == [3, 4]
    assert evidence["files"][0]["branches"]["full_only"] == [[3, 5]]
    assert evidence["counts"]["branches"]["both"] == 1
    assert evidence["review"] == ["test_price.py"]
    # An early-only observation is a discrepancy. Never union away the gap.
    reverse = audit(checkout, "HEAD^", "HEAD", early, full)
    assert reverse["has_gaps"] and reverse["files"][0]["branches"]["early_only"] == [[3, 5]]
    assert "early only · 3 → 5" in markdown(reverse)
    ci = invoke(checkout, full, "--early-json", str(early), "--format", "markdown")
    assert ci.exit_code == 0 and "| Branch exits | 1 | 1 | 0 | 0 | 0 |" in ci.output


def file_data(sha: str) -> dict:
    return dict(
        executed_lines=[1, 2, 3, 5],
        missing_lines=[4],
        excluded_lines=[],
        executed_branches=[[3, 5]],
        missing_branches=[[3, 4]],
        contexts={str(n): [sha + "|test.py::private[hidden]|run"] for n in [1, 2, 3, 5]},
        summary=dict(
            num_statements=5,
            covered_lines=4,
            missing_lines=1,
            excluded_lines=0,
            num_branches=2,
            covered_branches=1,
            missing_branches=1,
        ),
    )


def export(root: Path, name: str, files: dict, branch: bool = True) -> Path:
    path = root.parent / f"{name}.json"
    path.write_text(
        json.dumps(dict(meta=dict(show_contexts=True, branch_coverage=branch), files=files))
    )
    return path


def test_absent_files_are_unknown_not_zero_coverage(checkout: Path) -> None:
    sha = git(checkout, "rev-parse", "HEAD")
    file = file_data(sha)
    absent = export(checkout, "absent", {"another.py": file})
    present = export(checkout, "present", {"price.py": file})
    result = audit(checkout, "HEAD^", "HEAD", absent, present)
    assert result["counts"]["unreported_lines"] == 2
    assert result["counts"]["missing_full_files"] == 1 and result["has_gaps"]
    assert result["counts"]["statements"]["missed"] == 0
    assert "missing full" in render(result)
    unpaired = audit(checkout, "HEAD^", "HEAD", present, absent)
    assert unpaired["counts"]["missing_early_files"] == 1 and unpaired["has_gaps"]
    assert unpaired["files"][0]["statements"]["covered"] == [3]
    assert unpaired["files"][0]["statements"]["missed"] == [4]
    assert unpaired["files"][0]["branches"]["missed"] == [[3, 4]]
    assert "hidden" not in json.dumps(unpaired)
    assert "hidden" not in markdown(unpaired)


def test_exclusions_comments_multiple_hunks_and_exits(checkout: Path) -> None:
    weird = "cart [x] ```.py"
    (checkout / weird).write_text("if True:\n    print(1)\n# comment\nlog() # pragma: no cover\n")
    (checkout / "price.py").write_text(
        "# header\n" + (checkout / "price.py").read_text() + "# end\n"
    )
    (checkout / "conftest.py").write_text("pass\n")
    (checkout / "bin.py").write_bytes(b"\x00\x01")
    sha = commit(checkout)
    extra = file_data(sha)
    extra.update(
        executed_lines=[1, 2, 4],
        missing_lines=[],
        excluded_lines=[4],
        executed_branches=[[1, 2]],
        missing_branches=[[1, -1]],
    )
    extra["summary"].update(num_statements=2, covered_lines=2, missing_lines=0, excluded_lines=1)
    shifted = file_data(sha)
    for key in ("executed_lines", "missing_lines"):
        shifted[key] = [n + 1 for n in shifted[key]]
    shifted.update(executed_branches=[[4, 6]], missing_branches=[[4, 5]])
    path = export(checkout, "full", {weird: extra, "price.py": shifted})
    result = audit(checkout, "HEAD^", "HEAD", path)
    assert result["counts"]["excluded_lines"] == 1
    assert result["counts"]["non_statement_lines"] == 3
    assert result["counts"]["unreadable_files"] == 1
    assert result["review"] == ["bin.py", "conftest.py"]
    assert "1 → exit" in render(result)
    assert markdown(result).count("```") == 2
    assert result["files"][0]["branches"]["missed"] == [[1, -1]]
    assert result["counts"]["statements"]["missed"] == 0


@pytest.mark.parametrize(
    "bad_field",
    [
        "stale",
        "mixed",
        "no_label",
        "conflict",
        "branch_data",
        "invalid_context",
        "summary",
        "no_source",
        "malformed",
        "duplicate",
        "zero",
        "unlabelled",
        "negative",
        "missing_keys",
    ],
)
def test_invalid_reports_exit_two(checkout: Path, bad_field: str) -> None:
    sha = git(checkout, "rev-parse", "HEAD")
    data = file_data(sha)
    files = {"price.py": data}
    if bad_field == "stale":
        files["price.py"] = file_data(git(checkout, "rev-parse", "HEAD^"))
    if bad_field == "mixed":
        files["elsewhere.py"] = file_data("different")
    if bad_field == "no_label":
        data["contexts"] = {}
    if bad_field == "conflict":
        data["missing_lines"] = [3]
    if bad_field == "invalid_context":
        data["contexts"] = {"-1": [sha]}
    if bad_field == "summary":
        data["summary"]["covered_lines"] = 1
    if bad_field == "no_source":
        data["executed_branches"] = [[4, 5]]
    if bad_field == "malformed":
        data["missing_branches"] = [[3]]
    if bad_field == "duplicate":
        data["executed_lines"] = [1, 1, 2, 3]
    if bad_field == "zero":
        data["missing_branches"] = [[3, 0]]
    if bad_field == "unlabelled":
        files["elsewhere.py"] = {}
    if bad_field == "negative":
        data["executed_lines"] = [1, 2, -3, 4]
    if bad_field == "missing_keys":
        del data["missing_branches"]
    result = invoke(
        checkout,
        export(checkout, "bad", files, branch=bad_field != "branch_data"),
        "--format",
        "json",
    )
    assert result.exit_code == 2, result.output
    assert "Error" in result.output and "hidden" not in result.output


def test_incompatible_reports_are_rejected_even_with_identical_totals(checkout: Path) -> None:
    sha = git(checkout, "rev-parse", "HEAD")
    original = file_data(sha)
    full = export(checkout, "full", {"price.py": original})
    original["missing_branches"] = [[3, -1]]
    early = export(checkout, "early", {"price.py": original})
    with pytest.raises(ValueError, match="branch destinations"):
        audit(checkout, "HEAD^", "HEAD", full, early)
    with pytest.raises(ValueError, match="context"):
        audit(checkout, "HEAD^", "HEAD", export(checkout, "empty", {}))


def test_packaged_study_reconciles_public_line_data() -> None:
    root = Path(__file__).resolve().parents[1]
    raw = subprocess.check_output(
        [sys.executable, "-m", "benchmarks.patch_audit.summary"], cwd=root, text=True
    )
    totals = json.loads(raw)
    assert totals["passed"] == {"early": 27, "full": 2427}
    assert totals["statements"] == dict(both=47, full_only=10, early_only=0, missed=17, covered=0)
    assert totals["branches"] == dict(both=14, full_only=13, early_only=0, missed=9, covered=0)


def test_audit_bounds_and_empty_patch(checkout: Path) -> None:
    sha = git(checkout, "rev-parse", "HEAD")
    report = export(checkout, "reference", {"price.py": file_data(sha)})
    result = audit(checkout, "HEAD", "HEAD", report)
    assert not result["has_gaps"] and not result["files"]
    result["review"] = ["very long entry" * 2000]
    assert "More details in --format json." in markdown(result)
    nested = checkout / "nested"
    nested.mkdir()
    with pytest.raises(ValueError, match="Git root"):
        audit(nested, "HEAD^", "HEAD", report)
    (checkout / "too_big.py").write_text("pass\n" * 100001)
    sha = commit(checkout)
    report = export(checkout, "new", {"price.py": file_data(sha)})
    with pytest.raises(ValueError, match="100,000"):
        audit(checkout, "HEAD^", "HEAD", report)


def test_deletion_only_diff_has_no_new_locations_to_measure(checkout: Path) -> None:
    # Removing a block from a surviving file yields a readable zero-length
    # head hunk. An omitted source entry should not turn it into a binary diff.
    (checkout / "price.py").write_text("def price(sale):\n    cost = 4\n    return cost\n")
    sha = commit(checkout)
    report = export(checkout, "deletion", {"other.py": file_data(sha)})
    result = audit(checkout, "HEAD^", "HEAD", report)
    assert not result["has_gaps"] and not result["files"]
    assert result["review"] == ["price.py"]
    assert result["counts"]["added_lines"] == result["counts"]["unreadable_files"] == 0
    assert invoke(checkout, report, "--fail-on-gap").exit_code == 0

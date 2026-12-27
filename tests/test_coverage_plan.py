"""Exercise the planner on Git commits, including a real pytest-cov export."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.coverage_plan import plan, render


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=Unit", "-c", "user.email=unit@example.org", *args],
        cwd=repo,
        text=True,
    ).strip()


def commit(repo: Path) -> str:
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "fixture")
    return git(repo, "rev-parse", "HEAD")


SOURCE = "src/cart [1].py"
A = "tests/test_shop.py::test_a[card|visa]"
B = "tests/test_shop.py::test_b"
C = "tests/test_shop.py::test_c"


@pytest.fixture()
def change(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    git(root, "init", "-q")
    (root / SOURCE).write_text("def total():\n    a = 1\n    b = 2\n    c = 3\n    return a+b+c\n")
    (root / "other.py").write_text("flag = True\n")
    (root / "old.py").write_text("enabled = 0\n")
    for filename in ["test_shop.py", "test_edit.py", "gone_test.py"]:
        (root / "tests" / filename).write_text("raise RuntimeError('do not execute')\n")
    base = commit(root)
    (root / SOURCE).write_text("def total():\n    return 0\n")
    (root / "other.py").write_text("flag = False\n")
    (root / "old.py").unlink()
    (root / "fresh.py").write_text("price = 42\n")
    (root / "tests/test_edit.py").write_text("def test_new(): pass\n")
    (root / "tests/gone_test.py").unlink()
    (root / "notes.md").write_text("notes")
    commit(root)
    # Neither working-tree changes nor broken local tests may affect the result.
    (root / SOURCE).write_text("uncommitted")
    (root / "tests/test_shop.py").unlink()
    contexts = {
        "1": [base],
        "2": [f"{base}|{B}|run", f"{base}|{A}|run"],
        "3": [f"{base}|{A}|run", f"{base}|{B}|run", f"{base}|{C}|run"],
        "4": [f"{base}|{C}|run"],
        "5": [
            f"{base}|{A}|setup",
            f"{base}|{B}|teardown",
            base,
            f"{base}|tests/test_edit.py::test_old|run",
            f"{base}|tests/gone_test.py::test_gone|run",
            f"{base}|untracked.py::test_missing|run",
        ],
    }
    files = {SOURCE: {"contexts": contexts}, "old.py": {"contexts": {"1": [f"{base}|{A}|run"]}}}
    (root / "base.json").write_text(json.dumps({"meta": {"show_contexts": True}, "files": files}))
    return root


def test_actual_git_hunks_and_redundant_tests(change: Path) -> None:
    result = plan(change, "HEAD^", "HEAD", change / "base.json", 1)
    assert result["old_lines"] == 6 and result["added_lines"] == 3
    assert result["candidates"] == 3 and result["observed"] == 4 and result["selected"] == 3
    assert result["picks"] == [
        dict(
            nodeid=A,
            new_hits=[
                dict(path="old.py", line=1),
                dict(path=SOURCE, line=2),
                dict(path=SOURCE, line=3),
            ],
        )
    ]
    by_path = {r["path"]: r for r in result["files"]}
    assert by_path[SOURCE]["unobserved"] == [5] and by_path[SOURCE]["deferred"] == [4]
    assert by_path["other.py"]["unobserved"] == [1]
    assert by_path["fresh.py"]["old_lines"] == 0 and by_path["fresh.py"]["added_lines"] == 1
    assert result["changed_tests"] == ["tests/test_edit.py"]
    assert result["review"] == ["notes.md", "tests/gone_test.py"]
    assert "Missing from coverage" in render(result) and "1 deferred" in render(result)
    full = plan(change, "HEAD^", "HEAD", change / "base.json", 5)
    assert full["picks"] == [*result["picks"], dict(nodeid=C, new_hits=[dict(path=SOURCE, line=4)])]
    assert full["selected"] == full["observed"] == 4
    assert all(not row["deferred"] for row in full["files"])


def test_ties_and_insertion_only(change: Path) -> None:
    report = change / "base.json"
    data = json.loads(report.read_text())
    del data["files"]["old.py"]
    report.write_text(json.dumps(data))
    # All three cover two lines. Context array order must not choose B.
    assert plan(change, "HEAD^", "HEAD", report, 1)["picks"][0]["nodeid"] == A
    base = git(change, "rev-parse", "HEAD^")
    git(change, "checkout", "-qf", base)
    (change / SOURCE).write_text("# comment\n" + (change / SOURCE).read_text())
    commit(change)
    result = plan(change, base, "HEAD", report)
    assert result["old_lines"] == 0 and result["added_lines"] == 1
    assert not result["picks"] and "No unchanged test selectors" in render(result)


def test_reject_missing_mixed_and_stale_coverage(change: Path) -> None:
    report = change / "base.json"
    base = git(change, "rev-parse", "HEAD^")
    with pytest.raises(ValueError, match="full --base SHA"):
        plan(change, "HEAD", "HEAD", report)
    with pytest.raises(ValueError, match="repository root"):
        plan(change / "src", "HEAD^", "HEAD", report)
    with pytest.raises(ValueError, match="limit"):
        plan(change, base, "HEAD", report, 0)
    data = json.loads(report.read_text())
    for labels, message in [
        (["different|tests/test_other.py::test_other|run"], "full --base SHA"),
        (["tests/test_other.py::test_other|run"], "full --base SHA"),
        (5, "Invalid coverage line"),
    ]:
        data["files"]["unrelated.py"] = {"contexts": {"1": labels}}
        report.write_text(json.dumps(data))
        with pytest.raises(ValueError, match=message):
            plan(change, base, "HEAD", report)
    for raw in ["{}", "{", '{"files":{}}', json.dumps(dict(meta=data["meta"], files={}))]:
        report.write_text(raw)
        args = ["test-plan", "--repo", str(change), "--base", base, "--coverage-json", str(report)]
        run = CliRunner().invoke(cli, args)
        assert run.exit_code == 1 and "Error:" in run.output and "Traceback" not in run.output


def test_cli_uses_real_pytest_contexts(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    source = tmp_path / "calc.py"
    source.write_text("def double(n):\n    return 2 * n\n")
    (tmp_path / "test_calc.py").write_text(
        "from calc import double\nimport pytest\n"
        "@pytest.mark.parametrize('n', [1, 2])\ndef test_value(n): assert double(n) == n * 2\n"
    )
    base = commit(tmp_path)
    config = tmp_path / "contexts.ini"
    config.write_text("[run]\ncontext = " + base + "\n")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_"))
    }
    for args in [
        [
            "pytest",
            "-q",
            "--cov=calc",
            "--cov-config=contexts.ini",
            "--cov-context=test",
            "--cov-report=",
        ],
        ["coverage", "json", "--show-contexts"],
    ]:
        subprocess.run([sys.executable, "-m", *args], cwd=tmp_path, env=env, check=True)
    source.write_text("def double(n):\n    return n + n\n")
    git(tmp_path, "commit", "-qam", "equivalent implementation")
    args = [
        "test-plan",
        "--repo",
        str(tmp_path),
        "--base",
        base,
        "--coverage-json",
        str(tmp_path / "coverage.json"),
        "--limit",
        "1",
    ]
    run = CliRunner().invoke(cli, [*args, "--format", "json"])
    assert run.exit_code == 0, run.output
    data = json.loads(run.output)
    assert data["candidates"] == 2 and data["selected"] == 1
    assert data["picks"] == [
        dict(nodeid="test_calc.py::test_value[1]", new_hits=[dict(path="calc.py", line=2)])
    ]
    text = CliRunner().invoke(cli, args)
    assert text.exit_code == 0 and "Run the full suite" in text.output


def test_manifest_pins_both_ends_and_preserves_nodeids(change: Path) -> None:
    args = [
        "test-plan",
        "--repo",
        str(change),
        "--base",
        "HEAD^",
        "--head",
        "HEAD",
        "--coverage-json",
        str(change / "base.json"),
        "--limit",
        "2",
    ]
    expected = {
        "schema": "stratum.test-plan.v1",
        "base": git(change, "rev-parse", "HEAD^"),
        "head": git(change, "rev-parse", "HEAD"),
        "changed_tests": ["tests/test_edit.py"],
        "selectors": [A, C],
    }
    result = CliRunner().invoke(cli, [*args, "--format", "manifest"])
    assert result.exit_code == 0 and json.loads(result.output) == expected
    text = CliRunner().invoke(cli, args)
    assert text.output.index("Run changed tests first") < text.output.index(A)
    counts = CliRunner().invoke(cli, [*args, "--format", "json", "--ranking", "individual"])
    data = json.loads(counts.output)
    assert data["ranking"] == "individual"
    assert [p["nodeid"] for p in data["picks"]] == [A, B]
    assert data["picks"][1]["new_hits"] == []
    assert data["selected"] == 3 < data["observed"]
    stale = CliRunner().invoke(cli, [*args, "--format", "manifest", "--base", "HEAD"])
    assert stale.exit_code and expected["schema"] not in stale.output


def test_early_batch_demo_leaves_a_failure_for_the_full_run(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "tools" / "test_plan_demo.py"
    out = tmp_path / "demo"
    subprocess.run([sys.executable, str(script), str(out)], check=True)
    repo = out / "repo"
    batch = json.loads((out / "plan.json").read_text())
    assert batch == {
        "schema": "stratum.test-plan.v1",
        "base": git(repo, "rev-parse", "HEAD^"),
        "head": git(repo, "rev-parse", "HEAD"),
        "changed_tests": ["tests/test_receipt.py"],
        "selectors": ["tests/test_cart.py::test_discount"],
    }
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_"))
    }
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    for args, count in [
        ([*batch["changed_tests"], *batch["selectors"]], 1),
        ([], 2),
    ]:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=no", *args],
            cwd=repo,
            env=env,
            text=True,
            capture_output=True,
        )
        assert result.returncode == 1
        assert f"{count} failed, 1 passed" in result.stdout
        assert "test_discount" in result.stdout
        assert ("test_quantity" in result.stdout) == (count == 2)
        assert not git(repo, "status", "--porcelain")


def test_changed_only_needs_no_prior_report_and_can_abstain(change: Path) -> None:
    args = ["test-plan", "--repo", str(change), "--base", "HEAD^"]
    missing = CliRunner().invoke(cli, args)
    assert missing.exit_code == 1 and "--coverage-json" in missing.output
    edited = CliRunner().invoke(cli, [*args, "--ranking", "changed", "--format", "manifest"])
    data = json.loads(edited.output)
    assert data["selectors"] == [] and data["changed_tests"] == ["tests/test_edit.py"]
    assert data["head"] == git(change, "rev-parse", "HEAD")
    empty = plan(change, "HEAD", "HEAD", None, ranking="changed")
    assert "No changed test files" in render(empty) and "Prior line evidence" not in render(empty)
    assert not empty["picks"] and "old_lines" not in empty


def test_impact_preserves_greedy_and_spends_only_spare_slots(change: Path) -> None:
    report = change / "base.json"
    data = json.loads(report.read_bytes())
    base = git(change, "rev-parse", "HEAD^")
    extra = "tests/test_shop.py::test_extra"
    for line in ["2", "3"]:
        data["files"][SOURCE]["contexts"][line].append(f"{base}|{extra}|run")
    # A context line covered independently of the patch. No credit for either
    # the duplicated edited lines or the setup phase.
    data["files"][SOURCE]["contexts"]["1"].extend([f"{base}|{extra}|run", f"{base}|{B}|setup"])
    report.write_text(json.dumps(data))
    for budget in (1, 2, 3, 5):
        old = plan(change, base, "HEAD", report, budget)
        result = plan(change, base, "HEAD", report, budget, ranking="impact")
        ids = [p["nodeid"] for p in result["picks"]]
        assert ids == [A, C, extra][:budget]
        assert ids[: len(old["picks"])] == [p["nodeid"] for p in old["picks"]]
        assert (
            result["selected"]
            == old["selected"]
            == sum(len(p["new_hits"]) for p in result["picks"])
        )
        assert result["files"] == old["files"]
        assert len(ids) == len(set(ids)) <= budget
    assert result["picks"][-1]["other_lines"] == 1
    assert result["picks"][-1]["new_hits"] == []


def test_impact_follows_import_aliases_without_double_counting(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    source = tmp_path / "transform.py"
    content = (
        "from old import normalize as tidy\n"
        "def use(row):\n    return tidy(tidy(row))\n"
        "def local(tidy):\n    return tidy(1)\n"
        "def overridden():\n    from local import tidy\n    return tidy(2)\n"
    )
    source.write_text(content)
    (tmp_path / "test_data.py").write_text("raise AssertionError('never run')\n")
    base = commit(tmp_path)
    source.write_text(content.replace("from old", "from replacement"))
    commit(tmp_path)
    labels = {
        "1": [base],
        "3": [f"{base}|test_data.py::test_{n}|run" for n in ["b", "a"]],
        "5": [f"{base}|test_data.py::test_local|run"],
        "8": [f"{base}|test_data.py::test_override|run"],
    }
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            dict(meta=dict(show_contexts=True), files={"transform.py": dict(contexts=labels)})
        )
    )
    result = plan(tmp_path, base, "HEAD", report, ranking="impact")
    assert result["candidates"] == 2
    assert result["observed"] == result["selected"] == 0
    assert result["files"][0]["unobserved"] == [1]
    assert result["impact"] == dict(observed_uses=1, selected_uses=1, skipped=[])
    assert result["picks"] == [
        dict(
            nodeid="test_data.py::test_a",
            new_hits=[],
            other_lines=0,
            new_uses=[dict(path="transform.py", line=3, name="tidy", kind="python")],
        )
    ]
    source.write_text("def invalid(:\n")
    git(tmp_path, "commit", "-qam", "incomplete change")
    skipped = plan(tmp_path, base, "HEAD", report, ranking="impact")
    assert skipped["impact"]["skipped"] == ["transform.py"]
    assert "Import analysis unavailable" in render(skipped)
    assert skipped["selected"] == plan(tmp_path, base, "HEAD", report)["selected"]


def test_impact_finds_real_doctest_after_an_import_is_deleted(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    source = tmp_path / "shop.py"
    examples = (
        'def show(x):\n    """\n    >>> show(list(join([1], [2])))\n    [1, 2]\n    """\n    return x\n'
        'def other(x):\n    """\n    >>> from itertools import chain as join\n'
        '    >>> other(list(join([3])))\n    [3]\n    """\n    return x\n'
        'def changed(x):\n    """\n    >>> changed(list(join([4])))\n    [4]\n    """\n    return x\n'
    )
    source.write_text("from itertools import chain as join\n" + examples)
    base = commit(tmp_path)
    (tmp_path / "baseline.ini").write_text(f"[run]\ncontext = {base}\n")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_"))
    }
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    command = [sys.executable, "-m", "pytest", "-q", "--doctest-modules"]
    subprocess.run(
        [
            *command,
            "-p",
            "pytest_cov.plugin",
            "--cov=shop",
            "--cov-context=test",
            "--cov-config=baseline.ini",
            "--cov-report=",
        ],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    subprocess.run(
        [sys.executable, "-m", "coverage", "json", "--show-contexts"],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    source.write_text(examples.replace("join([4])", "[4]"))
    git(tmp_path, "commit", "-qam", "drop the binding and update one example")
    report = tmp_path / "coverage.json"
    assert not plan(tmp_path, base, "HEAD", report)["picks"]
    result = plan(tmp_path, base, "HEAD", report, ranking="impact")
    assert result["observed"] == result["selected"] == 0
    assert result["impact"] == dict(observed_uses=1, selected_uses=1, skipped=[])
    assert result["picks"][0]["new_uses"] == [
        dict(path="shop.py", line=3, name="join", kind="doctest")
    ]
    assert "Possible doctest use of join" in render(result)
    args = [
        "test-plan",
        "--repo",
        str(tmp_path),
        "--base",
        base,
        "--coverage-json",
        str(report),
        "--ranking",
        "impact",
        "--format",
        "manifest",
    ]
    run = CliRunner().invoke(cli, args)
    assert run.exit_code == 0, run.output
    request = json.loads(run.output)
    assert request["changed_tests"] == [] and request["selectors"] == ["shop.py::shop.show"]
    failed = subprocess.run(
        [*command, *request["selectors"]], cwd=tmp_path, env=env, text=True, capture_output=True
    )
    assert failed.returncode == 1 and "NameError" in failed.stdout


def anchored_change(
    root: Path, before: str, after: str, labels: dict[int, list[str]]
) -> tuple[Path, str, str]:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    git(root, "init", "-q")
    (root / SOURCE).write_text(before)
    (root / "tests/test_shop.py").write_text("raise RuntimeError('never run')\n")
    base = commit(root)
    (root / SOURCE).write_text(after)
    head = commit(root)
    (root / SOURCE).write_text("broken in the checkout")
    report = root / "coverage.json"
    contexts = {line: [f"{base}|{label}" for label in items] for line, items in labels.items()}
    report.write_text(
        json.dumps({"meta": {"show_contexts": True}, "files": {SOURCE: {"contexts": contexts}}})
    )
    return report, base, head


def test_anchor_inside_branch_with_exact_run_only(tmp_path: Path) -> None:
    before = "def total(x):\n    if x:\n        return x\n    return 0\n"
    after = before.replace("return x", "if x < 0:\n            return None\n        return x")
    report, base, head = anchored_change(
        tmp_path,
        before,
        after,
        {
            2: [f"{A}|run"],
            3: [f"{A}|setup", f"{B}|run", f"{C}|teardown", "untracked.py::hidden|run"],
            4: [f"{C}|run"],
        },
    )
    assert not plan(tmp_path, base, head, report, ranking="impact")["picks"]
    result = plan(tmp_path, base, head, report, ranking="anchors")
    assert result["old_lines"] == result["selected"] == result["observed"] == 0
    assert result["added_lines"] == 2
    assert result["picks"] == [dict(nodeid=B, new_hits=[])]
    assert result["anchors"] == dict(
        observed=1,
        selected=1,
        insertions=[
            dict(
                path=SOURCE,
                start=3,
                end=4,
                base_line=3,
                side="next",
                status="observed",
                candidates=1,
                selector=B,
            )
        ],
    )
    assert "Insertion boundaries" in render(result) and "next statement at base line 3" in render(
        result
    )
    cli_result = CliRunner().invoke(
        cli,
        [
            "test-plan",
            "--repo",
            str(tmp_path),
            "--base",
            base,
            "--coverage-json",
            str(report),
            "--ranking",
            "anchors",
            "--format",
            "manifest",
        ],
    )
    assert cli_result.exit_code == 0, cli_result.output
    assert json.loads(cli_result.output) == {
        "schema": "stratum.test-plan.v1",
        "base": base,
        "head": head,
        "changed_tests": [],
        "selectors": [B],
    }


def test_anchor_respects_prefix_coordinates_and_cap(tmp_path: Path) -> None:
    before = "def total():\n    a = 1\n    b = 2\n    c = 3\n    return a+b+c\n"
    after = (
        before.replace("a = 1", "a = 0")
        .replace("c = 3", "b += 1\n    c = 3")
        .replace("return", "a += 1\n    return")
    )
    report, base, head = anchored_change(
        tmp_path, before, after, {2: [f"{C}|run"], 4: [f"{A}|run", f"{B}|run"], 5: [f"{B}|run"]}
    )
    expected = plan(tmp_path, base, head, report, 1, ranking="impact")
    first = plan(tmp_path, base, head, report, 1, ranking="anchors")
    assert first["picks"] == expected["picks"]
    assert first["anchors"]["selected"] == 0 and first["anchors"]["observed"] == 2
    result = plan(tmp_path, base, head, report, 3, ranking="anchors")
    assert [p["nodeid"] for p in result["picks"]] == [C, B]
    assert result["selected"] == 1 and result["anchors"]["selected"] == 2
    assert [(s["start"], s["base_line"]) for s in result["anchors"]["insertions"]] == [
        (4, 4),
        (6, 5),
    ]
    assert result["candidates"] == 3


@pytest.mark.parametrize(
    ("before", "after", "status"),
    [
        ("def f():\n    pass\n", "def f():\n    # comment\n    pass\n", "unsupported"),
        ("def f():\n    return 1\n", "def f():\n    return 1\n    dead()\n", "unsupported"),
        (
            "def f():\n    return (\n        1)\n",
            "def f():\n    return (\n        2 +\n        1)\n",
            "unsupported",
        ),
        ("def f():\n    pass\n", "def f():\n    def nested(): pass\n    pass\n", "unsupported"),
        (
            "def f():\n    pass\n",
            "def f():\n    if False:\n        run()\n    pass\n",
            "unobserved",
        ),
        ("def f():\n    pass\n", "def f():\n    badly broken\n    pass\n", "unavailable"),
        (
            "def f():\n    if a:\n        pass\n    return 1\n",
            "def f():\n    if a:\n        pass\n        check()\n    return 1\n",
            "unsupported",
        ),
    ],
)
def test_anchor_abstentions(tmp_path: Path, before: str, after: str, status: str) -> None:
    report, base, head = anchored_change(
        tmp_path, before, after, {1: [f"{A}|run"], 4: [f"{B}|run"]}
    )
    result = plan(tmp_path, base, head, report, ranking="anchors")
    assert not result["picks"] and result["anchors"]["observed"] == 0
    assert result["anchors"]["insertions"][0]["status"] == status


def test_anchor_trailing_statement_after_prior_assignment(tmp_path: Path) -> None:
    before = "class Cart:\n    async def buy(self):\n        order = create()\n"
    after = before + "        send(order)\n"
    report, base, head = anchored_change(tmp_path, before, after, {3: [f"{B}|run", f"{A}|run"]})
    result = plan(tmp_path, base, head, report, ranking="anchors")
    site = result["anchors"]["insertions"][0]
    assert (site["base_line"], site["side"], site["selector"]) == (3, "previous", A)

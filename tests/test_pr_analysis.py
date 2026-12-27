"""Tests for graph-based PR analysis."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer
from codeatlas.pr_analysis import analyze_changed_files, analyze_pr, render_pr_markdown


def _git(args: list[str], cwd: Path) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@e.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _index(repo: Path, db: Path) -> GraphStore:
    config = CodeAtlasConfig.find_and_load(repo)
    config.graph.db_path = db
    store = GraphStore(db)
    RepoIndexer(config, store).index_full(resolve=True)
    return store


def test_analyze_changed_files_reports_symbols_and_render(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "util.py").write_text("def helper(x: int) -> int:\n    return x + 1\n")
    (repo / "app.py").write_text(
        "from util import helper\n\n\ndef main() -> int:\n    return helper(1)\n"
    )
    store = _index(repo, tmp_path / "graph.db")
    try:
        analysis = analyze_changed_files(store, repo, ["util.py"], base="main", head="HEAD")
    finally:
        store.close()

    names = {s["qualified_name"] for s in analysis.changed_symbols}
    assert "helper" in names
    assert 0.0 <= analysis.risk_score <= 10.0
    md = render_pr_markdown(analysis)
    assert "PR intelligence" in md
    assert "Changed symbols" in md
    assert "Ambiguous matches" not in md


def test_ambiguous_names_do_not_add_downstream_risk_or_hide_missing_tests(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("alpha.py", "beta.py"):
        (repo / name).write_text("def run(): pass\n")
    (repo / "worker.py").write_text("def dispatch(job): job.run()\n")
    (repo / "test_task.py").write_text("def test_job(job): job.run()\n")
    with _index(repo, tmp_path / "graph.db") as store:
        report = analyze_changed_files(store, repo, ["alpha.py", "beta.py"], base="A", head="B")
    data = report.to_dict()
    assert data["impacted"] == [] and data["impacted_file_count"] == 0
    assert data["suggested_tests"] == []
    assert data["ambiguous_dependents"] == [dict(qualified_name="dispatch", file="worker.py")]
    assert data["ambiguous_tests"] == ["test_task.py"]
    assert {s["file"] for s in data["untested_changes"]} == {"alpha.py", "beta.py"}
    assert report.risk_score == 1.6  # Two changed symbols, missing test references, no impact.
    text = render_pr_markdown(report)
    assert "Ambiguous matches" in text and "dispatch" in text and "test_task.py" in text
    assert "Most affected" not in text and "Relevant existing tests" not in text


def test_stronger_evidence_wins_once_per_caller_and_test_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("alpha.py", "beta.py"):
        (repo / name).write_text("def run(): pass\n")
    (repo / "queue.py").write_text("def submit(): pass\n")
    (repo / "worker.py").write_text(
        "from queue import submit\ndef dispatch(job):\n    job.run()\n    submit()\n"
    )
    (repo / "test_task.py").write_text(
        "from queue import submit\ndef test_job(job): job.run()\ndef test_queue(): submit()\n"
    )
    files = ["alpha.py", "beta.py", "queue.py"]
    with _index(repo, tmp_path / "graph.db") as store:
        for order in (files, files[::-1]):
            report = analyze_changed_files(store, repo, order, base="A", head="B")
            assert report.impacted == [dict(qualified_name="dispatch", file="worker.py")]
            assert report.impacted_file_count == 1 and not report.ambiguous_dependents
            assert report.suggested_tests == ["test_task.py"] and not report.ambiguous_tests
            assert {s["file"] for s in report.untested_changes} == {"alpha.py", "beta.py"}
            assert report.risk_score == 2.1
            assert "Ambiguous matches" not in render_pr_markdown(report)


def test_relative_graph_paths_keep_same_file_calls_out_of_impact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    (repo / "shop").mkdir(parents=True)
    (repo / "shop/api.py").write_text("def submit(): pass\ndef main(): submit()\n")
    monkeypatch.chdir(repo)
    with _index(Path("."), tmp_path / "graph.db") as store:
        report = analyze_changed_files(store, repo, ["shop/api.py"], base="A", head="B")
    assert {s["file"] for s in report.changed_symbols} == {"shop/api.py"}
    assert not report.impacted and not report.ambiguous_dependents


def test_analyze_pr_uses_git_range(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(["init"], repo)
    (repo / "auth.py").write_text("def login(u: str) -> str:\n    return u\n")
    _git(["add", "."], repo)
    _git(["commit", "-m", "base"], repo)
    base = _git(["rev-parse", "HEAD"], repo)

    (repo / "auth.py").write_text("def login(u: str) -> str:\n    return u.strip()\n")
    _git(["add", "."], repo)
    _git(["commit", "-m", "change"], repo)

    db = tmp_path / "graph.db"
    _index(repo, db).close()
    analysis = analyze_pr(db, repo, base=base, head="HEAD")
    assert "auth.py" in analysis.changed_files


def test_revision_impact(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(["init"], repo)
    for path, source in {
        "src/shop/api.py": "def total(): return 1\n",
        "src/shop/view.py": "from .api import total as calc\ndef render(): return calc()",
        "src/shop/model.py": "from . import view",
        "tests/test_view.py": "from shop.view import render\ndef test_view(): assert render()",
        "tests/test_api.py": "import shop.api as api\ndef test_total(): assert api.total()",
        "tests/test_model.py": "from shop.model import main",
        "src/other/api.py": "def total(): return 42",
        "src/other/client.py": "from .api import total\ntotal()",
        "src/shop/broken.py": "def invalid(",
        "src/loop/a.py": "import loop.b",
        "src/loop/b.py": "import loop.a",
    }.items():
        file = repo / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(source)
    _git(["add", "."], repo)
    _git(["commit", "-m", "base"], repo)
    base = _git(["rev-parse", "HEAD"], repo)
    api = repo / "src/shop/api.py"
    api.write_text("from . import view\ndef subtotal(): return 1\n")
    _git(["commit", "-am", "change"], repo)
    head = _git(["rev-parse", "HEAD"], repo)
    db = tmp_path / "graph.db"
    _index(repo, db).close()
    api.write_text("def total(): return 0")  # dirty working copy
    report = analyze_pr(db, repo, base="HEAD^", head="HEAD")
    evidence = report.to_dict()["python_impact"]
    assert evidence["base"] == base and evidence["head"] == head
    assert evidence["skipped"] == ["src/shop/broken.py"]
    assert evidence["cycles"] == [["src/shop/api.py", "src/shop/view.py", "src/shop/api.py"]]
    assert evidence["removed"] == [
        dict(
            symbol="shop.api.total",
            source="src/shop/api.py:1",
            references=["src/shop/view.py:2", "tests/test_api.py:2"],
        )
    ]
    assert ["tests/test_view.py", "src/shop/view.py", "src/shop/api.py"] in evidence["tests"]
    assert ["tests/test_api.py", "src/shop/api.py"] in evidence["tests"]
    assert all(p[0] != "tests/test_model.py" for p in evidence["tests"])
    md = render_pr_markdown(report)
    assert "Added cycle" in md and "Possible calls at head" in md and "advisory" in md


def test_deleted_module_and_no_remaining_python(tmp_path: Path) -> None:
    from codeatlas.revision_impact import compare, pin

    _git(["init"], tmp_path)
    api = tmp_path / "api.py"
    api.write_text("def total(): pass")
    client = tmp_path / "ui.py"
    client.write_text("from api import total\ntotal()")
    _git(["add", "."], tmp_path)
    _git(["commit", "-m", "base"], tmp_path)
    base = pin(tmp_path, "HEAD")
    api.unlink()
    _git(["commit", "-am", "delete"], tmp_path)
    head = pin(tmp_path, "HEAD")
    assert compare(tmp_path, base, head, ["api.py"])["removed"] == [
        dict(symbol="api.total", source="api.py:1", references=["ui.py:2"])
    ]
    client.unlink()
    _git(["commit", "-am", "empty"], tmp_path)
    final = pin(tmp_path, "HEAD")
    assert compare(tmp_path, base, final, ["api.py", "ui.py"])["removed"] == []

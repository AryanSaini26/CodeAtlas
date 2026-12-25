"""Graph query paths must work while the indexer owns the writer."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from codeatlas import server
from codeatlas.api import create_app
from codeatlas.cli import cli
from codeatlas.github_app import build_pr_impact_comment
from codeatlas.graph.store import GraphStore
from codeatlas.pr_analysis import analyze_pr


def test_queries_do_not_run_schema_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(server, "_store", None)
    db = Path(".codeatlas/graph.db")
    db.parent.mkdir()
    with (
        GraphStore(db) as writer,
        writer.index_revision(),
        patch.object(GraphStore, "_setup", side_effect=AssertionError("query opened a writer")),
    ):
        result = CliRunner().invoke(cli, ["stats", "--json"])
        assert result.exit_code == 0, result.exception
        assert json.loads(result.output)["files"] == 0
        with server.get_store() as reader:
            assert reader._conn.execute("PRAGMA query_only").fetchone()[0] == 1
            assert json.loads(server.get_graph_stats())["files"] == 0
        with TestClient(create_app(db)) as client:
            assert client.get("/api/v1/stats").json()["files"] == 0
        assert "impact analysis" in build_pr_impact_comment(db, [])
        with patch("codeatlas.pr_analysis.get_git_changed_files_range", return_value=[]):
            assert not analyze_pr(db, tmp_path, "main").changed_files


def test_empty_cli_query_does_not_create_an_index(tmp_path: Path) -> None:
    path = tmp_path / "new" / "graph.db"
    result = CliRunner().invoke(cli, ["stats", "--db", str(path), "--json"])
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output)["files"] == 0
    assert not path.parent.exists()


def test_hosted_api_does_not_open_unused_local_graph(tmp_path: Path) -> None:
    db = tmp_path / "unused" / "graph.db"
    with TestClient(create_app(db, hosted_db_path=tmp_path / "hosted.db")) as client:
        assert client.get("/health").status_code == 200
    assert not db.parent.exists()


@pytest.mark.parametrize("consumer", ["cli", "tool", "resource"])
def test_stats_never_mix_two_revisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, consumer: str
) -> None:
    db = tmp_path / "graph.db"
    (tmp_path / "lib.py").write_text("def example(): pass\n")
    runner = CliRunner()
    assert runner.invoke(cli, ["index", str(tmp_path), "--db", str(db)]).exit_code == 0
    original = GraphStore.get_language_breakdown
    with GraphStore(db) as writer, GraphStore(db, read_only=True) as reader:
        monkeypatch.setattr(server, "_store", reader)

        def publish_between_counts(store: GraphStore) -> dict[str, int]:
            writer.delete_file(str(tmp_path / "lib.py"))
            return original(store)

        with patch.object(GraphStore, "get_language_breakdown", publish_between_counts):
            if consumer == "cli":
                result = runner.invoke(cli, ["stats", "--db", str(db), "--json"])
                assert result.exit_code == 0, result.exception
                before = json.loads(result.output)
            elif consumer == "tool":
                before = json.loads(server.get_graph_stats())
            else:
                before = json.loads(server.graph_summary_resource())
        assert before["files"] == before["symbols"] == 1
        assert before["languages"] == {"python": 1}
        assert sum(before["kinds"].values()) == 1
        assert reader.get_stats()["files"] == 0


def test_mcp_start_before_index_sees_later_commit_and_closes_on_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    db = tmp_path / "new" / "graph.db"
    (tmp_path / "lib.py").write_text("def example(): pass\n")
    monkeypatch.setattr(server, "_store", None)
    monkeypatch.setattr(server, "_semantic", None)
    opened: list[GraphStore] = []

    def run(*, transport: str) -> None:
        reader = server.get_store()
        opened.append(reader)
        assert reader._conn.execute("PRAGMA query_only").fetchone()[0] == 1
        assert reader.get_stats()["files"] == 0
        result = CliRunner().invoke(cli, ["index", str(tmp_path), "--db", str(db)])
        assert result.exit_code == 0, result.exception
        assert reader.get_stats()["files"] == 1
        raise RuntimeError("transport closed")

    with patch.object(server.mcp, "run", run):
        result = CliRunner().invoke(cli, ["serve", "--db", str(db)])
    assert str(result.exception) == "transport closed"
    assert server._store is None
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].get_stats()

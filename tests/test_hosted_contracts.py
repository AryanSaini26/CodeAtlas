"""Regression contracts for hosted and local operation."""

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from codeatlas.api.app import create_app
from codeatlas.git_integration import _check_ref
from codeatlas.github_app import verify_github_signature
from codeatlas.graph.store import GraphStore
from codeatlas.hosted import HostedStore, RepoRegistration, check_repository_source
from codeatlas.server import _validate_limit, get_file_content


def test_production_router(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRATUM_DEV_MODE", raising=False)
    monkeypatch.delenv("STRATUM_ADMIN_TOKEN", raising=False)
    db = tmp_path / "host.db"
    store = HostedStore(db)
    try:
        owner = store.bootstrap_dev()
        repo = store.register_repo(
            RepoRegistration(team_slug="default", name="example", local_path=tmp_path)
        )
        store.create_team(slug="second", name="Second")
        read = store.create_token(
            subject_type="team", subject_id=owner.team.id, name="read", scopes=["hosted:read"]
        )
    finally:
        store.close()
    prefix = "/api/hosted/v1"
    headers = {"Authorization": "Bearer " + read.token}
    with TestClient(create_app(tmp_path / "graph.db", hosted_db_path=db)) as client:
        assert client.get("/api/v1/stats").status_code == 404
        assert client.get("/metrics").status_code == 404
        assert client.get("/health").status_code == 200
        assert len(client.get(prefix + "/teams", headers=headers).json()["teams"]) == 1
        assert (
            client.post(
                prefix + "/teams", headers=headers, json={"slug": "x", "name": "Test"}
            ).status_code
            == 403
        )
        assert client.get(prefix + "/github/setup?installation_id=1").json()["status"] == "pending"
        assert (
            client.get(prefix + "/github/installations", headers=headers).json()["installations"]
            == []
        )
        assert not verify_github_signature(b"{}", None, None)
        with patch("codeatlas.hosted_worker.SyncJobWorker.enqueue") as enqueue:
            route = f"{prefix}/repos/{repo.id}/sync"
            assert client.post(route, headers=headers).status_code == 403
            enqueue.assert_not_called()
            response = client.post(route, headers={"Authorization": "Bearer " + owner.token})
            assert response.status_code == 200
            assert response.json()["status"] == "queued"
            enqueue.assert_called_once_with(repo.id, github_provider_repo_id=None)
        monkeypatch.setenv("STRATUM_ADMIN_TOKEN", "test-operator")
        assert client.get("/metrics").status_code == 401
        assert (
            client.get("/metrics", headers={"X-Stratum-Admin": "test-operator"}).status_code == 200
        )


def test_login_is_bounded_and_single_use_across_connections(tmp_path: Path) -> None:
    a = HostedStore(tmp_path / "h.db")
    b = HostedStore(tmp_path / "h.db")
    try:
        assert a.reserve_login("one", 1, 1)
        assert not b.reserve_login("two", 1, 1)
        assert b.consume_login("one", 2)
        assert not a.consume_login("one", 2)
        assert b.reserve_login("two", 3, 1)
        assert not a.consume_login("two", 604)
    finally:
        a.close()
        b.close()


def test_owner_binding_and_sources(tmp_path: Path) -> None:
    db = HostedStore(tmp_path / "h.db")
    try:
        db.bootstrap_dev()
        db.create_team(slug="other", name="Other")
        db.upsert_github_installation(
            team_slug="default",
            installation_id="12",
            account_login="team",
            account_type="Organization",
        )
        with pytest.raises(PermissionError):
            db.upsert_github_installation(
                team_slug="other",
                installation_id="12",
                account_login="team",
                account_type="Organization",
            )
        check_repository_source("123", "main", "https://github.com/example/sample.git")
        for identifier, branch, remote in [
            ("other", "main", None),
            ("1", "-invalid", None),
            ("1", "main", "https://example.org/team/repo"),
        ]:
            with pytest.raises(ValueError):
                check_repository_source(identifier, branch, remote)
        with pytest.raises(ValueError):
            _check_ref("-invalid")
    finally:
        db.close()


def test_reader_and_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "a #.db"
    with GraphStore(db) as writer, GraphStore(db, read_only=True) as reader:
        assert reader.get_stats() == writer.get_stats()
        with pytest.raises(sqlite3.OperationalError):
            reader.delete_file("example.py")
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("STRATUM_REPO_ROOT", str(root))
    (root / "large").write_bytes(b"x" * ((1 << 20) + 1))
    assert "error" in json.loads(get_file_content("large"))
    assert "error" in json.loads(get_file_content(str(db)))
    assert isinstance(_validate_limit(True), str)

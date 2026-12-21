"""Hold an uncommitted writer at a deterministic boundary while serving requests."""

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from codeatlas.api import create_app
from codeatlas.graph.store import GraphStore


def test_reads_and_duplicate_submissions_during_reindex(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "example.py").write_text("def pending(): pass\n")
    entered, release = threading.Event(), threading.Event()
    original = GraphStore.resolve_imports

    def hold(writer: GraphStore) -> dict[str, int]:
        assert writer.get_stats()["files"] == 1
        entered.set()
        assert release.wait(10)
        return original(writer)

    path = "/api/v1/reindex"
    params = {"repo_path": str(root), "incremental": "false"}
    with TestClient(create_app(tmp_path / "graph.db")) as client, ThreadPoolExecutor(2) as pool:
        with patch.object(GraphStore, "resolve_imports", hold):
            work = pool.submit(client.post, path, params=params)
            try:
                assert entered.wait(5)
                read = pool.submit(client.get, "/api/v1/stats").result(timeout=3)
                assert read.status_code == 200 and read.json()["files"] == 0
                conflict = pool.submit(client.post, path, params=params).result(timeout=3)
                assert conflict.status_code == 409
                assert conflict.headers["Retry-After"] == "1"
            finally:
                release.set()
            assert work.result(timeout=5).status_code == 200
        assert client.get("/api/v1/stats").json()["files"] == 1
        assert client.post(path, params=params).status_code == 200

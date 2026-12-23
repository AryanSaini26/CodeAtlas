import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.graph.snapshot import backup_graph, inspect_graph
from codeatlas.graph.store import GraphStore


def test_live_wal_backup_excludes_uncommitted_data(tmp_path: Path) -> None:
    source = tmp_path / "live #1?.sqlite"
    dest = tmp_path / "snapshot.db"
    with GraphStore(source), closing(sqlite3.connect(source)) as writer:
        insert = "INSERT INTO files(path,language,content_hash) VALUES(?, 'python','sample')"
        writer.execute(insert, ("a.py",))
        writer.commit()
        writer.execute(insert, ("uncommitted.py",))
        assert Path(f"{source}-wal").exists()
        result = CliRunner().invoke(cli, ["backup", "--db", str(source), str(dest)])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["files"] == 1
        writer.commit()
        assert inspect_graph(source)["files"] == 2
    source.unlink()
    assert inspect_graph(dest)["files"] == 1
    with GraphStore(dest) as store:
        assert store.get_stats() == {"files": 1, "symbols": 0, "relationships": 0}


def test_no_clobber_or_partial_result(tmp_path: Path) -> None:
    source, dest = tmp_path / "source", tmp_path / "dest"
    with GraphStore(source):
        with pytest.raises(TimeoutError):
            backup_graph(source, dest, timeout=0)
        assert not dest.exists()
        assert not list(tmp_path.glob(".graph-backup-*"))
        dest.write_bytes(b"existing")
        result = CliRunner().invoke(cli, ["backup", "--db", str(source), str(dest)])
        assert result.exit_code == 1
        assert dest.read_bytes() == b"existing"


@pytest.mark.parametrize("contents", [b"", b"invalid sqlite"])
def test_bad_source_never_repaired_or_published(tmp_path: Path, contents: bytes) -> None:
    source, dest = tmp_path / "broken", tmp_path / "dest"
    source.write_bytes(contents)
    runner = CliRunner()
    result = runner.invoke(cli, ["doctor", "--db", str(source), "--check", "db", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.output)[0]["status"] == "error"
    assert runner.invoke(cli, ["backup", "--db", str(source), str(dest)]).exit_code == 1
    assert source.read_bytes() == contents and not dest.exists()


def test_detects_missing_trigger_without_recreating_it(tmp_path: Path) -> None:
    source = tmp_path / "graph"
    with GraphStore(source), closing(sqlite3.connect(source)) as db:
        db.execute("DROP TRIGGER symbols_fts_update")
        with pytest.raises(ValueError, match="symbols_fts_update"):
            inspect_graph(source)
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='symbols_fts_update'"
        ).fetchone()


def test_rejects_orphans(tmp_path: Path) -> None:
    path = tmp_path / "graph"
    with GraphStore(path), closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute(
            "INSERT INTO relationships(source_id,target_id,kind,file_path) VALUES('a','b','calls','gone.py')"
        )
        db.commit()
        with pytest.raises(ValueError, match="orphan"):
            backup_graph(path, tmp_path / "copy")
        assert not (tmp_path / "copy").exists()


def test_missing_input_not_created(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.OperationalError):
        backup_graph(tmp_path / "absent", tmp_path / "copy")
    assert not list(tmp_path.iterdir())


def test_backup_restores_search_and_detects_fts_drift(tmp_path: Path) -> None:
    path = tmp_path / "graph"
    dest = tmp_path / "usable"
    with GraphStore(path), closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO files(path,language,content_hash) VALUES('a.py','python','test')")
        db.execute(
            """INSERT INTO symbols (id,name,qualified_name,kind,file_path,start_line,start_col,end_line,end_col)
            VALUES('id','walprobe','walprobe','function','a.py',1,1,1,2)"""
        )
        db.commit()
        assert backup_graph(path, dest)["symbols"] == 1
        with closing(sqlite3.connect(dest)) as restored:
            assert restored.execute(
                "SELECT name FROM symbols_fts WHERE symbols_fts MATCH 'walprobe'"
            ).fetchone() == ("walprobe",)
        db.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('delete-all')")
        db.commit()
        with pytest.raises(sqlite3.DatabaseError):
            backup_graph(path, tmp_path / "invalid")
        assert not (tmp_path / "invalid").exists()

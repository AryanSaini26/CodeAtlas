import subprocess
from pathlib import Path

from codeatlas.search.source import rank_source, source_files


def test_text_only_and_literal_queries() -> None:
    files = [("b.py", b"# offline refunds"), ("a.py", b"raise Error('expired')")]
    assert rank_source(files, "expired") == ["a.py"]
    assert rank_source(files, "the and ?") == []
    assert rank_source(files, "expired", 0) == []
    assert rank_source(files, '"; DROP TABLE docs; -- refunds') == ["b.py"]
    assert rank_source(files, "expired offline", 1) in [["a.py"], ["b.py"]]


def test_only_committed_files(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], check=True, cwd=tmp_path)

    git("init", "-q")
    (tmp_path / "a.py").write_bytes(b"original")
    (tmp_path / "alias.py").symlink_to("a.py")
    (tmp_path / "note.md").write_bytes(b"original")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "one")
    (tmp_path / "a.py").write_bytes(b"modified")
    (tmp_path / "b.py").write_bytes(b"private")
    assert list(source_files(tmp_path)) == [("a.py", b"original")]


def test_definition_beats_incidental_comment() -> None:
    docs = [("a.py", b"# memo load_refund here"), ("b.py", b"def load_refund(): pass")]
    assert rank_source(docs, "load_refund")[0] == "b.py"

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli


@pytest.fixture
def project(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=path,
            check=True,
            capture_output=True,
        )

    git("init")
    (path / "src").mkdir()
    (path / "tests").mkdir()
    (path / "src/mathdemo.py").write_text("def scale(x):\n    return x\n")
    (path / "tests/test_math.py").write_text(
        "from mathdemo import scale\nimport pytest\n"
        "def test_a():assert scale(0)==0\n"
        "def test_b():assert scale(1)==2\n"
        "def test_skip():pytest.skip('demo')\n"
    )
    git("add", ".")
    git("commit", "-m", "base")
    (path / "src/mathdemo.py").write_text(
        "def scale(x):\n    if x:\n        return 2*x\n    return x\n"
    )
    git("commit", "-am", "head")
    return path


def run(
    repo: Path, out: Path, early: str = "tests/test_math.py::test_a", *args: str
) -> tuple[int, str]:
    r = CliRunner().invoke(
        cli,
        [
            "capture-patch",
            "--repo",
            str(repo),
            "--base",
            "HEAD^",
            "--out",
            str(out),
            "--source",
            "src",
            "--early",
            early,
            "--reference",
            "tests",
            *args,
        ],
    )
    return r.exit_code, r.output


def test_reproducible_pair(project: Path, tmp_path: Path) -> None:
    # The audit must describe HEAD, even with uncommitted changes.
    (project / "src/mathdemo.py").write_text("raise RuntimeError('wrong version')")
    out = tmp_path / "results"
    code, text = run(project, out)
    assert code == 0, text
    assert "Python patch coverage" in text and "Full · 2 passed, 1 skipped" in text
    manifest = json.loads((out / "capture.json").read_text())
    result = json.loads((out / "patch.json").read_text())
    assert manifest["head"] == result["head"]
    assert result["counts"]["branches"]["full_only"] == 1
    assert manifest["runs"]["early"]["passed"] == 1
    assert (
        manifest["runs"]["full"]["report_sha256"]
        == hashlib.sha256((out / "full.json").read_bytes()).hexdigest()
    )
    assert run(project, out)[0] != 0
    assert "wrong version" in (project / "src/mathdemo.py").read_text()


@pytest.mark.parametrize(
    "bad", ["../tests", "-k", "tests/test_math.py::test_missing", "tests/test_math.py::test_skip"]
)
def test_no_manifest_on_invalid_selection(project: Path, tmp_path: Path, bad: str) -> None:
    out = tmp_path / "failed"
    assert run(project, out, bad)[0] != 0
    assert not (out / "capture.json").exists()


def test_gap_returns_a_reviewable_packet(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "gaps"
    (project / "src/extra.py").write_text("def missed():\n    return 1\n")
    subprocess.run(["git", "add", "."], cwd=project, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-m",
            "unvisited",
        ],
        cwd=project,
        check=True,
    )
    code, text = run(project, out, "tests/test_math.py::test_a", "--fail-on-gap")
    assert code == 1, text
    assert (out / "capture.json").is_file()
    assert json.loads((out / "patch.json").read_text())["has_gaps"]


def test_check_validates_head_without_collecting_or_writing(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from codeatlas import capture_patch

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("preflight started a test")

    monkeypatch.setattr(capture_patch, "_command", forbidden)
    out = tmp_path / "packet"
    code, message = run(project, out, "tests/test_math.py::test_not_collected", "--check")
    assert code == 0, message
    assert "2 Python files" in message and "No tests ran" in message
    assert not out.exists()
    (project / "tests/local.py").touch()
    code, message = run(project, out, "tests/local.py", "--check")
    assert code == 2 and "tests/local.py" in message
    assert not out.exists()


def test_bad_reference_rejected_before_early_execution(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "packet"
    code, message = run(project, out, "tests/test_math.py", "--reference", "missing")
    assert code == 2 and "missing" in message
    assert not out.exists()


def test_preflight_preserves_existing_output(project: Path, tmp_path: Path) -> None:
    code, message = run(project, tmp_path, "tests", "--check")
    assert code == 2 and "new evidence directory" in message


@pytest.mark.parametrize(
    ("filename", "content", "expected"),
    [
        (".gitattributes", "src/mathdemo.py export-ignore\n", "absent from Git archive"),
        ("src/readme.txt", "Documentation only\n", "No Python files in source directory"),
    ],
)
def test_preflight_detects_incomplete_source_tree(
    project: Path, tmp_path: Path, filename: str, content: str, expected: str
) -> None:
    if filename.endswith(".txt"):
        (project / "src/mathdemo.py").unlink()
    else:
        (project / "src/kept.py").write_text("value = 42\n")
    (project / filename).write_text(content)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-m",
            "archive fixture",
        ],
        cwd=project,
        check=True,
    )
    out = tmp_path / "packet"
    code, message = run(project, out, "tests", "--check")
    assert code == 2 and expected in message, message
    assert not out.exists()

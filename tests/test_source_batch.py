import json
import subprocess
from pathlib import Path

from click.testing import CliRunner

from codeatlas.search.source import rank_source, rank_sources


def test_batch_uses_one_snapshot() -> None:
    files = [("a.py", b"def get_user(): pass"), ("b.py", b"# access get_user")]
    issues = ["get_user", "", "the AND", "access", "missing", "get_user"]
    rows = rank_sources(iter(files), issues, 1)
    assert rows == [rank_source(files, query, 1) for query in issues]
    assert rows[0] == ["a.py"]
    assert rows[3] == ["b.py"]
    rows[0].clear()
    assert rows[-1] == ["a.py"]
    assert rank_sources(files, [], 2) == []
    assert rank_sources(files, issues, 0) == [[] for _ in issues]
    assert rank_sources(files, ["", "or"]) == [[], []]


def test_batch_cli(tmp_path: Path) -> None:
    from codeatlas.cli import cli

    def git(*args: str) -> None:
        subprocess.run(["git", *args], check=True, cwd=tmp_path)

    git("init", "-q")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/module.py").write_text("def calculate_fee(): pass")
    (tmp_path / "lib/test_fee.py").write_text("def calculate_fee(): pass")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "one")
    (tmp_path / "lib/module.py").write_text("changed")
    runner = CliRunner()
    opts = ["locate-batch", "--root", str(tmp_path), "--source-only"]
    result = runner.invoke(cli, opts, input="calculate_fee\n\nchanged\ncalculate_fee")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == [["lib/module.py"], [], [], ["lib/module.py"]]
    for bad in ["a\n" * 257, "a" * 4097]:
        assert runner.invoke(cli, opts, input=bad).exit_code == 2

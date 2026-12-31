import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.rank_history import _diagnose, _index, _trial, trace
from codeatlas.search.source import rank_sources

TARGET = "pkg/main.py"
OTHER = "pkg/other.py"
SHORT = b"def metric(): pass\n"
LONG = SHORT + b"# " + b"filler " * 500 + b"\n"


def commit(repo: Path, text: bytes, extra: bytes = b"metric\n") -> str:
    (repo / TARGET).write_bytes(text)
    (repo / OTHER).write_bytes(extra)
    subprocess.run(["git", "add", "pkg"], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "test",
            "--allow-empty",
        ],
        cwd=repo,
        check=True,
    )
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "pkg").mkdir()
    commit(tmp_path, SHORT)
    return tmp_path


def test_recovered_loss_and_one_edit_replay(repo):
    changed = commit(repo, LONG, b"metric\n# other\n")
    commit(repo, LONG, b"metric\n# other\n")
    commit(repo, SHORT)
    (repo / TARGET).write_text("uncommitted")
    dest = repo / "history.json"
    result = CliRunner().invoke(
        cli,
        [
            "rank-history",
            "HEAD~3",
            "HEAD",
            "--repo",
            str(repo),
            "--query",
            "metric",
            "--out",
            str(dest),
            "--fail-on-drop",
        ],
    )
    assert result.exit_code == 1, result.output
    data = json.loads(dest.read_bytes())
    assert data["commits"][1] == changed
    assert data["traces"] == [dict(name="metric", path=TARGET, states="+--+")]
    assert data["leaders"] == [TARGET, OTHER, OTHER, TARGET]
    assert data["replay"] == dict(
        changed=2,
        skip=None,
        files=[dict(path=TARGET, top=TARGET), dict(path=OTHER, top=OTHER)],
        edits=[dict(start=2, count=1, oldStart=2, oldCount=0, mentions=False, top=TARGET)],
    )
    assert "filler" not in dest.read_text()
    assert (repo / TARGET).read_text() == "uncommitted"


def test_duplicate_move_or_deletion_breaks_continuity(repo):
    commit(repo, SHORT, SHORT)
    commit(repo, b"", SHORT)
    commit(repo, b"")
    commit(repo, LONG)
    commit(repo, SHORT)
    report = trace(repo, "HEAD~5", "HEAD")
    assert report["traces"][0]["states"] == "+???-+"
    assert report["replay"] is None
    result = CliRunner().invoke(
        cli, ["rank-history", "HEAD~5", "HEAD", "--repo", str(repo), "--fail-on-drop"]
    )
    assert result.exit_code == 2
    assert "1 with gaps" in result.output


def test_reject_incomplete_or_ambiguous_baselines(repo):
    commit(repo, SHORT)
    for base, head, args in [
        ("HEAD", "HEAD~1", []),
        ("HEAD", "HEAD", []),
        ("--helpful", "HEAD", []),
        ("HEAD~1", "HEAD", ["--query", "unknown"]),
        ("HEAD~1", "HEAD", ["--query", "metric", "--query", "metric"]),
    ]:
        result = CliRunner().invoke(
            cli, ["rank-history", "--repo", str(repo), *args, "--", base, head]
        )
        assert result.exit_code == 2
    result = CliRunner().invoke(
        cli, ["rank-history", "HEAD~1", "HEAD", "--repo", str(repo), "--fail-on-drop"]
    )
    assert result.exit_code == 0 and '"states":"++"' in result.output


def test_savepoint_trials_match_independent_rebuilds():
    files = {TARGET: LONG, OTHER: b"metric", "pkg/more.py": b"# filler"}
    with closing(sqlite3.connect(":memory:")) as db:
        _index(db, files)
        for path, content in [
            (OTHER, None),
            (TARGET, SHORT),
            (TARGET, b""),
            (OTHER, SHORT),
            (TARGET, LONG),
            ("pkg/added.py", b"metric"),
            (OTHER, b"metric metric"),
        ]:
            expected = files.copy()
            if content is None:
                expected.pop(path)
            else:
                expected[path] = content
            leader = rank_sources(expected.items(), ["metric"], limit=1)[0][0]
            if content == b"" or (path == OTHER and content == SHORT):
                leader = None
            assert _trial(db, "metric", TARGET, path, content) == leader


def test_joint_restore_matches_new_indexes():
    base = {TARGET: SHORT, OTHER: b"metric"}
    current = {TARGET: LONG, OTHER: b"metric " * 7, "pkg/new.py": b"# extra"}
    replay = _diagnose(base, current, "metric", TARGET)
    assert all(row["top"] != TARGET for row in replay["files"])
    assert len(replay["pairs"]) == 3
    paths = sorted(current)
    for pair in replay["pairs"]:
        trial = current.copy()
        for i in (pair["left"], pair["right"]):
            path = paths[i]
            if path in base:
                trial[path] = base[path]
            else:
                del trial[path]
        assert pair["top"] == rank_sources(trial.items(), ["metric"], limit=1)[0][0]
    wins = [p for p in replay["pairs"] if p["top"] == TARGET]
    assert wins == [dict(left=0, right=2, top=TARGET)]


def test_synthetic_history_matches_recorded_example(repo):
    (repo / "pkg/new.py").write_bytes(b"# extra")
    commit(repo, LONG, b"metric " * 7)
    result = trace(repo, "HEAD~1", "HEAD")
    source = (Path(__file__).parents[1] / "docs/rollout/history.js").read_text()
    example = json.loads(source.split("searchHistories.paired = ", 1)[1].split(";", 1)[0])
    # Fixture commit metadata depends on the local author date.
    assert len(example.pop("commits")) == len(result.pop("commits")) == 2
    assert example == result


def test_pair_trials_are_bounded():
    base = {TARGET: SHORT}
    files = {**base, **{f"new/{i}.py": b"metric " * 20 for i in range(8)}}
    replay = _diagnose(base, files, "metric", TARGET)
    assert len(replay["pairs"]) == 28
    assert not any(p["top"] == TARGET for p in replay["pairs"])
    files["new/8.py"] = b"metric " * 20
    assert "pairs" not in _diagnose(base, files, "metric", TARGET)


def test_replay_limits_are_explicit():
    base = {TARGET: SHORT, OTHER: b"metric"}

    def skip(current):
        return _diagnose(base, current, "metric", TARGET)["skip"]

    assert skip({**base, **{f"new/{i}.py": b"" for i in range(17)}}) == "file-limit"
    assert skip({**base, TARGET: LONG + b"\n" * 4000}) == "size-limit"
    assert skip({**base, TARGET: LONG + b" " * 270000}) == "size-limit"
    assert (
        skip({TARGET: LONG, OTHER: b"metric metric metric metric metric metric metric\n"})
        == "no-single-file"
    )


def test_recorded_public_histories():
    payload = (Path(__file__).parents[1] / "docs/rollout/histories.js").read_text()
    projects = json.loads(payload.split(" = ", 1)[1].rstrip(";\n"))
    for key, name, start, duration, edits, line, count in [
        ("humanize", "metric", 21, 28, 5, 40, 26),
        ("toolz", "keywords", 10, 42, 11, 860, 50),
    ]:
        data = projects[key]
        assert len(set(data["commits"])) == 65
        assert data["focus"] == name
        row = next(t for t in data["traces"] if t["name"] == name)
        assert row["states"] == "+" * start + "-" * duration + "+" * (65 - start - duration)
        assert len(data["replay"]["edits"]) == edits
        works = [op for op in data["replay"]["edits"] if op["top"] == row["path"]]
        assert [(op["start"], op["count"]) for op in works] == [(line, count)]

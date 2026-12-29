import itertools
import json
import random
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.fingerprint import CASES, distances, minimum, verify
from codeatlas.rollout import analyze


def examples():
    payload = (Path(__file__).parents[1] / "docs/rollout/releases.js").read_text()
    return json.loads(payload.split(" = ", 1)[1].rstrip(";\n"))


def test_minimum_against_brute_force():
    rng = random.Random(15103)
    for count in range(1, 9):
        for errors in (0, 1):
            for _ in range(8):
                rows = [[[str(rng.randrange(4))] for _ in range(4)] for _ in range(count)]
                expected = next(
                    (
                        idx
                        for n in range(count + 1)
                        for idx in itertools.combinations(range(count), n)
                        if min(distances([rows[i] for i in idx])) > 2 * errors
                    ),
                    (),
                )
                assert minimum(rows, errors) == expected


def test_every_substitution_preserves_best_case_but_blocks_clean_gate():
    changed = 0
    for k, item in examples().items():
        data = item["example"]
        rows = data["ranks"]
        assert item["pool"] == 312 and len(rows) == {"1": 6, "2": 4, "3": 3}[k]
        for i, name in enumerate(CASES):
            build = {"commit": data["commits"][i // 2], "scorer": "weighted" if i % 2 else "plain"}
            hit = [r[i] for r in rows]
            run = dict(data, observed=hit, build=build)
            assert verify(run)["ready"]
            assert not verify(dict(run, build=None))["ready"]
            for q, row in enumerate(rows):
                for answer in row:
                    if answer == hit[q]:
                        continue
                    observed = hit.copy()
                    observed[q] = answer
                    result = verify(dict(run, observed=observed))
                    assert result["matches"] == [name] and result["status"] == "conflict"
                    assert not result["ready"]
                    changed += 1
        outside = verify(dict(run, build=item["unplanned"]))
        assert (
            outside["status"] == "consistent"
            and outside["reported"] == "outside"
            and not outside["ready"]
        )
    assert changed == 122


def test_rank_order_and_uncertainty(tmp_path):
    data = examples()["3"]["example"]
    ranks = data["ranks"]
    assert sorted(ranks[0][0]) == sorted(ranks[0][1]) and ranks[0][0] != ranks[0][1]
    assert verify(data)["status"] == "incomplete"
    data["observed"] = [r[i] for i, r in enumerate(ranks)]
    assert verify(data)["status"] == "inconsistent"
    data["observed"] = [r[3] for r in ranks]
    assert verify(data)["matches"] == ["both"]
    data["build"] = {"commit": data["commits"][1], "scorer": "plain"}
    assert not verify(data)["ready"]
    path = tmp_path / "test.json"
    cmd = ["rollout", str(path), "--expect", "both"]
    for build, expected in [
        (None, 2),
        (data["build"], 2),
        ({"commit": data["commits"][1], "scorer": "weighted"}, 0),
    ]:
        path.write_text(json.dumps(dict(data, build=build)))
        assert CliRunner().invoke(cli, cmd).exit_code == expected


@pytest.mark.parametrize(
    "key,value",
    [
        ("errors", True),
        ("depth", False),
        ("depth", 6),
        ("commits", ["a" * 40] * 2),
        ("queries", ["a"] * 3),
        ("queries", ["a", "b", "\x00"]),
        ("ranks", [[[]] * 4] * 3),
        ("observed", [["dup", "dup"], None, None]),
        ("observed", [[3], None, None]),
        ("observed", [["a"] * 6, None, None]),
        ("observed", ["word", None, None]),
        ("build", {"commit": "x", "scorer": "plain"}),
        ("build", []),
        ("extra", "label"),
    ],
)
def test_malformed(key, value):
    data = examples()["3"]["example"]
    data[key] = value
    with pytest.raises(ValueError):
        analyze(json.dumps(data).encode())


def test_collect_fresh_rankings(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=Example", "-c", "user.email=test@example.org", *args],
            cwd=repo,
            check=True,
            capture_output=True,
        )

    git("init")
    pkg = repo / "pkg"
    pkg.mkdir()
    for version in ("old", "new"):
        (pkg / f"declarations_{version}.py").write_text(
            "def choose_route(): pass\n" + "# filler\n" * 16
        )
        (pkg / f"body_{version}.py").write_text("# choose_route choose_route\n" + "# filler\n" * 15)
        if version == "new":
            for f in pkg.glob("*_old.py"):
                f.unlink()
        git("add", ".")
        git("commit", "-m", version)
    runner = CliRunner()
    path = tmp_path / "result.json"
    args = ["fingerprint", "HEAD^", "HEAD", "--repo", str(repo), "--out", str(path)]
    assert runner.invoke(cli, args).exit_code == 1
    qs = tmp_path / "terms.txt"
    qs.write_text("choose_route\n")
    cmd = [*args, "--queries", str(qs), "--errors", "0"]
    result = runner.invoke(cli, cmd)
    assert result.exit_code == 0, result.output
    assert runner.invoke(cli, cmd).exit_code == 1
    assert (
        runner.invoke(
            cli, ["fingerprint", "HEAD", "HEAD", "--repo", str(repo), "--out", str(path)]
        ).exit_code
        == 1
    )
    assert analyze(path.read_bytes())["status"] == "incomplete"
    for i, case in enumerate(CASES):
        out = tmp_path / f"{case}.json"
        observe = [
            "observe-search",
            str(path),
            "--repo",
            str(repo),
            "--ref",
            "HEAD" if i > 1 else "HEAD^",
            "--scorer",
            "weighted" if i % 2 else "plain",
            "--out",
            str(out),
        ]
        assert runner.invoke(cli, observe).exit_code == 0
        assert runner.invoke(cli, ["rollout", str(out), "--expect", case]).exit_code == 0
    path.write_text('{"format":true,"format":false}')
    assert runner.invoke(cli, observe).exit_code == 1
    qs.write_text("foo\nfoo")
    assert runner.invoke(cli, cmd).exit_code == 1


def test_existing_service_export(tmp_path):
    runner = CliRunner()
    capture = examples()["3"]["example"]
    pool = {k: capture[k] for k in ["depth", "commits", "queries", "ranks"]}
    pool["format"] = "stratum.rankings.v1"
    copy = {
        **pool,
        "queries": [*pool["queries"], "duplicate partition"],
        "ranks": [*pool["ranks"], pool["ranks"][1]],
    }
    src = tmp_path / "pool.json"
    out = tmp_path / "plan.json"
    src.write_text(json.dumps(copy))
    args = ["select-probes", str(src), "--out", str(out)]
    result = runner.invoke(cli, args)
    assert result.exit_code == 0 and "3 of 4" in result.output
    assert json.loads(out.read_text()) == capture
    out.unlink()
    for key, value in (
        ("queries", ["a"] * 513),
        ("depth", 0),
        ("ranks", [{}, [], []]),
        ("format", "wrong"),
        ("commits", []),
    ):
        src.write_text(json.dumps({**pool, key: value}))
        assert runner.invoke(cli, args).exit_code == 1
        assert not out.exists()

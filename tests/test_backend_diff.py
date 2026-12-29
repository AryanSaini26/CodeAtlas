"""End-to-end marker migration, merge parents and opt-in pytest evidence."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from codeatlas.backend_diff import compare, render
from codeatlas.backend_probe import SCHEMA, Recorder
from codeatlas.backend_runs import Run, read_runs
from codeatlas.backend_source import cases
from codeatlas.cli import cli

BACKENDS = ("rust=skip_rust", "python")
F = "test_render [A].py"
A, B = F + "::test_domain", F + "::test_file"


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=Unit", "-c", "user.email=unit@example.org", *args],
        cwd=repo,
        text=True,
    ).strip()


def commit(repo: Path, text: str) -> str:
    (repo / F).write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "snapshot")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def history(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    # Static analysis must not execute imports or depend on the working tree.
    prefix = "raise ImportError('do not run')\n"
    skip = "@pytest.mark.skip_rust\n"
    one = "async def test_domain(): pass\n"
    two = "def test_file(): pass\n"
    commit(root, prefix + skip + two)
    commit(root, prefix + skip + one + two)
    commit(root, prefix + one + skip + two)
    (root / F).write_text("invalid python")
    return root


def test_backends_and_parents(history: Path) -> None:
    report = compare(history, "HEAD~2", "HEAD", BACKENDS, peer="HEAD~1")
    assert report["jobs"] == [
        dict(backend="rust", stage="collect", selectors=[A, B]),
        dict(backend="python", stage="collect", selectors=[A]),
    ]
    domain, local, _, pyfile = report["rows"]
    assert domain["changes"] == {"base": "added", "peer": "enabled"}
    assert local["changes"] == {"base": "unchanged", "peer": "excluded"}
    assert local["markers"] == dict(base=["skip_rust"], peer=[], head=["skip_rust"])
    assert local["states"] == dict(base="skipped", peer="eligible", head="skipped")
    assert pyfile["action"] == "none"
    assert len(report["sources"]["base"][F]) == 40
    assert "peer enabled" in render(report)
    reverse = compare(history, "HEAD", "HEAD~1", BACKENDS)
    assert reverse["rows"][0]["changes"] == {"base": "excluded"}
    assert reverse["rows"][2]["action"] == "none"
    removed = compare(history, "HEAD", "HEAD~2", BACKENDS)
    assert removed["rows"][0]["action"] == "review removal"
    assert not removed["jobs"]
    opts = [
        "backend-diff",
        "--repo",
        str(history),
        "--base",
        "HEAD~2",
        "--peer",
        "HEAD~1",
        "--backend",
        BACKENDS[0],
        "--backend",
        BACKENDS[1],
        "--file",
        F,
    ]
    assert json.loads(CliRunner().invoke(cli, opts + ["--format", "json"]).output) == report
    assert CliRunner().invoke(cli, opts).output.strip() == render(report)


def test_parametrized_and_inherited_rules(history: Path) -> None:
    commit(
        history,
        """
import pytest
pytestmark = [pytest.mark.slow_arm]
@pytest.mark.skip_python
class TestMedia:
    @pytest.mark.parametrize("size", [pytest.param(1, id="tiny", marks=pytest.mark.skip_rust),
                                     pytest.param(2, id="full")])
    def test_scale(self,size): pass

    @pytest.mark.parametrize("values",[1,2],ids=["a","b"])
    def test_explicit(self,values): pass

@pytest.mark.parametrize("values",get_cases())
def test_dynamic(values): pass

@opaque
def test_opaque(): pass

@pytest.mark.skipif(SYS_CHECK)
def test_conditional(): pass

@pytest.mark.skipif(True, reason="unsupported")
def test_skip(): pass

@pytest.mark.skipif(False, reason="supported")
def test_ok(): pass

@pytest.mark.xfail
def test_expected(): pass

def test_maybe():
    if should_skip(): pytest.skip()
""",
    )
    result = compare(
        history, "HEAD~1", "HEAD", ("rust=skip_rust", "python=skip_python", "arm=slow_arm")
    )

    def states(backend: str) -> dict[str, str]:
        return {
            r["node"].split("::")[-1]: r["states"]["head"]
            for r in result["rows"]
            if r["backend"] == backend
        }

    rust = states("rust")
    assert rust["test_scale[tiny]"] == "skipped" and rust["test_scale[full]"] == "eligible"
    assert rust["test_explicit[a]"] == rust["test_explicit[b]"] == "eligible"
    assert states("python")["test_scale[full]"] == "skipped"
    assert states("arm")["test_ok"] == "skipped"
    assert rust["test_skip"] == "skipped" and rust["test_ok"] == "eligible"
    assert all(
        rust[f"test_{name}"] == "unknown"
        for name in ("dynamic", "opaque", "conditional", "expected", "maybe")
    )


@pytest.mark.parametrize(
    "value", ["[]", "[1]", "[case()]", "[1,2], ids=['a']", "[1,2], ids=['a','a']"]
)
def test_uncertain_parameters(value: str) -> None:
    tree = ast.parse(f'@pytest.mark.parametrize("n",{value})\ndef test_name(n): pass')
    assert cases(F, tree, set())[F + "::test_name"].state(frozenset()) == "unknown"


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"specs": ()}, "1 to 16"),
        ({"specs": ("rust", "rust")}, "distinct"),
        ({"specs": ("rust=skipif",)}, "custom"),
        ({"files": ("../x.py",)}, "relative"),
        ({"files": ("missing.py",)}, "missing"),
        ({"files": tuple(f"{n}.py" for n in range(129))}, "128"),
        ({"environment": "unsafe\n"}, "environment"),
        ({"base": "HEAD"}, "No changed"),
    ],
)
def test_invalid_inputs(history: Path, extra: dict[str, Any], message: str) -> None:
    kwargs: dict[str, Any] = dict(base="HEAD~1", head="HEAD", specs=BACKENDS)
    with pytest.raises(ValueError, match=message):
        compare(history, **{**kwargs, **extra})


def test_invalid_modules(history: Path) -> None:
    for source, message in [
        ("broken(", "syntax"),
        ("x=2", "test/backend"),
        ("def test_a(): pass\ndef test_a(): pass", "Duplicate"),
        ("#" * 524289, "512"),
    ]:
        commit(history, source)
        result = CliRunner().invoke(
            cli,
            [
                "backend-diff",
                "--repo",
                str(history),
                "--base",
                "HEAD",
                "--file",
                F,
                "--backend",
                "cpu",
            ],
        )
        assert result.exit_code == 1 and message in result.output


def test_probe(tmp_path: Path) -> None:
    repo = tmp_path / "owner"
    repo.mkdir()
    git(repo, "init", "-q")
    commit(repo, "def test_file(): pass")
    rev = commit(
        repo,
        "import pytest\ndef test_domain(): pass\n@pytest.mark.skip(reason='other')\ndef test_file(): pass\n",
    )

    def run(path: Path, *opts: str, expect: int = 0) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-p",
                "codeatlas.backend_probe",
                "--stratum-backend",
                "cpu",
                "--stratum-environment",
                "env1",
                "--stratum-run",
                "build5",
                "--stratum-log",
                str(path),
                *opts,
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "PYTEST_ADDOPTS": "",
            },
        )
        assert proc.returncode == expect, proc.stderr + proc.stdout

    collect = tmp_path / "collect.json"
    log = tmp_path / "real.json"
    run(collect, "--collect-only")
    plan = compare(repo, "HEAD~1", rev, ("cpu",), logs=(collect,), environment="env1")
    assert plan["jobs"] == [dict(backend="cpu", stage="run", selectors=[A, B])]
    run(log)
    data = json.loads(log.read_text())
    assert data["checks"] == {A: ["passed"], B: ["skipped"]}
    observed = compare(repo, "HEAD~1", rev, ("cpu",), logs=(log,), environment="env1")
    assert [r["action"] for r in observed["rows"]] == ["observed", "review skip"]
    assert not observed["jobs"] and "build5" in render(observed)
    run(log, expect=4)
    (repo / F).write_text("def test_other(): pass")
    run(tmp_path / "dirty.json", expect=4)


def test_partial_runs(history: Path, tmp_path: Path) -> None:
    rev = git(history, "rev-parse", "HEAD")
    data = {
        "schema": SCHEMA,
        "revision": rev,
        "backend": "rust",
        "environment": "linux",
        "exit": 0,
        "run": "ci8",
        "checks": {A: ["passed"]},
        "shard": "1/2",
    }
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text(json.dumps(data))
    b.write_text(json.dumps(dict(data, shard="2/2", checks={B: ["passed"]})))
    first = compare(history, "HEAD~1", rev, BACKENDS, logs=(a,), environment="linux")
    assert first["rows"][0]["result"] == "partial"
    assert first["runs"]["rust"]["missing"] == [2]
    full = compare(history, "HEAD~1", rev, BACKENDS, logs=(a, b), environment="linux")
    assert full["rows"][1]["action"] == "review rule"
    with pytest.raises(ValueError, match="distinct"):
        read_runs((a, a), rev, {"rust"}, "linux")
    for bad in [
        dict(schema=1),
        dict(backend=[]),
        dict(revision="old"),
        dict(environment="new"),
        dict(shard="3/2"),
        dict(run="other"),
        dict(checks=[]),
        dict(checks={A: ["impossible"]}),
        {},
    ]:
        b.write_text(json.dumps({**data, "shard": "2/2", **bad}))
        with pytest.raises(ValueError):
            read_runs((a, b), rev, {"rust"}, "linux")
    a.write_text("[")
    with pytest.raises(ValueError, match="JSON"):
        read_runs((a,), rev, {"rust"}, "linux")
    run = Run("ci", 1, {1}, {A: ["rerun", "passed"], B: ["failed"]})
    assert run.result(A) == "retry" and run.result(B) == "failed"


def test_probe_events(tmp_path: Path) -> None:
    from types import SimpleNamespace

    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    commit(repo, "def test_x():pass")
    opts = SimpleNamespace(
        stratum_log=str(tmp_path / "log"),
        stratum_run="ci",
        stratum_backend="cpu",
        stratum_environment="mac",
        stratum_shard="1/1",
    )
    rec = Recorder(SimpleNamespace(option=opts, rootpath=repo))
    rec.pytest_collection_finish(SimpleNamespace(items=[SimpleNamespace(nodeid=A)]))
    rec.pytest_runtest_logreport(SimpleNamespace(nodeid=A, when="setup", passed=True))
    rec.pytest_runtest_logreport(
        SimpleNamespace(nodeid=B, when="call", passed=False, wasxfail="expected")
    )
    rec.pytest_sessionfinish(None, 0)
    assert json.loads((tmp_path / "log").read_text())["checks"] == {A: [], B: ["xfail"]}


@pytest.mark.parametrize(
    ("old", "new", "usage", "warnings"),
    [
        ("list[tuple[str,int]]", "list[Record]", "for key,index in items(): pass", 1),
        ("list[tuple[str,int]]", "list[tuple[str,str]]", "for key,index in items(): pass", 0),
        ("tuple[str,int]", "Record", "key,index = items()", 1),
        ("tuple[str,int]", "Record", "key,*index = items()", 0),
        ("tuple[str,...]", "Record", "key,index = items()", 0),
        ("tuple[str,int]", "Record", "key,index = something()", 0),
        ("list[tuple[int,int]]", "list[Record]", "result=[x for x,y in items()]", 1),
    ],
)
def test_real_two_parent_merge(
    tmp_path: Path, old: str, new: str, usage: str, warnings: int
) -> None:
    git(tmp_path, "init", "-q")
    provider = tmp_path / "fetch.py"
    provider.write_text(f"def rows() -> {old}: ...")
    commit(tmp_path, "# fixture")
    git(tmp_path, "checkout", "-qb", "producer")
    provider.write_text(f"def rows() -> {new}: ...")
    git(tmp_path, "commit", "-qam", "api change")
    git(tmp_path, "checkout", "-qb", "caller", "HEAD~1")
    (tmp_path / "report.py").write_text("from fetch import rows as items\n" + usage)
    git(tmp_path, "add", "report.py")
    git(tmp_path, "commit", "-qm", "new caller")
    git(tmp_path, "merge", "--no-ff", "-qm", "candidate", "producer")
    opts = ["merge-contracts", "--repo", str(tmp_path), "--base", "HEAD^1", "--peer", "HEAD^2"]
    result = CliRunner().invoke(cli, opts + ["--format", "json"])
    items = json.loads(result.output)["warnings"]
    assert len(items) == warnings
    message = CliRunner().invoke(cli, opts).output
    if items:
        assert items[0]["consumer_parent"] == "base"
        assert "report.py:2" in message and "fetch.py:1" in message
        swapped = CliRunner().invoke(
            cli, opts[:3] + ["--base", "HEAD^2", "--peer", "HEAD^1", "--format", "json"]
        )
        assert json.loads(swapped.output)["warnings"][0]["consumer_parent"] == "peer"
    else:
        assert "No matching" in message


def test_fixture_names_and_callable_guards() -> None:
    tree = ast.parse("""import pytest
@pytest.fixture()
def test_fixture(): pass
def test_only(): pass
""")
    assert list(cases(F, tree, set())) == [F + "::test_only"]


def test_symlink_rejected(history: Path) -> None:
    link = history / "test_link.py"
    link.symlink_to(F)
    git(history, "add", str(link))
    git(history, "commit", "-qm", "include symlink")
    with pytest.raises(ValueError, match="regular"):
        compare(history, "HEAD~1", "HEAD", BACKENDS)

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.downstream import (
    STRATEGIES,
    Evidence,
    Policy,
    load,
    plan,
    render,
    replay,
    trace_calls,
)

CASES = Path(__file__).resolve().parents[1] / "benchmarks" / "downstream"


def fixture(family: str = "httpx"):
    folder = CASES / family
    return (
        Policy.model_validate(load(folder / "policy.json")),
        Evidence.model_validate(load(folder / "base.json")),
        Evidence.model_validate(load(folder / "candidate.json")),
    )


@pytest.mark.parametrize("rank", STRATEGIES)
@pytest.mark.parametrize(("family", "known"), [("httpx", 3), ("click", 1)])
def test_recorded_budget_sweep(rank, family, known):
    policy, base, head = fixture(family)
    for cap in (1, 500, 1500, 2200, 30000):
        trial = replay(policy, base, head, cap, rank)
        frozen = plan(policy, base, cap, rank)
        rows = trial["selected"]
        assert [x["name"] for x in rows] == [x["name"] for x in frozen["selected"]]
        assert trial["estimated_ms"] == sum(x["cost_ms"] for x in rows) <= cap
        assert trial["estimated_ms"] == sum(x["test_ms"] for x in rows) + sum(
            {x["consumer"]: x["startup_ms"] for x in rows}.values()
        )
        score = trial["replay"]
        assert score["known"] == known == score["found"] + len(score["missed"])
        assert score["first_ms"] is None or score["first_ms"] <= cap
        if cap == 1:
            assert not rows and score["found"] == 0
        if cap == 30000:
            assert score["found"] == known
            assert score["unknown"] == int(family == "httpx")
        if family == "click":
            assert trial["uncovered"] == policy.symbols
        assert "Keep full CI running" in render(trial, True)


def test_warning_and_repeated_failures():
    policy, base, head = fixture()
    data = replay(policy, base, head, 2200)
    assert data["replay"]["found"] == 0
    assert replay(policy, base, head, 2200, "fastest")["replay"]["found"] == 1
    old = [x for x in data["excluded"] if x["excluded"] == "baseline-fail"]
    assert len(old) == 1 and old[0]["baseline_signature"].startswith("DeprecationWarning")
    assert old[0]["candidate_signature"].startswith("TypeError")
    assert any(c["line"] == 429 for r in data["excluded"] for c in r["calls"])


@pytest.mark.parametrize("field", ["environment", "consumer", "upstream", "wheel"])
def test_reject_wrong_scope(field):
    policy, base, head = fixture()
    setattr(head.runs[0], field, "9" * 64)
    with pytest.raises(ValueError, match="approved"):
        replay(policy, base, head, 2000)


def test_duplicate_and_unknown():
    policy, base, _ = fixture()
    with pytest.raises(ValueError, match="Duplicate consumer"):
        plan(policy, Evidence(runs=base.runs[:1] * 2), 1)
    with pytest.raises(ValueError, match="budget"):
        plan(policy, base, -1)
    base.runs[0].checks[0].name = "rogue"
    with pytest.raises(ValueError, match="Unexpected"):
        plan(policy, base, 1)
    base.runs = base.runs[1:]
    policy.symbols = ["other.code"]
    with pytest.raises(ValueError, match="outside"):
        plan(policy, base, 1)


def test_missing_and_flakes():
    policy, base, head = fixture()
    one = Evidence(runs=head.runs[:4])
    report = replay(policy, base, one, 10000)
    assert not report["replay"]["known"]
    one.runs[0].checks[0].state = "pass"
    one.runs[0].checks[0].signature = None
    assert replay(policy, base, head, 10000)["replay"]["known"] == 2
    missing = Evidence(runs=[r for r in head.runs if r.consumer != "starlette-0.37.2"])
    result = replay(policy, base, missing, 10000)
    assert result["replay"]["elapsed_ms"] is None
    assert result["replay"]["found"] == 0
    assert "unstable" in {r["verdict"] for r in result["selected"]}


def test_no_credit_for_overrun_or_duplicates():
    policy, base, head = fixture()
    for run in head.runs:
        run.startup_ms = 50000
        for test in run.checks:
            if test.signature:
                test.signature = "one"
    summary = replay(policy, base, head, 10000)["replay"]
    assert summary["found"] == 0 and summary["known"] == 2


@pytest.mark.parametrize("problem", ["comment", "unknown", "blank", "unsafe", "nested"])
def test_input_guard(problem, tmp_path):
    path = tmp_path / "policy.json"
    data = load(CASES / "httpx" / "policy.json")
    if problem == "comment":
        data["package"] = "::set-output"
    elif problem == "unknown":
        data["command"] = "extra"
    elif problem == "blank":
        data["symbols"] = []
    elif problem == "unsafe":
        data["symbols"] = ["hello.world\n# hi"]
    else:
        data["consumers"]["starlette-0.36.3"]["tests"] = ["a", "a"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        Policy.model_validate(load(path))


def test_duplicate_file_and_bad_sizes(tmp_path):
    path = tmp_path / "report.json"
    for raw in ('{"a":0,"a":1}', "[" * 10000, " " * (8_388_608 + 1)):
        path.write_text(raw)
        with pytest.raises(ValueError):
            load(path)
    with pytest.raises(ValueError):
        load(tmp_path)


def test_cli_runs_without_executing_target():
    root = CASES / "httpx"
    args = ["downstream", str(root / "policy.json"), str(root / "base.json")]
    run = CliRunner()
    plain = run.invoke(cli, [*args, "--format", "markdown"])
    assert plain.exit_code == 0 and "### Selected" in plain.output
    result = run.invoke(
        cli,
        [
            *args,
            "--strategy",
            "all",
            "--candidate",
            str(root / "candidate.json"),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert len(json.loads(result.output)) == len(STRATEGIES)
    assert run.invoke(cli, [*args, "--also-base", str(root / "base.json")]).exit_code == 1
    assert run.invoke(cli, [*args, "--candidate", str(root / "base.json")]).exit_code == 1


def test_profile_restored(monkeypatch):
    original = sys.getprofile()
    with pytest.raises(KeyError), trace_calls([], "fake"):
        raise KeyError("data")
    assert sys.getprofile() is original
    monkeypatch.setattr(sys, "getprofile", lambda: "busy")
    with pytest.raises(RuntimeError), trace_calls([], "fake"):
        pass


def test_capture_real_pytest_and_setup_failure(tmp_path):
    (tmp_path / "core.py").write_text("def api(private):\n    return len(private)\n")
    (tmp_path / "client.py").write_text(
        "from core import api\ndef call():\n    return api('secret_data')\n"
    )
    (tmp_path / "test_calls.py").write_text(
        "import pytest, client\n"
        "def test_ok(): assert client.call() == 11\n"
        "def test_fail(): assert client.call() == 0\n"
        "@pytest.fixture\ndef bad(): raise KeyError('secret_data')\n"
        "def test_setup(bad): pass\n"
        "def test_skip(): pytest.skip('later')\n"
    )
    output = tmp_path / "result.json"
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            dict(
                consumer="consumer",
                wheel="a" * 64,
                environment="b" * 64,
                upstream="c" * 64,
                attempt=1,
                module="client",
                symbols=["core.api"],
                selectors={x: f"test_calls.py::test_{x}" for x in ["ok", "fail", "setup", "skip"]},
            )
        )
    )
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "codeatlas.downstream_pytest",
            "--stratum-run",
            str(spec),
            "--stratum-output",
            str(output),
            "-q",
        ],
        cwd=tmp_path,
        timeout=30,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(CASES.parents[1] / "src"),
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTEST_ADDOPTS": "",
        },
    )
    assert run.returncode == 1 and output.exists(), run.stdout + run.stderr
    checks = Evidence.model_validate(load(output)).runs[0].checks
    assert [c.state for c in checks] == ["pass", "fail", "setup", "skip"]
    assert checks[0].calls[0].symbol == "core.api"
    assert "secret_data" not in output.read_text()


def test_static_replay_matches_frozen_queues():
    import runpy

    export = runpy.run_path(str(CASES / "export.py"))["export"]
    assert export() == (CASES.parents[1] / "docs/downstream/records.js").read_text()


def test_matrix_recordings_and_controls():
    import hashlib
    import runpy

    matrix = load(CASES / "matrix.json")
    assert (
        matrix["environment"]["script_sha256"]
        == hashlib.sha256((CASES / "matrix.py").read_bytes()).hexdigest()
    )
    for family in ("click", "httpx"):
        assert (
            load(CASES / family / "environment.json")["probe_sha256"]
            == hashlib.sha256((CASES / "record.py").read_bytes()).hexdigest()
        )
    study = runpy.run_path(str(CASES / "evaluate.py"))["study"]
    for controls in [False, True]:
        results = study(2200, controls)
        assert set(results) == set(STRATEGIES)
        for row in results.values():
            assert len(row["releases"]) == 8
            assert row["known"] >= 10 and row["compatible"] >= 10
            assert row["unresolved"] == 1
            assert (
                sum(len(r["missed"]) for r in row["releases"].values())
                == row["known"] - row["found"]
            )
    assert study(1000, False, True)["fastest"]["known"] >= 7

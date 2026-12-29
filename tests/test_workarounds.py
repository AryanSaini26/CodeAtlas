import json
import runpy
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from codeatlas import worker_probe
from codeatlas.cli import cli
from codeatlas.downstream import load
from codeatlas.workarounds import Capture, Policy, compare, render

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "benchmarks" / "workarounds"
FILES = sorted((CASE / "captures").glob("*.json"))


@pytest.fixture
def case():
    policy = Policy.model_validate(load(CASE / "policy.json"))
    rows = [Capture.model_validate(load(f)) for f in FILES]
    return policy, rows, rows[0].run, rows[0].revision


def test_real_history_and_browser_payload(case):
    result = compare(*case)
    assert result["ready"] and len(result["paths"]) == 2
    for path in result["paths"]:
        working, broken, fixed = path["stages"]
        for stage in [working, broken, fixed]:
            assert len(stage["probes"]) == 3
            for trial in stage["probes"]:
                assert set(trial["workers"]) == {"gw0", "gw1"}
                assert len(set(trial["workers"][:4])) == (2 if stage is broken else 1)
                assert trial["passed"] == 8
        assert [len(stage["suite"]) for stage in (working, broken, fixed)] == [2, 0, 2]
    script = runpy.run_path(str(CASE / "build_demo.py"))
    assert script["TARGET"].read_text() == script["records"]()
    assert "installed 9.2.0/3.9.0" in render(result)


@pytest.mark.parametrize("reason", ["other", "unknown"])
def test_reasons_are_not_inferred_from_pins(case, reason):
    case[0].reason = reason
    result = compare(*case)
    assert not result["ready"]
    assert "Keep the cap" in render(result)


@pytest.mark.parametrize("field", ["probe", "python", "system", "machine", "environment"])
def test_drift_is_inconclusive(case, field):
    setattr(case[1][0], field, "0" * 64)
    result = compare(*case)
    assert not result["ready"]
    assert sum(path["ready"] for path in result["paths"]) == 1


@pytest.mark.parametrize("field", ["run", "revision", "path"])
def test_capture_outside_scope(case, field):
    setattr(case[1][0], field, "0" * 40)
    with pytest.raises(ValueError, match="Unapproved"):
        compare(*case)


def test_duplicate_capture_and_wrong_identity(case):
    case[1].append(case[1][0])
    with pytest.raises(ValueError, match="Duplicate"):
        compare(*case)
    with pytest.raises(ValueError, match="run ID"):
        compare(*case[:2], "stale run", "deadbeef")


@pytest.mark.parametrize("bad", ["version", "stage", "duplicate", "scope", "extra", "no-tests"])
def test_bad_policy(bad):
    raw = load(CASE / "policy.json")
    if bad == "version":
        raw["versions"]["candidate"]["xdist"] = "3.8.0"
    elif bad == "stage":
        raw["versions"].pop("working")
    elif bad == "duplicate":
        raw["paths"]["pip-linux"]["tests"] *= 2
    elif bad == "scope":
        raw["restriction"] = "arbitrary"
    elif bad == "no-tests":
        raw["paths"]["pip-linux"]["tests"] = []
    else:
        raw["execute"] = "pytest"
    with pytest.raises(ValueError):
        Policy.model_validate(raw)


@pytest.mark.parametrize(
    "bad",
    [
        "missing",
        "duplicate",
        "extra",
        "failed",
        "skipped",
        "xfail",
        "local",
        "one-worker",
        "timeout",
        "install",
        "old",
        "py",
        "flake",
        "no-suite",
        "no-trial",
        "suite-failed",
        "suite-skip",
        "suite-worker",
        "suite-version",
        "suite-missing",
    ],
)
def test_no_positive_from_incomplete_work(case, bad):
    sample = next(r for r in case[1] if r.stage == "candidate")
    probe = sample.probes[0]
    suite = sample.suite[0]
    if bad == "missing":
        probe.checks.pop()
    elif bad == "duplicate":
        probe.checks.append(probe.checks[0])
    elif bad == "extra":
        probe.checks[0].test = "wrong"
    elif bad in ("failed", "skipped", "xfail"):
        probe.checks[0].outcome = bad
    elif bad == "local":
        probe.checks[0].worker = "local"
    elif bad == "one-worker":
        for c in probe.checks:
            c.worker = "gw0"
    elif bad == "timeout":
        probe.code = -2
    elif bad == "install":
        probe.code = -1
    elif bad == "old":
        probe.xdist = "3.8.0"
    elif bad == "py":
        probe.pytest = "9.1.1"
    elif bad == "flake":
        c = next(c for c in probe.checks if "shared" in c.test)
        c.worker = "gw1" if c.worker == "gw0" else "gw0"
    elif bad == "no-suite":
        sample.suite.clear()
    elif bad == "no-trial":
        sample.probes.pop()
    elif bad == "suite-failed":
        suite.code = 1
    elif bad == "suite-skip":
        suite.checks[0].outcome = "skipped"
    elif bad == "suite-worker":
        suite.checks[0].worker = "local"
    elif bad == "suite-version":
        suite.pytest = "9.1.1"
    elif bad == "suite-missing":
        suite.checks.pop()
    result = compare(*case)
    assert not result["ready"]
    assert "Keep the cap" in render(result, markdown=True)


def test_no_break_is_not_evidence_of_fix(case):
    broken = next(r for r in case[1] if r.stage == "broken")
    for trial in broken.probes:
        for c in trial.checks:
            c.worker = "gw0" if "shared" in c.test else "gw1"
    result = compare(*case)
    assert not result["ready"]
    assert "did not consistently reproduce" in render(result)


def test_report_command_never_starts_tests(case, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("ran a subprocess"))
    cmd = [
        "workarounds",
        "--run",
        case[2],
        "--revision",
        case[3],
        "--require-ready",
        str(CASE / "policy.json"),
    ]
    out = CliRunner().invoke(cli, [*cmd, "--format", "json", *map(str, FILES)])
    assert out.exit_code == 0 and json.loads(out.output)["ready"]
    out = CliRunner().invoke(cli, [*cmd, "--format", "markdown", *map(str, FILES[:-1])])
    assert out.exit_code == 1 and "No capture" in out.output
    out = CliRunner().invoke(cli, [*cmd, *map(str, FILES), str(FILES[0])])
    assert out.exit_code == 1 and "Too many" in out.output


def test_actual_legacy_report_shape():
    sink = worker_probe.Results()
    event = SimpleNamespace(
        nodeid="test.py::test[a@b]@shared",
        worker_id="gw1",
        outcome="passed",
        when="setup",
        passed=True,
    )
    sink.pytest_runtest_logreport(event)
    assert not sink.checks
    event.when = "call"
    sink.pytest_runtest_logreport(event)
    assert sink.checks == [{"test": "test.py::test[a@b]", "worker": "gw1", "outcome": "passed"}]
    event.nodeid = "test.py::test[a@b]"
    event.wasxfail = "flaky"
    sink.pytest_runtest_logreport(event)
    assert sink.checks[-1]["test"] == event.nodeid and sink.checks[-1]["outcome"] == "xfail"


@pytest.mark.parametrize("stage,test", [("broken", "foo.py::bar"), ("working", "--fake::arg")])
def test_probe_rejects_ambiguous_invocations(monkeypatch, tmp_path, stage, test):
    monkeypatch.setattr(
        "sys.argv",
        [
            "worker_probe",
            "--path",
            "linux",
            "--run",
            "1",
            "--revision",
            "a" * 40,
            "--stage",
            stage,
            "--test",
            test,
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        worker_probe.main()
    assert exc.value.code == 2


def test_cap_locations_are_only_hints(tmp_path):
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text("""# pytest-xdist#1386
"pytest < 9.2",
# unrelated mention of --dist loadgroup
# pytest-forked also changed
"pytest<9.2.0",
"pytest<9.2",  # pytest.approx
"pytest<9.21",
# pytest<9.2
"other-pytest<9.2",
"pytest<9.2", "pytest-xdist >= 3.0, < 3.9",
addopts="--dist loadgroup"
""")
    result = CliRunner().invoke(cli, ["cap-sites", str(manifest), "--json"])
    assert result.exit_code == 0
    rows = json.loads(result.output)
    assert [(r["line"], r["hint"]) for r in rows] == [
        (2, "loadgroup"),
        (5, "unknown"),
        (6, "other"),
        (10, "unknown"),
        (10, "check paired version"),
    ]
    assert rows[-1]["constraint"] == "pytest-xdist>=3.0,<3.9"
    assert "cannot authorize" in CliRunner().invoke(cli, ["cap-sites", str(manifest)]).output
    manifest.write_bytes(b"x" * 1_048_577)
    assert CliRunner().invoke(cli, ["cap-sites", str(manifest)]).exit_code == 1


def test_consumer_can_pass_and_still_split(case):
    candidate = next(r for r in case[1] if r.stage == "candidate")
    attempt = candidate.suite[0]
    assert all(c.outcome == "passed" for c in attempt.checks)
    attempt.checks[0].worker, attempt.checks[1].worker = "gw1", "gw0"
    result = compare(*case)
    assert not result["ready"]
    assert "Consumer group shared-scratch split" in render(result)


def test_declared_group_requires_distinct_approved_members():
    raw = load(CASE / "policy.json")
    raw["paths"]["uv-linux"]["groups"]["shared-scratch"][0] = "other.py::test_wrong"
    with pytest.raises(ValueError, match="declared group"):
        Policy.model_validate(raw)


def test_collector_preserves_failures_without_editing_existing_files(tmp_path, monkeypatch):
    path = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "worker_probe",
            "--path",
            "pip-linux",
            "--stage",
            "candidate",
            "--test",
            "test.py::test_x",
            "--revision",
            "1" * 40,
            "--run",
            "2",
            "--output",
            str(path),
        ],
    )
    calls = []

    def fake_attempt(tests, timeout):
        calls.append((tests, timeout))
        return {"pytest": None, "xdist": None, "checks": [], "code": -1}

    monkeypatch.setattr(worker_probe, "attempt", fake_attempt)
    worker_probe.main()
    captured = Capture.model_validate(load(path))
    assert len(captured.probes) == 3 and len(captured.suite) == 2
    assert calls == [([], 120)] * 3 + [(["test.py::test_x"], 120)] * 2
    with pytest.raises(SystemExit):
        worker_probe.main()
    assert len(calls) == 5


def test_manifest_keeps_lower_bound_and_recognizes_unrelated_issue(tmp_path):
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text(
        '# loadgroup on pytest 9.2\n"pytest>=9, <9.2",\n'
        '# https://github.com/pytest-dev/pytest/issues/15412\n"pytest<9.2.0",\n'
        '"another-pytest>=9,<9.2", "pytest>=9,<=9.2", "pytest>=9,<9.20"\n'
    )
    result = CliRunner().invoke(cli, ["cap-sites", str(manifest), "--json"])
    assert result.exit_code == 0
    assert [(row["constraint"], row["hint"]) for row in json.loads(result.output)] == [
        ("pytest>=9,<9.2", "loadgroup"),
        ("pytest<9.2.0", "other"),
    ]

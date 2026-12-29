"""End-to-end origin assertions. No dependencies or package downloads from the network."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.origin import SIZE, Observation, Report, load, write
from codeatlas.runner_plan import Inventory, compare

TARGET = {"id": "fit", "module": "mini29.core", "symbol": "Layer.fit", "mode": "wheel"}
SOURCE = "class Layer:\n    def fit(self, secret):\n        return 42\n"
CASE = {**TARGET, "requires": ["pytest", "sm100"], "min_cuda": "13.0"}
JOB = {
    "job": "linux",
    "image": "cuda13",
    "selects": ["fit"],
    "trusted": True,
    "provides": ["pytest", "sm100"],
    "cuda": "13.4",
    "cost": 4,
}


def sample(**changes):
    return Inventory.model_validate({"release": "demo", "cases": [CASE], "jobs": [JOB], **changes})


def observe(**changes):
    return Observation.model_validate(
        {
            **TARGET,
            "outcome": "passed",
            "location": "install",
            "line": 2,
            "file": "a" * 64,
            "wheel_file": "a" * 64,
            "verified": True,
            **changes,
        }
    )


def run(**changes):
    return Report.model_validate(
        {
            "format": "stratum.run.v1",
            "release": "demo",
            "job": "linux",
            "image": "cuda13",
            "process": "worker",
            "wheel": "b" * 64,
            "checks": [observe()],
            **changes,
        }
    )


@pytest.mark.parametrize(
    ("actual", "mode", "expected"),
    [
        ("install", "wheel", "match"),
        ("checkout", "wheel", "mismatch"),
        ("checkout", "editable", "match"),
        ("checkout", "source", "match"),
        ("changed", "wheel", "mismatch"),
        ("install", "installed", "match"),
        ("mixed", "wheel", "mismatch"),
    ],
)
def test_capture_real_pytest(tmp_path, actual, mode, expected):
    for root in ["checkout", "install"]:
        package = tmp_path / root / "mini29"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "core.py").write_text(SOURCE + ("# changed\n" if actual == "changed" else ""))
    with zipfile.ZipFile(tmp_path / "mini.whl", "w") as wheel:
        wheel.writestr("mini29/core.py", SOURCE)
    code = (
        "import pytest, importlib.util\nfrom mini29.core import Layer\n"
        "def test_fit():\n    assert Layer().fit('private-argument') == 42\n"
    )
    if actual == "mixed":
        code += (
            "    spec = importlib.util.spec_from_file_location('mini29.core', 'checkout/mini29/core.py')\n"
            "    other = importlib.util.module_from_spec(spec)\n    spec.loader.exec_module(other)\n"
            "    assert other.Layer().fit('private') == 42\n"
        )
    code += "def test_unseen(): pass\ndef test_skip(): pytest.skip('private-reason')\n"
    (tmp_path / "test_use.py").write_text(code)
    write(
        tmp_path / "policy.json",
        {
            "release": "demo",
            "job": "linux",
            "image": "cuda13",
            "attempt": 2,
            "checkout": "checkout",
            "install": "install",
            "wheel": "mini.whl",
            "checks": [
                {**TARGET, "mode": mode, "node": f"test_use.py::test_{name}", "id": name}
                for name in ("fit", "skip", "unseen", "absent")
            ],
        },
    )
    root = tmp_path / ("checkout" if actual == "checkout" else "install")
    src = Path(__file__).resolve().parents[1] / "src"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "codeatlas.origin_pytest",
            "--stratum-origin",
            "policy.json",
            "--origin-out",
            "run.json",
            "-q",
            "test_use.py",
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTEST_ADDOPTS": "",
            "PYTHONPATH": os.pathsep.join([str(root), str(src)]),
        },
        text=True,
        capture_output=True,
        timeout=35,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    output = tmp_path / "run.json"
    report = load(output, Report)
    assert report.attempt == 2
    assert [c.outcome for c in report.checks] == ["passed", "skipped", "passed", "incomplete"]
    assert [c.state for c in report.checks] == [expected, "unknown", "unknown", "unknown"]
    assert not any(
        leak in output.read_text()
        for leak in ["private-", str(tmp_path), "test_use.py", "test_fit"]
    )
    if actual == "mixed":
        assert report.checks[0].location == "mixed"


def test_handoff_strict_and_immutable(tmp_path):
    packet = tmp_path / "run.json"
    output = tmp_path / "export.json"
    write(packet, run().model_dump())
    runner = CliRunner()
    call = runner.invoke(
        cli, ["origin", str(packet), "--strict", "--json", "--handoff", str(output)]
    )
    assert call.exit_code == 0
    assert (
        json.loads(call.output)
        == json.loads(output.read_text())
        == {
            "schema": "stratum.origin.v1",
            "release": "demo",
            "attempt": 1,
            "verdict": "match",
            "matched": 1,
            "mismatched": 0,
            "unknown": 0,
        }
    )
    assert "install" in runner.invoke(cli, ["origin", str(packet)]).output
    assert runner.invoke(cli, ["origin", str(packet), "--handoff", str(output)]).exit_code == 1
    unverified = run(checks=[observe(verified=False), observe(id="other", location="checkout")])
    assert unverified.handoff()["verdict"] == "mismatch"
    bad = tmp_path / "bad.json"
    write(bad, unverified.model_dump())
    assert runner.invoke(cli, ["origin", str(bad), "--strict"]).exit_code == 1
    assert run(checks=[observe(wheel_file=None)]).handoff()["verdict"] == "unknown"


def test_reject_confusable_evidence(tmp_path):
    with pytest.raises(ValueError):
        run(checks=[observe(), observe()])
    with pytest.raises(ValueError):
        run(wheel=None)
    with pytest.raises(ValueError):
        run(process="/tmp/private")
    with pytest.raises(ValueError):
        run(attempt=True)
    raw = tmp_path / "report.json"
    raw.write_text('{"job":"A","job":"B"}')
    with pytest.raises(ValueError, match="Duplicate"):
        load(raw, Report)
    raw.write_bytes(b" " * (SIZE + 1))
    with pytest.raises(ValueError, match="4 MiB"):
        load(raw, Report)
    with pytest.raises(ValueError, match="4 MiB"):
        write(tmp_path / "large.json", " " * (SIZE + 1))


def test_reconcile_last_runner_and_dynamic_gate(tmp_path):
    prev = sample()
    old = sample(jobs=[{**JOB, "cuda": "12.9"}])
    uncertain = sample(jobs=[{**JOB, "cuda": None}])
    assert compare(uncertain, prev, []).rows[0].status == "unknown"
    assert compare(sample(cases=[{**CASE, "dynamic": True}]), prev, []).rows[0].status == "unknown"
    assert compare(sample(jobs=[{**JOB, "selects": []}]), prev, []).rows[0].lost
    gap = compare(old, prev, []).rows[0]
    assert gap.lost and gap.status == "gap" and gap.choices[0].reason == "requires CUDA 13.0+"
    assert compare(old, prev, [run()]).rows[0].evidence == "conflict"
    assert compare(prev, None, [run()]).rows[0].evidence == "confirmed"
    assert (
        compare(prev, None, [run(checks=[observe(outcome="failed")])]).rows[0].evidence
        == "conflict"
    )
    matrix = sample(
        jobs=[
            JOB,
            {**JOB, "job": "fast", "cost": 2},
            {**JOB, "job": "x", "cost": 1, "trusted": False},
            {**JOB, "job": "wrong", "cost": 1, "provides": ["pytest"]},
        ]
    )
    pending = compare(matrix, None, []).rows[0]
    assert pending.next_job == "fast" and pending.choices[-1].reason == "missing sm100"
    stale = run(job="fast", checks=[observe(outcome="skipped", location="unseen")])
    assert compare(matrix, None, [stale]).rows[0].next_job == "linux"
    for name, model in [("base", prev), ("plan", old), ("current", run())]:
        write(tmp_path / name, model.model_dump())
    command = CliRunner()
    result = command.invoke(
        cli,
        [
            "runners",
            str(tmp_path / "plan"),
            "--base",
            str(tmp_path / "base"),
            "--out",
            str(tmp_path / "viewer"),
            "--strict",
        ],
    )
    assert result.exit_code == 1 and "lost last runner" in result.output
    assert json.loads((tmp_path / "viewer").read_text())["rows"][0]["lost"]
    verified = command.invoke(
        cli,
        ["runners", str(tmp_path / "base"), "--observed", str(tmp_path / "current"), "--strict"],
    )
    assert verified.exit_code == 0 and "confirmed" in verified.output


def test_do_not_mix_observations():
    for bad in (
        run(attempt=2),
        run(image="other"),
        run(release="earlier"),
        run(job="other"),
        run(checks=[observe(symbol="wrong")]),
    ):
        with pytest.raises(ValueError):
            compare(sample(), None, [bad])
    with pytest.raises(ValueError):
        compare(sample(), None, [run(), run()])
    with pytest.raises(ValueError):
        compare(sample(wheel="0" * 64), None, [run()])
    for jobs in [[JOB, JOB], [{**JOB, "selects": ["bogus"]}], [{**JOB, "selects": ["fit", "fit"]}]]:
        with pytest.raises(ValueError):
            sample(jobs=jobs)

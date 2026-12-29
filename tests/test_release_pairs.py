import json
from hashlib import sha256
from pathlib import Path

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from codeatlas.cli import cli
from codeatlas.release_pairs import Comparison, review

ROOT = Path(__file__).resolve().parents[1] / "benchmarks/release_pairs"


def record(name="flask"):
    return json.loads((ROOT / f"{name}.json").read_text())


@pytest.mark.parametrize("key", ["flask", "typer", "starlette", "toolbelt"])
def test_pair_and_three_counterexamples(key):
    sample = record(key)
    assert sample["fixture"] == sha256((ROOT / "probe.py").read_bytes()).hexdigest()

    def verified():
        return review(Comparison.model_validate(sample))["verified"]

    assert verified()
    sample["runs"].reverse()
    assert verified()
    # A green latest install alone cannot establish the previous failure or scope.
    sample["runs"][1]["outcomes"] = ["pass"] * 3
    assert not verified()
    sample = record(key)
    sample["paths"].append("conda")
    assert not verified()
    sample = record(key)
    sample["runs"][2]["packages"][sample["consumer"]] = sample["runs"][1]["packages"][
        sample["consumer"]
    ]
    assert not verified()


@pytest.mark.parametrize(
    "field", ["platform", "fixture", "outcomes", "packages", "extra", "original", "pair", "drift"]
)
def test_hold_on_incomplete_or_changed_environment(field):
    case = record()
    w, b, c = case["runs"]
    if field == "platform":
        c["platform"] = "arm64"
    elif field == "fixture":
        w["fixture"] = "0" * 64
    elif field == "outcomes":
        c["outcomes"].pop()
    elif field == "packages":
        del w["packages"]["flask"]
    elif field == "extra":
        w["packages"]["unrelated"] = "1.0"
    elif field == "original":
        b["packages"]["werkzeug"] = w["packages"]["werkzeug"]
    elif field == "pair":
        c["packages"]["werkzeug"] = "5.0"
    else:
        import copy

        case["paths"].append("pip")
        for item in copy.deepcopy(case["runs"]):
            item["path"] = "pip"
            if item["stage"] == "candidate":
                item["packages"]["flask"] = "9.0"
            case["runs"].append(item)
    assert not review(Comparison.model_validate(case))["verified"]


@pytest.mark.parametrize("fault", ["path", "duplicate", "label", "name", "reserved"])
def test_reject_ambiguous_reports(fault):
    sample = record()
    if fault == "path":
        sample["paths"] = ["pip"]
    elif fault == "duplicate":
        sample["runs"].append(sample["runs"][1])
    elif fault == "label":
        sample["failure"] = "pass"
    elif fault == "name":
        sample["consumer"] = sample["dependency"]
    else:
        sample["shell"] = "command"
    with pytest.raises(ValidationError):
        Comparison.model_validate(sample)


def test_cli(tmp_path):
    runner = CliRunner()
    args = ["release-pairs", "--require-verified"]
    fixture = str(ROOT / "starlette.json")
    assert "Probe verified" in runner.invoke(cli, [*args, fixture]).output
    case = record()
    case["runs"].pop(1)
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case))
    result = runner.invoke(cli, [*args, fixture, str(path), "--json"])
    assert result.exit_code == 1
    assert [item["verified"] for item in json.loads(result.output)] == [True, False]
    assert "Missing broken run" in runner.invoke(cli, [*args, str(path)]).output
    path.write_text("{")
    assert runner.invoke(cli, [*args, str(path)]).exit_code == 1
    assert runner.invoke(cli, [*args] + [fixture] * 33).exit_code == 1

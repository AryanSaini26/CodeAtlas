"""Evidence gates run without ONNX, a network, an ML framework or any inference job."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from codeatlas.cli import cli
from codeatlas.runtime import Capture, assess

ROOT = Path(__file__).resolve().parents[1]
RUN1, RUN2 = [ROOT / "examples" / "runtime" / f"run-{n}.json" for n in [1, 2]]


def data():
    return json.loads(RUN1.read_text(encoding="ascii"))


def test_bundled_runs_are_complete_and_disagree():
    raw = [json.loads(path.read_text(encoding="ascii")) for path in (RUN1, RUN2)]
    js = (ROOT / "docs" / "runtime" / "samples.js").read_text(encoding="ascii")
    assert json.loads(js.removeprefix("const samples = ").removesuffix(";\n")) == raw
    first, second = map(Capture.model_validate, raw)
    assert assess(first, 10) == "over budget"
    assert assess(second, 10) == "within budget"
    assert assess(first, 30) == "within budget"
    assert assess(first, 30, True) == "over budget"
    assert first.checks[0].metrics(True) == pytest.approx((1.792253, 2.448604), abs=0.0001)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(format="v2"),
        lambda r: r["new"].update(version=r["old"]["version"]),
        lambda r: r["new"].update(native=r["old"]["native"]),
        lambda r: r["new"].update(python="3.10"),
        lambda r: r["checks"][0].update(inputs="e" * 64),
        lambda r: r["checks"][0].update(old_ms=[1] * 5),
        lambda r: r["checks"][1].update(name="single"),
        lambda r: r["checks"][1].update(reference_error=None),
        lambda r: r["checks"][1].update(model=r["checks"][0]["model"]),
        lambda r: r["checks"][0]["old_ms"].__setitem__(0, True),
        lambda r: r["checks"][0]["new_ms"].__setitem__(0, float("inf")),
        lambda r: r.update(unknown="extra"),
        lambda r: r.update(target="<script>"),
    ],
)
def test_reject_unpaired_or_malformed_evidence(mutate):
    raw = data()
    mutate(raw)
    with pytest.raises(ValidationError):
        Capture.model_validate(raw)


def test_output_quality_and_provenance_precede_latency():
    raw = data()
    raw["checks"][0]["reference_error"] = 0.006
    assert assess(Capture.model_validate(raw), 100) == "output mismatch"
    raw = data()
    raw["new"]["origin"] = "unverified"
    assert assess(Capture.model_validate(raw), 100) == "unknown origin"
    raw = data()
    for check in raw["checks"]:
        check.update(old_ms=[1.0] * 5, new_ms=[1.1] * 5)
    run = Capture.model_validate(raw)
    assert assess(run, 10) == "within budget"
    assert assess(run, 100, True) == "insufficient samples"


def test_embeddings_must_hold_ranking_and_normalization():
    raw = data()
    a, b = raw["checks"]
    for check in (a, b):
        check.update(normalized=True, reference_error=None)
    a.update(name="single", batch=1)
    b.update(name="batch", model=a["model"], inputs="c" * 64, rankings_match=True)
    assert assess(Capture.model_validate(raw), 100) == "within budget"
    b.update(rankings_match=False)
    assert assess(Capture.model_validate(raw), 100) == "output mismatch"
    b.update(rankings_match=True)
    a.update(normalized=False)
    assert assess(Capture.model_validate(raw), 100) == "output mismatch"
    b.update(batch=2)
    with pytest.raises(ValidationError):
        Capture.model_validate(raw)


def test_cli_gate_and_missing_target(tmp_path):
    def run(*args):
        return CliRunner().invoke(cli, ["runtime", *map(str, args)])

    assert run(RUN1, RUN2).exit_code == 0
    assert run(RUN1, RUN2, "--strict").exit_code == 1
    assert run(RUN1, RUN2, "--strict", "--limit", 30).exit_code == 0
    assert run(RUN1, "--limit", 30, "--strict", "--p95").exit_code == 1
    assert "identical capture" in run(RUN1, RUN1).output
    assert "OS-architecture" in run(RUN2, "--require", "<x>").output
    missing = run(RUN2, "--require", "Windows-x86_64", "--strict")
    assert missing.exit_code == 1 and "missing capture" in missing.output
    raw = json.loads(RUN2.read_text())
    extra = tmp_path / "extra.json"
    raw["target"] = "Windows-x86_64"
    extra.write_text(json.dumps(raw))
    assert run(RUN2, extra, "--require", "Windows-x86_64", "--strict").exit_code == 0
    raw["threads"] = 2
    extra.write_text(json.dumps(raw))
    assert "must match" in run(RUN1, extra).output
    extra.write_text('{"a":1,"a":2}')
    assert "Duplicate JSON field" in run(extra).output
    assert "at most 16" in run(*([RUN1] * 17)).output


def test_noise_controls_match_both_workers_and_refuse_reverse_noise(tmp_path):
    def control(which, label):
        raw = data()
        raw["format"] = "stratum.control.v1"
        raw["old"] = raw["new"] = raw[which]
        for c in raw["checks"]:
            c.update(old_ms=[1.0] * 30, new_ms=[1.01] * 30)
        return raw, tmp_path / label

    def review(*args):
        return CliRunner().invoke(
            cli, ["runtime", "--limit", "30", "--strict", "--calibrated", *map(str, args)]
        )

    a, ap = control("old", "aa.json")
    b, bp = control("new", "bb.json")
    ap.write_text(json.dumps(a))
    bp.write_text(json.dumps(b))
    assert "missing control" in review(RUN1).output
    assert "missing control" in review(RUN1, ap).output
    assert "Include an upgrade" in review(ap, bp).output
    assert review(bp, RUN1, ap).exit_code == 0
    a["checks"][0]["new_ms"] = [0.5] * 30
    ap.write_text(json.dumps(a))
    result = review(ap, RUN1, bp)
    assert result.exit_code == 1 and "noisy control" in result.output
    a["cpu"] = "other machine"
    ap.write_text(json.dumps(a))
    assert "does not match" in review(RUN1, ap).output
    raw = data()
    raw["format"] = "stratum.control.v1"
    with pytest.raises(ValidationError):
        Capture.model_validate(raw)
    other = data()
    other["old"]["version"] = "1.25.0"
    ap.write_text(json.dumps(other))
    assert "versions must match" in review(RUN1, ap).output

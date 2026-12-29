"""A green child does not imply that it called the requested source file."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.child_origin import Plan, Receipt, review
from codeatlas.cli import cli
from codeatlas.origin import load, write

SOURCE = "def rank(private):\n    return 42\n"
PLAN = {
    "format": "stratum.children.v1",
    "parent": "release-1-test-9",
    "checks": [
        {
            "id": "retrieval",
            "module": "scorer",
            "symbol": "rank",
            "path": "expected/scorer.py",
            "digest": hashlib.sha256(SOURCE.encode()).hexdigest(),
        }
    ],
}
SCRIPT = """
import sys
from pathlib import Path
from codeatlas.child_origin import observe_child
sys.path.insert(0,sys.argv[1])
import scorer
kind=sys.argv[2]
if kind=="changed-after-import":
    Path(scorer.__file__).write_text("def rank(private):\\n    return 24\\n")
if kind=="occupied":
    sys.setprofile(lambda *_:None)
with observe_child(Path("plan.json"),"retrieval",Path("report.json")):
    if kind!="skipped":
        assert scorer.rank("argument-not-logged")==42
    if kind=="failed":
        raise AssertionError("failure-not-logged")
    if kind=="lost":
        sys.setprofile(None)
"""


@pytest.mark.parametrize(
    ("variant", "expected"),
    [
        ("expected", "match"),
        ("other", "mismatch"),
        ("wrong-bytes", "mismatch"),
        ("changed-after-import", "unknown"),
        ("skipped", "unknown"),
        ("failed", "match"),
        ("occupied", "unknown"),
        ("lost", "unknown"),
    ],
)
def test_real_child(tmp_path, variant, expected):
    plan = tmp_path / "plan.json"
    report = tmp_path / "report.json"
    write(plan, PLAN)
    for folder in ("expected", "other"):
        src = tmp_path / folder
        src.mkdir()
        code = SOURCE + ("# other revision\n" if variant == "wrong-bytes" else "")
        (src / "scorer.py").write_bytes(code.encode())
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            SCRIPT,
            str(tmp_path / ("other" if variant == "other" else "expected")),
            variant,
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
        capture_output=True,
    )
    assert bool(result.returncode) == (variant == "failed"), result.stderr
    raw = report.read_text()
    assert (
        str(tmp_path) not in raw
        and "argument-not-logged" not in raw
        and "failure-not-logged" not in raw
    )
    response = CliRunner().invoke(cli, ["children", str(plan), str(report), "--json", "--strict"])
    assert response.exit_code == (0 if variant == "expected" else 1)
    row = json.loads(response.output)["checks"][0]
    assert row["origin"] == expected
    assert row["execution"] == ("failed" if variant == "failed" else "passed")
    spec, receipt = load(plan, Plan), load(report, Receipt)
    with pytest.raises(ValueError):
        review(spec, [receipt, receipt])
    with pytest.raises(ValueError):
        review(spec.model_copy(update={"parent": "new-attempt"}), [receipt])


def test_missing_child_and_invalid_plan(tmp_path):
    plan = tmp_path / "plan.json"
    write(plan, PLAN)
    response = CliRunner().invoke(cli, ["children", str(plan), "--strict"])
    assert response.exit_code == 1 and "unknown · missing" in response.output
    plan.write_text(json.dumps({**PLAN, "checks": PLAN["checks"] * 2}))
    response = CliRunner().invoke(cli, ["children", str(plan)])
    assert response.exit_code == 1 and "unique ID" in response.output

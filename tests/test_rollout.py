import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.rollout import LIMIT, analyze


def fixture():
    path = Path(__file__).parents[1] / "docs/rollout/sample.js"
    return json.loads(path.read_text().split(" = ", 1)[1].rstrip(";\n"))


def report(data):
    return analyze(json.dumps(data).encode())


def test_real_counterexample():
    data = fixture()
    result = report(data)
    assert result["modeled"] == 697
    assert result["matches"] == [[0, 1], [0, 1, 2], [0, 1, 4], [0, 1, 5], [0, 1, 13]]
    assert result["next_query"] == 739 and result["pairs_after"] == 0
    data["observed"]["results"][2] = [4733, 4453, 2530, 1314, 304]
    assert report(data)["matches"] == [[0, 1, 2]]
    assert report(data)["status"] == "verify_workers"
    data["observed"]["results"][2] = [1, 2, 3, 4, 5]
    assert report(data)["status"] == "no_match"


def test_catalog_limits():
    data = fixture()
    states = data["states"]

    def signature(s):
        return tuple(map(tuple, s["results"][:2]))

    known = set(map(signature, states[:137]))
    assert len(known) == 137
    assert sum(signature(s) in known for s in states[137:]) == 97
    data["observed"]["results"] = [None] * 3
    assert report(data)["next_query"] in data["queries"]
    for state in states:
        state["results"] = states[0]["results"]
    assert report(data)["status"] == "unresolved"


@pytest.mark.parametrize(
    "field", ["layout", "shards", "stale", "queries", "results", "observed", "duplicate"]
)
def test_reject_invalid(field):
    data = fixture()
    if field == "layout":
        data["observed"]["layout"] = "changed"
    if field == "shards":
        data["shards"] = True
    if field == "stale":
        data["states"][1]["stale"] = [16]
    if field == "queries":
        data["queries"] = [0, 0, 739]
    if field == "results":
        data["states"][-1]["results"][0] = [1, 1, 2, 3, 4]
    if field == "observed":
        data["observed"]["results"][0][0] = False
    if field == "duplicate":
        data["states"].append(data["states"][0])
    with pytest.raises(ValueError):
        report(data)


def test_cli(tmp_path):
    path = tmp_path / "rollout.json"
    path.write_text(json.dumps(fixture()))
    runner = CliRunner()
    result = runner.invoke(cli, ["rollout", str(path)])
    assert result.exit_code == 0
    assert json.loads(result.output)["status"] == "probe"
    for raw in [b" " * (LIMIT + 1), b'{"a":1,"a":2}', b"[]", b"\xff"]:
        path.write_bytes(raw)
        assert runner.invoke(cli, ["rollout", str(path)]).exit_code == 1

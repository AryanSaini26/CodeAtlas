"""Recheck release data rather than trusting the displayed result counts."""

import json
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.probe_plan import FORMAT, top
from codeatlas.rollout import analyze

ROOT = Path(__file__).parents[1]


def refs():
    source = (ROOT / "docs/rollout/reference.js").read_text()
    return json.loads(source.split(" = ", 1)[1].rstrip(";\n"))


def rank(rows):
    return [(doc, 1 << shard, v << shard) for doc, shard, v in rows]


def sample(name="full", mask=7):
    plan = refs()[name]["plan"]
    observed = {
        "layout": plan["layout"].copy(),
        "rankers": ["bm25-1.2-0.75", "bm25-title-idf"],
        "results": [list(top(rank(row), mask)) for row in plan["ranks"]],
    }
    return {"format": FORMAT, "plan": plan, "observed": observed}


def report(data):
    return analyze(json.dumps(data).encode())


def test_full_and_partial():
    data = sample()
    data["observed"]["results"][2].reverse()
    assert report(data)["matches"] == [[0, 1, 2]]
    assert report(data)["status"] == "verify_workers"
    data["observed"]["results"][1] = None
    result = report(data)
    assert result["modeled"] == 65536
    assert result["match_count"] > 1
    assert result["status"] == "probe"
    assert result["next_query"] == 15 and result["pairs_after"] == 0
    data["observed"]["results"][0] = list(range(5))
    assert report(data)["status"] == "no_match"


def test_more_stale_shards_can_impersonate_the_small_catalog():
    data = sample("guard")
    hidden = sample("guard", 8199)
    ids = data["observed"]["results"]
    assert ids[:3] == hidden["observed"]["results"][:3]
    assert set(ids[3]) - set(hidden["observed"]["results"][3]) == {2689, 3696}
    assert report(data)["matches"] == [[0, 1, 2]]
    ids[3] = None
    assert report(data)["matches"] == [[0, 1, 2], [0, 1, 2, 13]]


@pytest.mark.parametrize(
    "key", ["snapshot", "placement", "route", "cache", "tie_break", "old", "current"]
)
def test_reject_drift(key):
    data = sample()
    data["observed"]["layout"][key] += "-stale"
    assert report(data) == {"status": "layout_unverified", "matches": [], "next_query": None}


def test_refuse_unreported_or_extra_scorers():
    data = sample()
    for versions in ([], ["bm25-title-idf", "half-weight"]):
        data["observed"]["rankers"] = versions
        assert report(data)["status"] == "layout_unverified"


def test_strict_cli_and_partial(tmp_path):
    runner = CliRunner()
    path = tmp_path / "local.json"
    data = sample()
    # A duplicate response column gives a unique yet incomplete partial result.
    data["plan"]["queries"].append(66)
    data["plan"]["ranks"].append(data["plan"]["ranks"][0])
    data["observed"]["results"].append(None)
    path.write_text(json.dumps(data))
    cmd = ["rollout", "--require-complete", str(path)]
    result = runner.invoke(cli, cmd)
    assert result.exit_code == 2
    assert json.loads(result.output)["status"] == "incomplete"
    data["observed"]["results"][-1] = data["observed"]["results"][0]
    path.write_text(json.dumps(data))
    assert runner.invoke(cli, cmd).exit_code == 0


def test_bounded_unresolved_and_invalid():
    data = sample()
    data["plan"]["queries"] = [1]
    data["plan"]["ranks"] = [[[i // 2, 0, i % 2] for i in range(10)]]
    data["observed"]["results"] = [None]
    out = report(data)
    assert out["status"] == "unresolved" and out["match_count"] == 65536
    assert len(out["matches"]) == 16
    for key in ("queries", "ranks", "shards", "layout"):
        bad = sample()
        bad["plan"][key] = True
        with pytest.raises(ValueError):
            report(bad)
    for cell in ([0, 0, 1], [0, 17, 0], [0, 0, 2], [0, False, 0], [0, 1, 0]):
        data["plan"]["ranks"][0][0] = cell
        with pytest.raises(ValueError):
            report(data)


def test_reference_enumeration_and_calibration(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples/rollout"))
    import calibrate

    for ref in refs().values():
        plan = ref["plan"]
        assert report(calibrate.capture(plan, 7))["matches"] == [[0, 1, 2]]
        counts = calibrate.coverage(plan, calibrate.columns(plan))
        assert json.loads(json.dumps(counts)) == ref["coverage"]
    assert refs()["full"]["coverage"] == {
        "assignments": 65536,
        "unique": 65536,
        "without": {"1096": 4584, "15": 644, "509": 24256, "422": 41488},
    }

    corpus = [
        {"title": "x" if i >= 5 else "", "text": "y text" if i >= 5 else "x y text"}
        for i in range(8)
    ]
    (tmp_path / "corpus.jsonl").write_text("\n".join(map(json.dumps, corpus)))
    (tmp_path / "queries.jsonl").write_text('{"_id":"1","text":"x"}\n{"_id":"2","text":"y"}')
    p = calibrate.calibrate(tmp_path, [1, 2], 2)
    q = calibrate.calibrate(tmp_path, [1, 2], 2, [1, 0] * 4)
    assert p["layout"]["placement"] != q["layout"]["placement"]
    with pytest.raises(ValueError):
        calibrate.calibrate(tmp_path, [1, 2], 2, [1, 0])
    reduced, _ = calibrate.select(p, calibrate.columns(p))
    assert reduced["queries"] == [1]
    out = tmp_path / "capture.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "calibrate",
            str(tmp_path),
            "--shards",
            "2",
            "--queries",
            "1",
            "2",
            "--select",
            "--output",
            str(out),
        ],
    )
    calibrate.main()
    assert analyze(out.read_bytes())["status"] == "probe"

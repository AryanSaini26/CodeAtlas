import json
import runpy
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_history_ablation(tmp_path):
    module = runpy.run_path(str(ROOT / "tools/cochange.py"))
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for d in ("pkg", "tests"):
        (tmp_path / d).mkdir()
    for value in (1, 2):
        (tmp_path / "pkg/math.py").write_text(f"def calculate_total(): return {value}\n")
        (tmp_path / "tests/test_calc.py").write_text(
            f"def test_sum(): assert calculate_total() == {value}\n"
        )
        subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-qm",
                "v",
            ],
            cwd=tmp_path,
            check=True,
        )
    result = module["measure"](tmp_path, "HEAD", 1)
    assert result["ranks"][0]["calls"] == 1
    assert "calculate_total" not in json.dumps(result)


def test_pinned_comparison_totals():
    data = json.loads((ROOT / "benchmarks/workspace/cochange.json").read_text())
    rows = []
    for project in data.values():
        assert project["scanned"] == sum(project["skipped"].values()) + len(project["ranks"]) == 300
        rows.extend(project["ranks"])
    assert len(rows) == 201
    assert sum(r["calls"] == 1 and r["selector"] != 1 for r in rows) == 46
    assert sum(r["calls"] != 1 and r["selector"] == 1 for r in rows) == 23
    assert sum(r["calls"] == 1 for r in rows) == 119


def test_public_replay_is_opt_in(tmp_path):
    module = runpy.run_path(str(ROOT / "tools/cochange.py"))
    test_history_ablation(tmp_path)
    first = module["measure"](tmp_path, "HEAD", 1, paired=True)
    assert set(first["ranks"][0]) == {"selector", "calls", "paired"}
    assert first["ranks"][0]["paired"] == 1
    assert "test_sum" not in json.dumps(first)
    public = module["measure"](tmp_path, "HEAD", 1, public=True, paired=True)
    row = public["ranks"][0]
    assert row["test"] == "tests/test_calc.py::test_sum"
    assert row["targets"] == ["pkg/math.py"]
    assert len(row["commit"]) == 40


def test_paired_denominators_and_tradeoffs():
    data = json.loads((ROOT / "benchmarks/workspace/paired.json").read_text())
    assert len(data) == 12
    new = {"flask", "httpx", "requests", "urllib3"}
    for k, item in data.items():
        assert item["scanned"] == len(item["ranks"]) + sum(item["skipped"].values()) == 300, k
    for keys, totals in [(set(data), (483, 219, 279, 25, 24)), (new, (120, 49, 53, 9, 11))]:
        rows = [r for k in keys for r in data[k]["ranks"]]
        assert all((r["calls"] == 1) == (r["paired"] == 1) for r in rows)
        assert (
            len(rows),
            sum(r["selector"] == 1 for r in rows),
            sum(r["calls"] == 1 for r in rows),
            sum((r["paired"] or 6) <= 2 < (r["calls"] or 6) for r in rows),
            sum((r["calls"] or 6) <= 2 < (r["paired"] or 6) for r in rows),
        ) == totals

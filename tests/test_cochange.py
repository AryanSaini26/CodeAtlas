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

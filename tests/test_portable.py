"""Exercise the exact artifact that Pages serves, away from the checkout."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
build = run_path(str(ROOT / "tools" / "build_portable.py"))["build"]


def test_portable_roundtrip(tmp_path: Path) -> None:
    archive = build(tmp_path / "one")
    assert archive.read_bytes() == build(tmp_path / "two").read_bytes()
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert archive.with_suffix(".pyz.sha256").read_text() == f"{digest}  stratum.pyz\n"
    proj = tmp_path / "example project"
    proj.mkdir()
    env = {**os.environ, "PYTHONPATH": ""}

    def run(*args: str) -> bytes:
        return subprocess.check_output(args, cwd=proj, env=env)

    def commit(name: str) -> None:
        run("git", "add", ".")
        run("git", "-c", "user.email=ci@example.org", "-c", "user.name=CI", "commit", "-qm", name)

    run("git", "init", "-q")
    (proj / "pkg").mkdir()
    source = proj / "pkg" / "pricing.py"
    source.write_text("def refund_total(): return 1\n")
    commit("original")
    source.write_text("def refund_total(): return 2\n")
    commit("fix")
    command = [sys.executable, "-IS", str(archive)]
    report = "pkg/pricing.py:1 refund_total wrong"
    found = json.loads(run(*command, report, "--json"))
    assert found["leads"][0]["path"] == "pkg/pricing.py"
    assert "return 2" in str(found["excerpts"])
    result = run(*command, report, "--fixed-by", "HEAD", "--json")
    assert json.loads(result)["first_hit_rank"] == 1
    reranked = run(
        *command, "--definitions", "refund_total returns one", "--fixed-by", "HEAD", "--json"
    )
    assert json.loads(reranked)["first_hit_rank"] == 1
    assert b"pricing" not in result and b"refund" not in result


def test_demo_isolated_from_callers_git(tmp_path: Path) -> None:
    archive = build(tmp_path)
    outside = tmp_path / "unrelated"
    outside.mkdir()
    command = [sys.executable, "-IS", str(archive)]
    env = dict(os.environ, GIT_DIR=str(outside), GIT_INDEX_FILE=str(outside / "index"))
    output = subprocess.check_output([*command, "--demo"], cwd=tmp_path, env=env, text=True)
    assert "Synthetic fixture" in output
    assert "shop/checkout.py" in output and "shop/returns.py" in output
    assert "last local path miss" in output
    assert "+    return subtotal + delivery" in output
    assert list(outside.iterdir()) == []
    version = subprocess.check_output([*command, "--version"], cwd=tmp_path, text=True)
    assert version.strip() == "stratum-trace 1.2.0"

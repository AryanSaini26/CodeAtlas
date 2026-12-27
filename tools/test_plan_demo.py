"""Build a disposable two-commit checkout and a real, SHA-pinned early test request."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from codeatlas.coverage_plan import manifest, plan


def build(output: Path) -> None:
    repo = output / "repo"
    output.mkdir(parents=True, exist_ok=False)
    (repo / "tests").mkdir(parents=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COV_CORE_", "COVERAGE_", "PYTEST_", "GIT_"))
    }
    env.update(
        GIT_AUTHOR_NAME="Demo",
        GIT_COMMITTER_NAME="Demo",
        GIT_AUTHOR_EMAIL="demo@example.org",
        GIT_COMMITTER_EMAIL="demo@example.org",
        GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
        COVERAGE_FILE=str(output / ".coverage"),
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )

    def run(*args: str) -> str:
        return subprocess.check_output(args, cwd=repo, env=env, text=True).strip()

    def commit(message: str) -> str:
        run("git", "add", ".")
        run("git", "-c", "commit.gpgsign=false", "commit", "-qm", message)
        return run("git", "rev-parse", "HEAD")

    run("git", "init", "-q")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    cart = repo / "cart.py"
    cart.write_text(
        "def discount(n):\n    return n // 10\n\ndef quantity(items):\n    return len(items)\n"
    )
    (repo / "tests/test_cart.py").write_text(
        "from cart import discount, quantity\n"
        "def test_discount(): assert discount(20) == 2\n"
        "def test_quantity(): assert quantity(['tea']) == 1\n"
    )
    base = commit("Passing cart")
    config = output / "contexts.ini"
    config.write_text(f"[run]\ncontext = {base}\n")
    run(
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "pytest_cov.plugin",
        "--cov=cart",
        "--cov-context=test",
        f"--cov-config={config}",
        "--cov-report=",
    )
    report = output / "base.json"
    run(sys.executable, "-m", "coverage", "json", "--show-contexts", "-o", str(report))

    # Two independent faults. A one-test budget can only catch one of them.
    cart.write_text(
        cart.read_text().replace("// 10", "// 5").replace("len(items)", "len(items) + 1")
    )
    (repo / "tests/test_receipt.py").write_text(
        "from cart import discount\ndef test_free(): assert discount(0) == 0\n"
    )
    head = commit("Seed two regressions and add a passing receipt test")
    request = manifest(plan(repo, base, head, report, limit=1))
    (output / "plan.json").write_text(json.dumps(request, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory outside any checkout")
    build(parser.parse_args().output.resolve())

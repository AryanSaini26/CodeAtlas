"""Reproduce the viewer examples locally with one real, offline pure-Python wheel."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SOURCES = """class Scale:
    def apply(self, score):
        return score * 2

def normalize(score):
    return score / 100
"""
TEST = """from rankkit.score import Scale, normalize

def test_scale():
    assert Scale().apply(20) == 40

def test_normalize():
    assert normalize(98) == 0.98
"""
MANIFEST = """[project]
name = "rankkit"
version = "2.0"
"""


def record(out: Path) -> None:
    out = out.resolve()
    out.mkdir(exist_ok=False)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        checkout = work / "checkout"
        install = work / "install"
        (checkout / "rankkit").mkdir(parents=True)
        (checkout / "rankkit" / "__init__.py").write_text("", encoding="ascii")
        (checkout / "rankkit" / "score.py").write_text(SOURCES, encoding="ascii", newline="\n")
        (checkout / "pyproject.toml").write_text(MANIFEST, encoding="ascii")
        (work / "test_score.py").write_text(TEST, encoding="ascii")
        subprocess.run(
            [sys.executable, "-m", "hatchling", "build", "-t", "wheel"], cwd=checkout, check=True
        )
        wheel = next((checkout / "dist").glob("*.whl"))
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-index",
                "--no-deps",
                "--target",
                str(install),
                str(wheel),
            ],
            cwd=work,
            check=True,
        )
        rules = [
            {
                "id": key,
                "module": "rankkit.score",
                "symbol": symbol,
                "mode": "wheel",
                "node": f"test_score.py::test_{key}",
            }
            for key, symbol in (("scale", "Scale.apply"), ("normalize", "normalize"))
        ]
        for key, roots in (
            ("checkout", [checkout, install]),
            ("isolated", [install]),
            ("unseen", [install]),
        ):
            policy = {
                "release": "v2",
                "job": "cpu",
                "image": "python312",
                "attempt": 1,
                "checkout": "checkout",
                "install": "install",
                "wheel": str(wheel),
                "checks": rules,
            }
            if key == "unseen":
                # Both assertions still run. The requested method names have changed.
                policy["checks"] = [{**c, "symbol": "new_" + c["symbol"]} for c in rules]
            (work / "policy.json").write_text(json.dumps(policy))
            src = Path(__file__).resolve().parents[2] / "src"
            env = {
                **os.environ,
                "PYTEST_ADDOPTS": "",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "PYTHONPATH": os.pathsep.join(map(str, [*roots, src])),
            }
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-p",
                    "codeatlas.origin_pytest",
                    "--stratum-origin",
                    "policy.json",
                    "--origin-out",
                    str(out / (key + ".json")),
                    "--import-mode=importlib",
                    "-q",
                    "test_score.py",
                ],
                cwd=work,
                env=env,
                check=True,
            )
        demo = {
            k: json.loads((out / (k + ".json")).read_text())
            for k in ("checkout", "isolated", "unseen")
        }
        (out / "sample.js").write_text(
            "// Recorded with examples/origin/record.py\nconst originSamples = "
            + json.dumps(demo, indent=2)
            + ";\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output directory")
    record(parser.parse_args().output)

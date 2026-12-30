"""Reproduce the history examples using eight local, pinned Git clones."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from codeatlas.rank_history import trace

# Both endpoints pinned so the experiment can't drift with default branches.
RANGES = {
    "pypa/packaging": (
        "7d0611d420c80d4da99eb5c254e7c4acdbabbe30",
        "219904a1428b96bf7031d11738dc45b42c241b2b",
    ),
    "pytest-dev/pluggy": (
        "2382cf3c415e0bee9b5970958c3caddd70d14baf",
        "0484f3b0ac17c056a1ddcb0edf1cde924146b63f",
    ),
    "python-semver/python-semver": (
        "1b7350c1a7cacea983ab10b345990fee78761d44",
        "982606660ee2f908084d38e7db6b82398bc4f501",
    ),
    "python-humanize/humanize": (
        "b3eec21282d0b6321e906e1a503ecbcbcba2dc00",
        "5455ef847853c62582bcb03092e85b042ab45ad8",
    ),
    "more-itertools/more-itertools": (
        "9ddc55c57390707d97d96302eea1992919c8d930",
        "a49d0c5db3087f8788b0c0c9cf11769e1240850d",
    ),
    "jquast/wcwidth": (
        "06ac438c9512d3a60138a236fd95166a437da8c0",
        "441aad3cf5164ed0d3453f4fb9c9bfc4db15662f",
    ),
    "pytoolz/toolz": (
        "69bb12cd8a70021f7cffaaa1634bf28ae065b7a0",
        "451af60dec590a6010e2babdbf391ea8f815122f",
    ),
    "jmespath/jmespath.py": (
        "7d86c36718c2674b5e116c85e1b9e72eb4d23fa5",
        "2812594e69d43098ef60f81f4efc404c071b0418",
    ),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clones", type=Path)
    parser.add_argument("--write", action="store_true", help="Refresh the public demo captures")
    args = parser.parse_args()
    demos = {}
    print("repo commits names dropped hidden gaps")
    for slug, (base, head) in RANGES.items():
        project = slug.split("/")[1]
        report = trace(args.clones / project, base, head)
        traces = [row["states"] for row in report["traces"]]
        dropped = [s for s in traces if "+-" in s]
        hidden = [s for s in dropped if s.endswith("+") and "?" not in s]
        print(
            slug,
            len(report["commits"]),
            len(traces),
            len(dropped),
            len(hidden),
            sum("?" in s for s in traces),
            flush=True,
        )
        if project in ("humanize", "toolz"):
            demos[project] = report
    if args.write:
        target = Path(__file__).resolve().parents[2] / "docs/rollout/histories.js"
        target.write_text(
            "const searchHistories = " + json.dumps(demos, separators=(",", ":")) + ";\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()

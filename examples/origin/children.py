"""Record two isolated child calls that pass the same functional assertion."""

import argparse
import hashlib
import json
import secrets
import subprocess
import sys
from pathlib import Path

from codeatlas.origin import write


def record(out: Path) -> None:
    out.mkdir()
    # The parent freezes identity before starting either interpreter.
    expected = out / "checkout" / "score.py"
    source = b"def metric():\n    return 42\n"
    for root in ("checkout", "installed"):
        (out / root).mkdir()
        (out / root / "score.py").write_bytes(source)
    plan = {
        "format": "stratum.children.v1",
        "parent": "test-ranking-" + secrets.token_hex(6),
        "checks": [
            {
                "id": label,
                "module": "score",
                "symbol": "metric",
                "path": "checkout/score.py",
                "digest": hashlib.sha256(expected.read_bytes()).hexdigest(),
            }
            for label in ("correct", "shadowed")
        ],
    }
    write(out / "plan.json", plan)
    for check in plan["checks"]:
        subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), str(out), "--child", check["id"]],
            check=True,
        )
    print(json.dumps({"parent": plan["parent"], "completed": 2}))


def child(out: Path, label: str) -> None:
    from codeatlas.child_origin import observe_child

    sys.path.insert(0, str(out / ("checkout" if label == "correct" else "installed")))
    import score

    with observe_child(out / "plan.json", label, out / f"{label}.json"):
        if score.metric() != 42:
            raise ValueError("Unexpected result")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--child", choices=("correct", "shadowed"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    folder = args.destination.absolute()
    if args.child:
        child(folder, args.child)
    else:
        record(folder)

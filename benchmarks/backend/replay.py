"""Verify every embedded vLLM line, ID and marker using Git objects only."""

import argparse
import json
from pathlib import Path

from codeatlas.backend_diff import compare

VIEW = Path(__file__).resolve().parents[2] / "docs/coverage/index.html"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "repo", type=Path, help="Full vLLM Git checkout containing the three revisions"
    )
    repo = parser.parse_args().repo
    fragment = VIEW.read_text(encoding="utf-8").split(
        '<script type="application/json" id="snapshots">'
    )[1]
    evidence = json.loads(fragment.split("</script>")[0])
    path = evidence["path"]
    snapshots = evidence["snapshots"]
    original, broken, repaired = snapshots
    for base, head in [(original, broken), (broken, repaired)]:
        report = compare(repo, base, head, ("Rust=skip_rust_frontend", "Python"), files=(path,))
        for key, ref in report["refs"].items():
            actual = {
                row["node"].split("::", 1)[1]: [row["lines"][key], *row["markers"][key]]
                for row in report["rows"]
                if row["backend"] == "Rust" and row["lines"][key]
            }
            if (
                actual != snapshots[ref]["nodes"]
                or report["sources"][key][path] != snapshots[ref]["source"]
            ):
                raise SystemExit(f"Evidence mismatch in {ref}")
        print(base[:8], head[:8])
        for job in report["jobs"]:
            print(job["backend"], job["stage"], len(job["selectors"]))


if __name__ == "__main__":
    main()

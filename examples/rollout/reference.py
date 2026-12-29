"""Regenerate the interactive reference, verifying the frozen simulation."""

import json
import sys
from pathlib import Path

from calibrate import FULL, GUARD, calibrate, capture, columns, coverage


def main(source):
    refs = {}
    for name, queries in (("full", FULL), ("guard", GUARD)):
        plan = calibrate(source, queries)
        record = capture(plan, 7)
        cols = columns(plan)
        stats = coverage(plan, cols)
        if name == "full":
            assert stats["unique"] == 65536
            assert stats["without"][15] == 644
        else:
            assert stats["unique"] == 26670
            assert (
                capture(plan, 8199)["observed"]["results"][:3] == record["observed"]["results"][:3]
            )
            assert capture(plan, 8199)["observed"]["results"][3] != record["observed"]["results"][3]
        refs[name] = dict(plan=plan, coverage=stats)
    output = Path(__file__).resolve().parents[2] / "docs/rollout/reference.js"
    output.write_text("const references = " + json.dumps(refs, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

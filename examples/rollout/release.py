"""Rebuild the compact search release examples from two public commits."""

import json
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path

from codeatlas.fingerprint import CASES, _index, _rank, plan, verify

BASE = "924fae899553465d3e34b9e0899e2d3f26d66c25"
HEAD = "65b2df2206c795d7476210605e567d98ccfa2eed"
ROOT = Path(__file__).resolve().parents[2]


def reproduce():
    plans = {}
    for depth in (1, 2, 3):
        result, pool = plan(ROOT, BASE, HEAD, depth, 1, None)
        clean, _ = plan(ROOT, BASE, HEAD, depth, 0, None)
        plans[depth] = dict(pool=pool, clean=len(clean["queries"]), example=result)

    checks = 0
    for commit in (BASE, HEAD):
        db = sqlite3.connect(":memory:")
        _index(db, ROOT, commit, False)
        for boost in (False, True):
            expected = CASES[2 * int(commit == HEAD) + int(boost)]
            for depth, item in plans.items():
                data = item["example"]
                response = [_rank(db, q, depth, boost) for q in data["queries"]]
                clean = verify(dict(data, observed=response))
                assert clean["status"] == "consistent" and clean["matches"] == [expected]
                for index, row in enumerate(data["ranks"]):
                    for other in range(4):
                        if row[other] == response[index]:
                            continue
                        changed = response.copy()
                        changed[index] = row[other]
                        report = verify(dict(data, observed=changed))
                        assert report["status"] == "conflict" and report["matches"] == [expected]
                        checks += 1
        db.close()
    print(f"{len(plans) * 4} clean runs, {checks} single-answer substitutions passed")
    held_out = subprocess.check_output(
        ["git", "rev-list", "--first-parent", BASE + ".." + HEAD], cwd=ROOT, text=True
    ).splitlines()[1:]
    checks = Counter()
    for commit in held_out:
        db = sqlite3.connect(":memory:")
        _index(db, ROOT, commit, False)
        for boost in (False, True):
            build = {"commit": commit, "scorer": "weighted" if boost else "plain"}
            for depth, item in plans.items():
                data = item["example"]
                response = [_rank(db, q, depth, boost) for q in data["queries"]]
                run = dict(data, observed=response, build=build)
                report = verify(run)
                checks[report["status"]] += 1
                assert not report["ready"]
                if commit == held_out[0] and boost:
                    assert report["status"] == "consistent" and report["matches"] == ["both"]
                    item["unplanned"] = build
        db.close()
    print(
        f"Intervening commits {len(held_out)}. Results-only matches {checks}. All blocked by build check."
    )
    return plans


if __name__ == "__main__":
    target = ROOT / "docs/rollout/releases.js"
    payload = json.dumps(reproduce(), separators=(",", ":"))
    target.write_text("const searchReleases = " + payload + ";\n", encoding="utf8")

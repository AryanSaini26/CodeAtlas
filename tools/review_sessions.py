"""Summarize local Stratum timed-search exports without publishing developer data."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [(1, 3), (4, 8), (51, 52), (59, 60), (25, 35)]
TOOLS = ("grep", "fused")


def catalog():
    data = json.loads((ROOT / "benchmarks/workspace/heldout.json").read_text())
    return {data[i]["sha"]: (pair, data[i]) for pair in PAIRS for i in pair}


def validate(session, index):
    if (
        type(session) is not list
        or not session
        or len(session) % 2
        or len(session) > len(index)
    ):
        raise ValueError("Expected complete two-prompt pairs")
    seen = set()
    for i in range(0, len(session), 2):
        pair = session[i : i + 2]
        if not all(
            isinstance(r, dict) and isinstance(r.get("commit"), str) for r in pair
        ):
            raise ValueError("Invalid record")
        if sorted(str(r.get("tool")) for r in pair) != sorted(TOOLS):
            raise ValueError("Expected one use of each tool")
        group = None
        for r in pair:
            key = r["commit"]
            if key not in index or key in seen:
                raise ValueError("Unknown or repeated prompt")
            seen.add(key)
            matched, task = index[key]
            if group is not None and group != matched:
                raise ValueError("Unmatched prompts")
            group = matched
            if type(r.get("prior")) is not bool or r["prior"] is not pair[0]["prior"]:
                raise ValueError("Missing or inconsistent prior exposure")
            if type(r.get("elapsed_ms")) is not int or r["elapsed_ms"] < 0:
                raise ValueError("Invalid duration")
            files, gold = task[r["tool"]], set(task["gold"])
            picks = r.get("picks")
            if (
                type(picks) is not list
                or not all(p in files for p in picks)
                or len(picks) != len(set(picks))
                or gold.intersection(picks[:-1])
            ):
                raise ValueError("Impossible pick sequence")
            if r.get("available") is not bool(gold.intersection(files)):
                raise ValueError("Availability disagrees with the index")
            if r.get("skipped") is not (not bool(gold.intersection(picks))):
                raise ValueError("Completion disagrees with the picks")
            if "first_wrong" not in r or r["first_wrong"] is not (
                picks[0] not in gold if picks else None
            ):
                raise ValueError("Incorrect first-pick flag")
        yield pair


def summarize(sessions):
    index = catalog()
    counts = {
        key: Counter(
            total=0,
            completed=0,
            skipped_available=0,
            retrieval_miss=0,
            first_pick_correct=0,
            wrong_picks=0,
            skipped=0,
            shown_first=0,
            elapsed_ms_all=0,
        )
        for key in TOOLS
    }
    repeated = pairs = 0
    differences = []
    exports = set()
    for session in sessions:
        signature = json.dumps(session, sort_keys=True)
        if signature in exports:
            raise ValueError("Duplicate session export")
        exports.add(signature)
        for pair in validate(session, index):
            if pair[0]["prior"]:
                repeated += 1
                continue
            pairs += 1
            for r in pair:
                totals = counts[r["tool"]]
                totals["total"] += 1
                totals["wrong_picks"] += len(r["picks"]) - int(not r["skipped"])
                totals["skipped"] += int(r["skipped"])
                totals["shown_first"] += int(r is pair[0])
                totals["elapsed_ms_all"] += r["elapsed_ms"]
                if not r["available"]:
                    totals["retrieval_miss"] += 1
                elif r["skipped"]:
                    totals["skipped_available"] += 1
                else:
                    totals["completed"] += 1
                    totals["first_pick_correct"] += int(not r["first_wrong"])
            if not any(r["skipped"] for r in pair):
                elapsed = {r["tool"]: r["elapsed_ms"] for r in pair}
                differences.append(elapsed["fused"] - elapsed["grep"])
    return {
        "exports": len(exports),
        "prior_pairs_excluded": repeated,
        "first_exposure_pairs": pairs,
        "outcomes": counts,
        "completed_pairs": len(differences),
        "median_fused_minus_grep_ms": median(differences) if differences else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                summarize(json.loads(p.read_text()) for p in args.exports), indent=2
            )
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

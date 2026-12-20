"""Replay paired search results, optionally using an outside reviewer's labels."""

import argparse
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path, PurePosixPath
from statistics import mean, median

EXTRA = {
    "flask": "49943b5a94413a530761350f04e896f76e8d620e",
    "jinja": "b09c8735acaa4c2672efd24a254c417c161c0ded",
}

HERE = Path(__file__).resolve().parent
GROUPS = ("lookup", "complex", "unseen", "cookbook")
MODES = ("hybrid", "definitions")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique_keys(items):
    result = {}
    for key, value in items:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_keys)


def inventory(transfer, cookbook):
    # Inventory comes from the question manifests. Dropping both sides of a
    # failed query must not silently improve the report.
    revisions = {s["name"]: s["commit"] for s in transfer["specs"]}
    pinned = {s["name"]: s["commit"] for s in read(HERE.parent / "repos.lock.yml")["repos"]}
    require(revisions == pinned | EXTRA and len(revisions) == len(transfer["specs"]),
            "repository revision mismatch")
    raw = (HERE / "cookbook.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == cookbook["manifest_sha256"],
            "cookbook manifest mismatch")
    topics = json.loads(raw)
    revisions["cpython"] = topics["commit"]
    cases = {}

    def add(key, group, repo, question, limit):
        require(key not in cases, f"duplicate question: {key}")
        cases[key] = dict(group=group, repository=repo, commit=revisions[repo],
                          query=question, limit=limit)

    for task in read(HERE.parent / "oss-eval-suite.json")["tasks"]:
        group = "lookup" if task["task_type"] == "symbol_lookup" else "complex"
        add(task["id"], group, task["repo"], task["query"], task["k"])
    for repo, entries in read(HERE / "heldout.json").items():
        for i, (query, _, _) in enumerate(entries):
            add(f"{repo}-{i:02}", "unseen", repo, query, 10)
    for topic in topics["queries"]:
        add(f"cookbook-{topic['section']}", "cookbook", "cpython", topic["query"], 10)
    return cases


def packet(cases, group):
    return {key: dict(info, targets={}) for key, info in cases.items() if info["group"] == group}


def reviewer_labels(cases, group, path):
    expected = packet(cases, group)
    received = read(path)
    require(received.keys() == expected.keys(), "missing or extra review questions")
    labels = {}
    for key, case in received.items():
        labels[key] = case.pop("targets")
        require(case == cases[key], f"{key}: question or revision changed")
        validate_targets(labels[key], key)
    return labels


def validate_targets(targets, key):
    require(isinstance(targets, dict) and targets, f"{key}: no target definitions")
    for name, files in targets.items():
        require(name.strip() and isinstance(files, list) and files, f"{key}: invalid target")
        for file in files:
            path = PurePosixPath(file)
            require(file and path.is_relative_to(".") and ".." not in path.parts
                    and str(path) == file and path.suffix == ".py", f"{key}: bad target path")


def found(row, targets):
    # Counting distinct qualified names preserves the original recall
    # denominator when one definition can appear in several acceptable files.
    return {name for name, file, kind in row["hits"]
            if kind != "import" and file in targets.get(name, ())}


def pair_rows(rows, cases):
    pairs = {key: {} for key in cases}
    for row in rows:
        mode = row["variant"]
        if mode not in MODES:
            continue  # the historical transfer file also includes FTS and graph
        key = row["id"]
        require(key in cases and row["group"] == cases[key]["group"], f"{key}: unknown question")
        require(mode not in pairs[key], f"{key}: duplicate {mode} result")
        require(row["effective"] == "hybrid", f"{key}: semantic fallback")
        require(type(row["tokens"]) is int and 0 <= row["tokens"] <= 2000,
                f"{key}: invalid token budget")
        require(isinstance(row["hits"], list) and len(row["hits"]) <= cases[key]["limit"],
                f"{key}: invalid result count")
        for hit in row["hits"]:
            require(isinstance(hit, list) and len(hit) == 3
                    and all(isinstance(s, str) and s for s in hit), f"{key}: invalid hit")
        require(type(row["ms"]) in (float, int) and math.isfinite(row["ms"]) and row["ms"] >= 0,
                f"{key}: invalid latency")
        targets = row["gold"]
        validate_targets(targets, key)
        recall = len(found(row, targets)) / len(targets)
        require(type(row["recall"]) in (float, int) and round(recall, 6) == row["recall"],
                f"{key}: score disagrees with raw hits")
        pairs[key][mode] = row
    for key, modes in pairs.items():
        require(set(modes) == set(MODES), f"{key}: missing comparison")
        require(modes["hybrid"]["gold"] == modes["definitions"]["gold"],
                f"{key}: labels differ between rankings")
    return pairs


def compare(pairs, cases, group, labels):
    changes = []
    times = {mode: [] for mode in MODES}
    for key, modes in pairs.items():
        if cases[key]["group"] != group:
            continue
        targets = labels[key] if labels is not None else modes["hybrid"]["gold"]
        before, after = (found(modes[m], targets) for m in MODES)
        for mode in MODES:
            times[mode].append(modes[mode]["ms"])
        changes.append(dict(id=key, before=len(before), after=len(after),
                            total=len(targets), lost=sorted(before - after),
                            gained=sorted(after - before)))
    scores = [mean(Fraction(c[field], c["total"]) for c in changes)
              for field in ("before", "after")]
    return dict(count=len(changes), hybrid=round(float(scores[0]), 6),
                definitions=round(float(scores[1]), 6),
                delta_pp=round(float(scores[1] - scores[0]) * 100, 3),
                pass_gate=scores[1] >= scores[0],
                wins=sum(c["after"] > c["before"] for c in changes),
                losses=sum(c["after"] < c["before"] for c in changes),
                ties=sum(c["after"] == c["before"] for c in changes),
                median_ms={m: round(median(times[m]), 3) for m in MODES}, cases=changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transfer", type=Path, default=HERE / "observations.json")
    parser.add_argument("--cookbook", type=Path, default=HERE / "cookbook-results.json")
    parser.add_argument("--group", choices=GROUPS)
    parser.add_argument("--check", action="store_true", help="exit 1 on any group mean recall loss")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--packet", action="store_true", help="print questions without rankings")
    output.add_argument("--json", action="store_true", help="include all target-level changes")
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    if (args.labels or args.packet) and not args.group:
        parser.error("select a --group for review")
    if args.packet and (args.check or args.labels):
        parser.error("packet creation is separate from scoring")
    try:
        transfer, cookbook = read(args.transfer), read(args.cookbook)
        cases = inventory(transfer, cookbook)
        if args.packet:
            print(json.dumps(packet(cases, args.group), indent=2))
            return 0
        labels = reviewer_labels(cases, args.group, args.labels) if args.labels else None
        pairs = pair_rows(transfer["results"] + cookbook["results"], cases)
        groups = (args.group,) if args.group else GROUPS
        reports = {g: compare(pairs, cases, g, labels) for g in groups}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        parser.error(f"invalid comparison: {exc}")

    passed = all(report["pass_gate"] for report in reports.values())
    totals = {field: sum(report[field] for report in reports.values())
              for field in ("count", "wins", "losses", "ties")}
    source = "provided" if args.labels else "original"
    if args.json:
        print(json.dumps(dict(labels=source, pass_gate=passed, totals=totals, groups=reports), indent=2))
    else:
        print(f"Labels: {source} | hybrid vs definitions first | recall, median ms, W/L/T")
        for group, report in reports.items():
            ms = report["median_ms"]
            print(f"{group:9} n={report['count']:2}  {report['hybrid']:6.1%} -> "
                  f"{report['definitions']:6.1%}   {ms['hybrid']:5.1f} -> "
                  f"{ms['definitions']:5.1f}   {report['wins']}/{report['losses']}/{report['ties']}")
            for case in report["cases"]:
                if case["lost"]:
                    print(f"  {case['id']} lost {', '.join(case['lost'])}")
        print(f"{totals['count']} pairs, {totals['wins']} wins, "
              f"{totals['losses']} losses, {totals['ties']} ties")
        print("No mean recall loss per group:", "PASS" if passed else "FAIL")
    return int(args.check and not passed)


if __name__ == "__main__":
    raise SystemExit(main())

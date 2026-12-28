"""Prioritize pytest selectors from a revision-labelled coverage.py JSON export.

The planner reads two Git commits and a local report. It never imports the
target package, collects tests, or changes what the test runner executes.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from codeatlas.revision_impact import pin
from codeatlas.selection_anchors import Anchors, Insertion
from codeatlas.selection_impact import MAX_SOURCE, Evidence

Location = tuple[str, int]
MAX_REPORT = 128 * 1024 * 1024
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True)
    if result.returncode:
        raise ValueError("Could not read both revisions. Run from the Git root with history.")
    return result.stdout


def _changes(repo: Path, base: str, head: str) -> dict[str, str]:
    fields = _git(repo, "diff", "--name-status", "--no-renames", "-z", base, head, "--")
    parts = fields.decode().split("\0")[:-1]
    if len(parts) > 512:
        raise ValueError("Compare at most 256 changed files at a time.")
    return dict(zip(parts[1::2], parts[::2], strict=True))


def _hunks(repo: Path, base: str, head: str, path: str) -> Iterator[tuple[int, int, int, int]]:
    patch = _git(
        repo,
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--unified=0",
        "--inter-hunk-context=0",
        base,
        head,
        "--",
        path,
    )
    for match in HUNK.finditer(patch):
        first, length, start, new_count = map(int, match.groups(b"1"))
        yield first, length, start, new_count


def _lines(repo: Path, base: str, head: str, path: str) -> tuple[set[int], int, list[Insertion]]:
    old: set[int] = set()
    added = 0
    insertions: list[Insertion] = []
    for first, length, start, new_count in _hunks(repo, base, head, path):
        if not length and new_count:
            insertions.append(Insertion(first, start, start + new_count - 1))
        if len(old) + length > 100_000:
            raise ValueError("Compare smaller changes, up to 100,000 old lines per file.")
        old.update(range(first, first + length))
        added += new_count
    return old, added, insertions


def _load_report(report: Path) -> dict[str, Any]:
    with report.open("rb") as stream:
        raw = stream.read(MAX_REPORT + 1)
    if len(raw) > MAX_REPORT:
        raise ValueError("Limit the coverage JSON to 128 MiB with coverage json --include.")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError("Expected coverage.py JSON.") from error
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError("Expected coverage.py JSON with files.")
    meta = data.get("meta")
    if not isinstance(meta, dict) or meta.get("show_contexts") is not True:
        raise ValueError("Export coverage json --show-contexts with pytest --cov-context=test.")

    return data


def _contexts(report: Path, base: str) -> dict[str, dict[str, list[str]]]:
    data = _load_report(report)
    # Validate every label, including files outside the patch. A mixed report
    # could otherwise silently assign one commit's line numbers to another.
    result: dict[str, dict[str, list[str]]] = {}
    observed = False
    for name, file in data["files"].items():
        contexts = file.get("contexts") if isinstance(file, dict) else None
        if not isinstance(contexts, dict):
            raise ValueError("Expected a contexts object for every coverage file.")
        for line, labels in contexts.items():
            if not re.fullmatch(r"[1-9][0-9]*", line) or not isinstance(labels, list):
                raise ValueError("Invalid coverage line or context list.")
            for label in labels:
                if not isinstance(label, str) or label.partition("|")[0] != base:
                    raise ValueError(
                        "Coverage must use only the full --base SHA as static context."
                    )
                if label.endswith("|run") and "::" in label:
                    observed = True
        result[name] = contexts
    if not observed:
        raise ValueError("No pytest run contexts. Record with pytest --cov-context=test.")
    return result


def _selector(label: str, unchanged: set[str]) -> str | None:
    # The parametrization itself can contain a pipe. Split only the outer fields.
    node, _, phase = label.partition("|")[2].rpartition("|")
    path, _, name = node.partition("::")
    if phase == "run" and name and path in unchanged and node.isprintable():
        return node
    return None


def _choose(
    candidates: dict[str, set[Location]], limit: int, ranking: Literal["greedy", "individual"]
) -> tuple[list[dict[str, Any]], set[Location]]:
    """Compare marginal gains with independent counts under the same selector cap."""
    taken: set[Location] = set()
    picks: list[dict[str, Any]] = []
    remaining = set(candidates)
    for _ in range(min(limit, len(remaining))):
        ignored = taken if ranking == "greedy" else set()
        node = min(remaining, key=lambda key: (-len(candidates[key] - ignored), key))
        gain = candidates[node] - taken
        if not gain and ranking == "greedy":
            break
        remaining.remove(node)
        picks.append(dict(nodeid=node, new_hits=[dict(path=p, line=n) for p, n in sorted(gain)]))
        taken.update(gain)
    return picks, taken


def _test_file(path: str) -> bool:
    return path.endswith(".py") and (
        Path(path).name.startswith("test_") or path.endswith("_test.py")
    )


def _changed_tests(changes: dict[str, str]) -> list[str]:
    """Repository-relative pytest files that can still be collected at HEAD."""
    return [path for path, status in changes.items() if status != "D" and _test_file(path)]


def _impact_evidence(
    repo: Path,
    old: str,
    new: str,
    path: str,
    source: dict[str, list[str]],
    lines: set[int],
    direct: set[str],
    unchanged: set[str],
    evidence: Evidence,
    anchors: Anchors | None,
    insertions: list[Insertion],
) -> None:
    by_line: dict[int, set[str]] = defaultdict(set)
    same_file: set[str] = set()
    for number, labels in source.items():
        for label in labels:
            node = _selector(label, unchanged)
            if node:
                by_line[int(number)].add(node)
            else:
                doctest = _selector(label, {path})
                if doctest:
                    same_file.add(doctest)
    versions = (f"{old}:{path}", f"{new}:{path}")
    sources = None
    if all(int(_git(repo, "cat-file", "-s", ref)) <= MAX_SOURCE for ref in versions):
        sources = (
            _git(repo, "cat-file", "blob", versions[0]),
            _git(repo, "cat-file", "blob", versions[1]),
        )
    if lines:
        evidence.add(path, sources, lines, by_line, same_file, direct)
    if anchors and insertions:
        anchors.add(path, insertions, sources, by_line)


def plan(
    repo: Path,
    base: str,
    head: str,
    coverage: Path | None,
    limit: int = 5,
    *,
    ranking: Literal["greedy", "individual", "changed", "impact", "anchors"] = "greedy",
) -> dict[str, Any]:
    """Return an advisory first batch with a disjoint accounting of old lines."""
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Use the repository root for --repo.")
    if not 1 <= limit <= 50:
        raise ValueError("Choose a test limit between 1 and 50.")
    old, new = pin(repo, base), pin(repo, head)
    changes = _changes(repo, old, new)
    edited = _changed_tests(changes)
    if ranking == "changed":
        return dict(
            schema=1,
            base=old,
            head=new,
            ranking=ranking,
            changed_tests=edited,
            picks=[],
            review=[path for path in changes if path not in edited],
        )
    if ranking not in {"greedy", "individual", "impact", "anchors"}:
        raise ValueError("Choose greedy, individual, changed, impact or anchors ranking.")
    if coverage is None:
        raise ValueError("Provide --coverage-json or use --ranking changed for edited tests only.")
    contexts = _contexts(coverage, old)
    tracked = _git(repo, "ls-tree", "-rz", "--name-only", new).decode().split("\0")
    unchanged = set(tracked) - changes.keys() - {""}
    candidates: dict[str, set[Location]] = defaultdict(set)
    before: dict[str, set[int]] = {}
    added: dict[str, int] = {}
    review = []
    evidence = Evidence()
    anchors = Anchors() if ranking == "anchors" else None

    for path in changes:
        if path in edited:
            continue
        name = Path(path).name
        if not path.endswith(".py") or name == "conftest.py" or _test_file(path):
            review.append(path)
        else:
            lines, additions, insertions = _lines(repo, old, new, path)
            if not lines and not additions:  # e.g. binary, mode-only or empty file
                review.append(path)
                continue
            before[path], added[path] = lines, additions
            source = contexts.get(path, {})
            direct = set()
            for line in lines:
                for label in source.get(str(line), []):
                    node = _selector(label, unchanged)
                    if node:
                        candidates[node].add((path, line))
                        direct.add(node)
            if (
                ranking in {"impact", "anchors"}
                and changes[path] == "M"
                and ((lines and source) or (anchors and insertions))
            ):
                _impact_evidence(
                    repo,
                    old,
                    new,
                    path,
                    source,
                    lines,
                    direct,
                    unchanged,
                    evidence,
                    anchors,
                    insertions,
                )

    if ranking in {"impact", "anchors"}:
        picks, chosen = _choose(candidates, limit, "greedy")
        evidence.extend(picks, set(candidates), limit)
    else:
        picks, chosen = _choose(candidates, limit, ranking)
    observed = {loc for hits in candidates.values() for loc in hits}
    deferred = observed - chosen
    files = []
    for path, lines in before.items():
        files.append(
            dict(
                path=path,
                in_report=path in contexts,
                old_lines=len(lines),
                added_lines=added[path],
                deferred=sorted(n for n in lines if (path, n) in deferred),
                unobserved=sorted(n for n in lines if (path, n) not in observed),
            )
        )
    result = dict(
        schema=1,
        base=old,
        head=new,
        limit=limit,
        ranking=ranking,
        candidates=len(candidates.keys() | evidence.uses.keys()),
        old_lines=sum(map(len, before.values())),
        observed=len(observed),
        selected=len(chosen),
        added_lines=sum(added.values()),
        picks=picks,
        files=files,
        changed_tests=edited,
        review=review,
    )
    if ranking in {"impact", "anchors"}:
        result["impact"] = {
            "observed_uses": len({site for sites in evidence.uses.values() for site in sites}),
            "selected_uses": sum(len(pick["new_uses"]) for pick in picks),
            "skipped": evidence.skipped,
        }
    if anchors:
        result["anchors"] = anchors.extend(picks, limit)
        result["candidates"] = len(
            candidates.keys() | evidence.uses.keys() | anchors.candidates.keys()
        )
    return result


def manifest(result: dict[str, Any]) -> dict[str, Any]:
    """Export only the ordered execution request, never a claim of completion."""
    return {
        "schema": "stratum.test-plan.v1",
        "base": result["base"],
        "head": result["head"],
        "changed_tests": result["changed_tests"],
        "selectors": [pick["nodeid"] for pick in result["picks"]],
    }


def render(result: dict[str, Any]) -> str:
    revisions = f"{result['base'][:12]} → {result['head'][:12]}"
    changed_only = result.get("ranking") == "changed"
    if changed_only:
        lines = [f"Changed tests only · {revisions}"]
        if not result["changed_tests"]:
            lines.append("No changed test files. Proceed to the full suite.")
    else:
        lines = [
            f"Prior line evidence · {revisions}",
            f"{result['selected']} of {result['old_lines']} replaced or removed lines in this batch · "
            f"{result['observed'] - result['selected']} deferred · "
            f"{result['old_lines'] - result['observed']} without usable observations",
            f"New-side Python lines without baseline evidence · {result['added_lines']}",
        ]
    if "impact" in result:
        summary = result["impact"]
        lines.append(
            f"Import consumers · {summary['selected_uses']} of {summary['observed_uses']} inferred uses selected"
        )
        for path in summary["skipped"]:
            lines.append(f"Import analysis unavailable · {path!r}")
    if "anchors" in result:
        sites = result["anchors"]["insertions"]
        lines.append(
            f"Insertion boundaries · {result['anchors']['selected']} of {len(sites)} anchored by this batch"
        )
        for site in sites:
            label = f"   {site['path']!r}:{site['start']}-{site['end']}"
            if "base_line" in site:
                label += f" · {site['side']} statement at base line {site['base_line']}"
            lines.append(label + " · " + site.get("selector", site["status"]))
    for path in result["changed_tests"]:
        lines.append(f"Run changed tests first · {path!r}")
    for i, pick in enumerate(result["picks"], 1):
        hits = pick["new_hits"]
        lines.append(
            f"{i}. {pick['nodeid']} · +{len(hits)} {'line' if len(hits) == 1 else 'lines'}"
        )
        if "new_uses" in pick:
            lines.append(f"   Other source lines · +{pick['other_lines']}")
            for use in pick["new_uses"][:5]:
                lines.append(
                    f"   Possible {use['kind']} use of {use['name']} in {use['path']!r}:{use['line']}"
                )
        for hit in hits[:5]:
            lines.append(f"   {hit['path']!r}:{hit['line']}")
        if len(hits) > 5 or len(pick.get("new_uses", [])) > 5:
            lines.append("   More evidence in --format json.")
    if not changed_only and not result["picks"]:
        lines.append(
            "No impact selectors matched."
            if "impact" in result
            else "No unchanged test selectors matched."
        )
    for row in result.get("files", []):
        if not row["in_report"] and row["old_lines"]:
            lines.append(f"Missing from coverage · {row['path']!r}")
    for path in result["review"]:
        lines.append(f"Review separately · {path!r}")
    lines.append("Run the full suite before merging. Earlier execution does not prove correctness.")
    return "\n".join(lines)

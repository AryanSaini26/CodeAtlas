"""Reconcile what two coverage.py runs actually exercised on the reviewed revision."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from codeatlas.coverage_plan import _changes, _git, _hunks, _load_report, _test_file
from codeatlas.revision_impact import pin

# A one-item location identifies a statement. A two-item one identifies a
# branch source and destination. Negative destinations denote scope exits.
Location = tuple[int, ...]
STATES = ("both", "full_only", "early_only", "missed", "covered")


@dataclass
class Observations:
    possible: set[Location]
    observed: set[Location]
    excluded: set[int]


def _locations(file: dict[str, Any], name: str, *, branches: bool = False) -> set[Location]:
    values = file.get(name)
    if not isinstance(values, list):
        raise ValueError(f"Missing or malformed coverage field {name}.")
    result: set[Location] = set()
    for value in values:
        point: Location
        if branches:
            if not isinstance(value, list) or len(value) != 2:
                raise ValueError("Each branch needs a source and a destination.")
            source, destination = value
            if type(destination) is not int or destination == 0:
                raise ValueError("Invalid branch destination.")
            point = (source, destination)
        else:
            source = value
            point = (source,)
        if type(source) is not int or source < 1 or point in result:
            raise ValueError(f"Invalid or duplicated location in {name}.")
        result.add(point)
    return result


def _extract(file: dict[str, Any]) -> Observations:
    seen = _locations(file, "executed_lines")
    missed = _locations(file, "missing_lines")
    excluded = _locations(file, "excluded_lines")
    # Excluded statements can still generate execution events.
    seen -= excluded
    taken = _locations(file, "executed_branches", branches=True)
    other = _locations(file, "missing_branches", branches=True)
    summary = file.get("summary")
    expected = {
        "num_statements": len(seen) + len(missed),
        "covered_lines": len(seen),
        "missing_lines": len(missed),
        "excluded_lines": len(excluded),
        "num_branches": len(taken) + len(other),
        "covered_branches": len(taken),
        "missing_branches": len(other),
    }
    if not isinstance(summary, dict) or any(
        type(summary.get(k)) is not int or summary[k] != v for k, v in expected.items()
    ):
        raise ValueError("Coverage detail and file summary disagree.")
    if seen & missed or missed & excluded or taken & other:
        raise ValueError("Coverage observations conflict.")
    statements = seen | missed
    if any((source,) not in seen for source, _ in taken) or any(
        (source,) not in statements for source, _ in other
    ):
        raise ValueError("Branch source disagrees with statement evidence.")
    return Observations(statements | taken | other, seen | taken, {point[0] for point in excluded})


def _read(path: Path, head: str, scope: set[str]) -> dict[str, Observations]:
    report = _load_report(path)
    if report["meta"].get("branch_coverage") is not True:
        raise ValueError("Record branch coverage in each report with --cov-branch.")
    result = {}
    labelled = False
    for name, file in report["files"].items():
        if not isinstance(file, dict) or not isinstance(file.get("contexts"), dict):
            raise ValueError("Every file needs a coverage contexts object.")
        # coverage.py maps some physical events to a logical statement with a
        # different line number. Validate labels at file level, not by line.
        matched = False
        for key, labels in file["contexts"].items():
            if (
                not key.isascii()
                or not key.isdecimal()
                or key.startswith("0")
                or not isinstance(labels, list)
            ):
                raise ValueError("Invalid coverage context list.")
            for label in labels:
                if not isinstance(label, str) or label.partition("|")[0] != head:
                    raise ValueError(
                        "Coverage must use only the full --head SHA as static context."
                    )
                matched = labelled = True
        if file.get("executed_lines") and not matched:
            raise ValueError("Executed file is missing the --head label.")
        if name in scope:
            result[name] = _extract(file)
    if not labelled:
        raise ValueError("Each report must include a coverage context for --head.")
    return result


def _classify(point: Location, full: Observations, early: Observations | None) -> str:
    if point in full.observed:
        if early is None:
            return "covered"
        return "both" if point in early.observed else "full_only"
    return "early_only" if early and point in early.observed else "missed"


def audit(
    repo: Path, base: str, head: str, full_json: Path, early_json: Path | None = None
) -> dict[str, Any]:
    """Use zero-context head lines and keep missing files separate from missed statements."""
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Run from the Git root.")
    old, new = pin(repo, base), pin(repo, head)
    changes = _changes(repo, old, new)
    targets = {
        path
        for path, status in changes.items()
        if status != "D"
        and path.endswith(".py")
        and not _test_file(path)
        and Path(path).name != "conftest.py"
    }
    full = _read(full_json, new, targets)
    first = _read(early_json, new, targets) if early_json else {}
    files = []
    counts: dict[str, Any] = dict(
        statements=dict.fromkeys(STATES, 0),
        branches=dict.fromkeys(STATES, 0),
        added_lines=0,
        excluded_lines=0,
        non_statement_lines=0,
        unreported_lines=0,
        missing_full_files=0,
        missing_early_files=0,
        unreadable_files=0,
    )
    review = set(changes) - targets
    for path in sorted(targets):
        added: set[int] = set()
        any_hunk = False
        for _, _, start, size in _hunks(repo, old, new, path):
            any_hunk = True
            if len(added) + size > 100_000:
                raise ValueError("Compare at most 100,000 new lines per file.")
            added.update(range(start, start + size))
        if not added:
            review.add(path)
            if not any_hunk:
                counts["unreadable_files"] += 1
            continue
        counts["added_lines"] += len(added)
        row: dict[str, Any] = dict(path=path, added_lines=len(added))
        files.append(row)
        if path not in full:
            row["status"] = "missing_full"
            counts["missing_full_files"] += 1
            counts["unreported_lines"] += len(added)
            continue
        reference = full[path]
        early = first.get(path)
        if early and (early.possible != reference.possible or early.excluded != reference.excluded):
            raise ValueError(
                f"Different statements, exclusions or branch destinations in {path!r}."
            )
        row["status"] = "compared" if early else "reference"
        if early_json and not early:
            row["status"] = "missing_early"
            counts["missing_early_files"] += 1
        row["excluded"] = sorted(added & reference.excluded)
        counts["excluded_lines"] += len(row["excluded"])
        row.update(statements={key: [] for key in STATES}, branches={key: [] for key in STATES})
        n = 0
        for point in sorted(reference.possible):
            if point[0] not in added:
                continue
            state = _classify(point, reference, early)
            kind = "statements" if len(point) == 1 else "branches"
            row[kind][state].append(point[0] if len(point) == 1 else list(point))
            counts[kind][state] += 1
            n += int(len(point) == 1)
        row["non_statement_lines"] = len(added) - len(row["excluded"]) - n
        counts["non_statement_lines"] += row["non_statement_lines"]
    gaps = any(
        counts[k] for k in ("missing_full_files", "missing_early_files", "unreadable_files")
    ) or any(counts[k]["missed"] or counts[k]["early_only"] for k in ("statements", "branches"))
    return dict(
        schema="stratum.patch-audit.v1",
        base=old,
        head=new,
        paired=early_json is not None,
        has_gaps=gaps,
        counts=counts,
        files=files,
        review=sorted(review),
    )


def render(result: dict[str, Any]) -> str:
    lines = [f"Patch audit · {result['base'][:12]} → {result['head'][:12]}"]
    totals = result["counts"]
    for kind in ("statements", "branches"):
        counts = totals[kind]
        covered = counts["both"] + counts["full_only"] + counts["covered"]
        label = "Changed statements" if kind == "statements" else "Branch exits from changed lines"
        text = f"{label} · {covered}/{sum(counts.values())} in reference run"
        if result["paired"]:
            text += f" · {counts['full_only']} gained · {counts['early_only']} early only"
        lines.append(text)
    for file in result["files"]:
        lines.append(f"{file['path']!r} · {file['status'].replace('_', ' ')}")
        if file["status"] == "missing_full":
            continue
        for state in ("missed", "early_only", "full_only"):
            items = [str(n) for n in file["statements"][state]]
            items.extend(f"{a} → {b if b > 0 else 'exit'}" for a, b in file["branches"][state])
            if items:
                suffix = f" and {len(items) - 12} more" if len(items) > 12 else ""
                lines.append(f"   {state.replace('_', ' ')} · {', '.join(items[:12])}{suffix}")
    lines.append(
        f"Excluded lines · {totals['excluded_lines']} · No file evidence · {totals['unreported_lines']} lines"
    )
    if totals["unreadable_files"]:
        lines.append(f"No readable text diff · {totals['unreadable_files']} files")
    for path in result["review"]:
        lines.append(f"Review separately · {path!r}")
    lines.append("Execution alone does not verify assertions or a passing suite.")
    return "\n".join(lines)


def markdown(result: dict[str, Any]) -> str:
    """Bound the job summary and keep filenames in a literal block."""
    lines = [
        "### Python patch coverage",
        "",
        f"`{result['base'][:12]}` → `{result['head'][:12]}`",
        "",
    ]
    if result["paired"]:
        lines.extend(
            [
                "| Changed evidence | Both | Full only | Early only | Missed | Full hit without pair |",
                "| --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for kind, title in (("statements", "Statements"), ("branches", "Branch exits")):
            counts = result["counts"][kind]
            lines.append(
                "| " + title + " | " + " | ".join(str(counts[key]) for key in STATES) + " |"
            )
        lines.append("")
    details = render(result).splitlines()[1:]
    body = "\n".join(details).replace("`", r"\x60")
    if len(body) > 16_384:
        body = body[:16_384] + "\n… More details in --format json."
    lines.extend(["```text", body, "```"])
    return "\n".join(lines)

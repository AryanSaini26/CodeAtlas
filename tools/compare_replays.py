"""Compare the default and declaration rankers on pre-fix reports from one Git repo."""

import argparse
import json
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codeatlas.investigation.replay import replay  # noqa: E402
from codeatlas.investigation.report import MAX_REPORT  # noqa: E402


def resolve_cases(repo, cases):
    """Pin both runs to the same commits, even when the input uses moving refs."""
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide a nonempty JSON array of fixes and reports.")
    pinned = {}
    for number, case in enumerate(cases, 1):
        if (
            not isinstance(case, dict)
            or set(case) != {"fix", "report"}
            or not all(isinstance(v, str) and v.strip() and "\0" not in v for v in case.values())
            or len(case["report"]) > MAX_REPORT
        ):
            raise ValueError(f"Case {number} needs a fix and a 1–{MAX_REPORT} character report.")
        proc = subprocess.run(
            ["git", "rev-parse", "--verify", "--end-of-options", case["fix"] + "^{commit}"],
            cwd=repo,
            capture_output=True,
        )
        if proc.returncode:
            raise ValueError(f"Case {number} needs a local fix commit.")
        commit = proc.stdout.decode("ascii").strip()
        if commit in pinned:
            raise ValueError(f"Case {number} repeats a fix commit.")
        pinned[commit] = case["report"]
    return pinned


def compare(repo, cases, limit, budget):
    rows = []
    for number, (fix, report) in enumerate(resolve_cases(repo, cases).items(), 1):
        # Use the exact packets a developer receives. Each replay searches the
        # parent in isolation before using changed paths to score that packet.
        try:
            default, definitions = (
                json.loads(replay(repo, report, fix, limit=limit, budget=budget, definitions=mode))
                for mode in (False, True)
            )
        except (OSError, RuntimeError, ValueError, sqlite3.Error, tarfile.TarError):
            raise ValueError(
                f"Case {number} failed. Check for a single-parent fix with history and Python files."
            ) from None
        if default["eligible_files"] != definitions["eligible_files"]:
            raise ValueError(f"Case {number} changed during replay.")
        rows.append(
            dict(
                case=number,
                eligible_files=default["eligible_files"],
                default=default["first_hit_rank"],
                definitions=definitions["first_hit_rank"],
            )
        )

    scored = [row for row in rows if row["eligible_files"]]
    coverage = []
    for k in range(1, limit + 1):
        baseline, candidate = (
            {r["case"] for r in scored if r[key] is not None and r[key] <= k}
            for key in ("default", "definitions")
        )
        coverage.append(
            dict(
                files=k,
                default=len(baseline),
                definitions=len(candidate),
                gained=sorted(candidate - baseline),
                lost=sorted(baseline - candidate),
            )
        )
    return dict(schema=1, bytes=budget, scored=len(scored), coverage=coverage, cases=rows)


def summary(result):
    yield f"Scored {result['scored']} of {len(result['cases'])} fixes · {result['bytes']} bytes per packet"
    yield "Files  Default  Definitions  Gained / lost (case numbers)"
    for row in result["coverage"]:
        gained, lost = (", ".join(map(str, row[key])) or "–" for key in ("gained", "lost"))
        yield f"{row['files']:5}  {row['default']:7}  {row['definitions']:11}  {gained} / {lost}"
    skipped = [str(r["case"]) for r in result["cases"] if not r["eligible_files"]]
    if skipped:
        yield "No eligible files in cases " + ", ".join(skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="JSON array of {fix, report} objects")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--bytes", type=int, default=8192, help="Budget for each investigation")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--fail-on-loss", action="store_true", help="Exit 1 on a lost hit at any reported cutoff"
    )
    args = parser.parse_args()
    if not 1024 <= args.bytes <= 1048576:
        parser.error("Choose a byte budget between 1024 and 1048576.")
    try:
        cases = json.loads(args.manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        parser.error("Cannot read a UTF-8 JSON manifest.")
    try:
        result = compare(args.repo, cases, args.limit, args.bytes)
    except (OSError, UnicodeError):
        parser.error("Check the local Git repository and input encoding.")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result) if args.json else "\n".join(summary(result)))
    if args.fail_on_loss:
        if not result["scored"]:
            parser.error("No scorable fixes. Cannot check for lost hits.")
        if any(row["lost"] for row in result["coverage"]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()

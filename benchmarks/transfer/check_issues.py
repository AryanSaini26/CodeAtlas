"""Recompute every file hit and report all six repositories, including misses."""

import json
from pathlib import Path

HERE = Path(__file__).parent


def score(rows, key, k):
    return sum(bool(set(r[key][:k]) & set(r["targets"])) for r in rows)


def main():
    seen = set()
    lines = [
        "# Can an issue title locate the file before the fix?",
        "",
        "The initial symbol search missed six more issues than plain file search. "
        "I added a source command, then froze its ranking logic before inspecting the "
        "second sample. Each query is the first line of the SWE-bench problem statement. "
        "Only the base snapshot is indexed. Changed paths are used only for scoring.",
        "",
        "The six repositories were absent from the earlier 18-repository fix-title "
        "study. The two samples share repositories but exclude overlapping issue IDs. "
        "The second sample excludes all 300 Lite IDs. Up to ten instances per repository "
        "are taken in lexicographic ID order. No outcome filter is used.",
        "",
        "A hit means a modified Python source file appeared in the first one or five "
        "results. A miss, including no results, stays in the denominator. Tests, docs, "
        "top-level files and non-Python files are outside this evaluation. The reference "
        "control uses SQLite BM25 on the path and full source. The new mode weights paths "
        "and definitions and repeats identifier phrases. This measures localization only.",
        "",
    ]
    for file, label, expected, run in [
        ("issue", "SWE-bench Lite", 41, 50735161538),
        ("verified", "SWE-bench Verified", 51, 50735842573),
    ]:
        data = json.loads((HERE / f"{file}-run.json").read_text())
        rows = data["rows"]
        keys = ["symbols", "lexical"] + (["enhanced"] if file == "verified" else [])
        assert len(rows) == expected
        for row in rows:
            assert row["instance"] not in seen
            seen.add(row["instance"])
            for key in keys:
                assert len(set(row[key])) == len(row[key]) <= 5
            assert len(row["revision"]) == 40 and len(row["issue_sha256"]) == 64
        repos = sorted({r["instance"].split("__")[0] for r in rows})
        assert len(repos) == 6
        cols = ["Repository", "Issues", *[k + " @1 / @5" for k in keys]]
        lines += [
            f"## {label}",
            "",
            f"[Per-issue paths and ranks]({file}-run.json) · "
            f"[Workflow](https://github.com/AryanSaini26/CodeAtlas/actions/runs/{run})",
            "",
            " | ".join(cols),
            " | ".join(["---"] * len(cols)),
        ]
        for repo in [*repos, "All"]:
            subset = [r for r in rows if repo == "All" or r["instance"].startswith(repo + "__")]
            lines.append(
                " | ".join(
                    [
                        repo,
                        str(len(subset)),
                        *[f"{score(subset, key, 1)} / {score(subset, key, 5)}" for key in keys],
                    ]
                )
            )
        lines.append("")
    lines += [
        "The two-hit top-five difference over full-text search is small. "
        "This sample does not establish a universal advantage. The original command "
        "still uses the persistent symbol index. The new command scans committed "
        "Python files in memory and trades startup time for coverage.",
        "",
        "Recompute the tables with `python benchmarks/transfer/check_issues.py`. "
        "For the network replay install the project and pyarrow, then run "
        "`python benchmarks/transfer/issues.py --verified`. Omit the flag for Lite. "
        "The live command also includes tracked tests and skips files above 2 MB. "
        "The reproduction uses the source-only corpus described above.",
        "",
    ]
    (HERE / "issues.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()

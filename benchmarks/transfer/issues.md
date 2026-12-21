# Can an issue title locate the file before the fix?

The initial symbol search missed six more issues than plain file search. I added a source command, then froze its ranking logic before inspecting the second sample. Each query is the first line of the SWE-bench problem statement. Only the base snapshot is indexed. Changed paths are used only for scoring.

The six repositories were absent from the earlier 18-repository fix-title study. The two samples share repositories but exclude overlapping issue IDs. The second sample excludes all 300 Lite IDs. Up to ten instances per repository are taken in lexicographic ID order. No outcome filter is used.

A hit means a modified Python source file appeared in the first one or five results. A miss, including no results, stays in the denominator. Tests, docs, top-level files and non-Python files are outside this evaluation. The reference control uses SQLite BM25 on the path and full source. The new mode weights paths and definitions and repeats identifier phrases. This measures localization only.

## SWE-bench Lite

[Per-issue paths and ranks](issue-run.json) · [Workflow](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50735161538)

Repository | Issues | symbols @1 / @5 | lexical @1 / @5
--- | --- | --- | ---
astropy | 6 | 3 / 5 | 4 / 5
django | 10 | 3 / 5 | 8 / 8
mwaskom | 4 | 1 / 2 | 0 / 2
pydata | 5 | 2 / 3 | 2 / 4
pylint-dev | 6 | 2 / 3 | 1 / 4
scikit-learn | 10 | 4 / 7 | 3 / 8
All | 41 | 15 / 25 | 18 / 31

## SWE-bench Verified

[Per-issue paths and ranks](verified-run.json) · [Workflow](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50735842573)

Repository | Issues | symbols @1 / @5 | lexical @1 / @5 | enhanced @1 / @5
--- | --- | --- | --- | ---
astropy | 10 | 4 / 6 | 2 / 6 | 3 / 7
django | 10 | 4 / 5 | 6 / 9 | 6 / 9
mwaskom | 2 | 0 / 1 | 0 / 1 | 0 / 1
pydata | 10 | 5 / 10 | 3 / 7 | 4 / 8
pylint-dev | 9 | 3 / 6 | 4 / 7 | 5 / 7
scikit-learn | 10 | 5 / 10 | 8 / 10 | 7 / 10
All | 51 | 21 / 38 | 23 / 40 | 25 / 42

The two-hit top-five difference over full-text search is small. This sample does not establish a universal advantage. The original command still uses the persistent symbol index. The new command scans committed Python files in memory and trades startup time for coverage.

Recompute the tables with `python benchmarks/transfer/check_issues.py`. For the network replay install the project and pyarrow, then run `python benchmarks/transfer/issues.py --verified`. Omit the flag for Lite. The live command also includes tracked tests and skips files above 2 MB. The reproduction uses the source-only corpus described above.

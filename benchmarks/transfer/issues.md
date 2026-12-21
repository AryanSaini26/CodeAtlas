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

Recompute the tables with `python benchmarks/transfer/check_issues.py`. For the network replay install the project and pyarrow, then run `python benchmarks/transfer/issues.py --verified`. Omit the flag for Lite. The default command also includes tracked tests and skips files above 2 MB.

## Does the installed command reproduce the ranking?

I ran both modes of the installed CLI on the same 51 issues. By default, a changed source file came first 10 times and reached the top five 34 times. With `--source-only` the counts were 25 and 42. All 51 filtered lists matched the original ordered paths exactly, including misses. This is a replay, not 51 new issues. The source-only target favors filtering out tests.

Use the default for test failures and standalone scripts. Use the filter for implementation search in Python packages. It skips top-level files, test_*.py and the test, tests, testing and docs directories. Both modes read tracked regular Python files up to 2,000,000 bytes without importing them.

Reproduce with `python benchmarks/transfer/cli_replay.py` after installation with pyarrow, Git and curl. It creates temporary Git repositories from the pre-fix Python files. Each query starts a new process and scans the snapshot. Default ran before filtered each time, so the timings do not isolate a speedup.

[Raw lists and timings](cli-replay.json) · [Reproduction run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50739068962)

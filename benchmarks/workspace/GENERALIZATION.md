# When does the first suggestion help?

The ranking weights stayed fixed. A hit means any file changed by the reference patch surfaced at the stated cutoff. This measures localization, not fixes or time saved. Explicit means the original report matches the ranker's Python path expression, even when the named file is irrelevant.

| Dataset | Python path | Cases | Body first | Combined first | Body top five | Combined top five |
|---|---|---:|---:|---:|---:|---:|
| Verified | yes | 160 | 76 | 111 | 127 | 142 |
| Verified | no | 340 | 162 | 160 | 267 | 268 |
| Disjoint Lite | yes | 45 | 20 | 30 | 36 | 40 |
| Disjoint Lite | no | 135 | 61 | 66 | 97 | 100 |

Rejoined the [published ranks](comparison.csv) to the pinned problem statements by issue and verified revision. The CI scorer also splits fresh results. Across Verified the combined method gained 56 first hits and lost 23. The net gain was concentrated in reports with a path. Path presence correlates with other properties of a report, so this split alone cannot isolate causality.

## Four repositories outside the original twelve

Take the first 25 qualifying non-merge first-parent commits from each pinned tip within 220 candidates. Use only the subject to query package Python files at the parent. Keep modifications and deletions with indexable original files. Compare the current method to source BM25 and a fixed git grep shortcut using the longest identifier-like token, ignoring case and taking files in Git order. This shortcut does not model an interactive developer. No title contained an explicit path. A post-fix subject may leak the answer. Small repositories make top-five hits easier.

| Repository | Grep first / five | BM25 first / five | Combined first / five |
|---|---:|---:|---:|
| cattrs | 4 / 12 | 14 / 24 | 14 / 24 |
| twine | 8 / 14 | 10 / 20 | 10 / 20 |
| marshmallow | 10 / 13 | 16 / 22 | 17 / 22 |
| parsel | 18 / 20 | 17 / 23 | 17 / 23 |
| Total | 40 / 59 | 57 / 89 | 58 / 89 |

Two first-result gains and one loss against BM25. No paired top-five changes. Keep the plain text comparison visible. [All queries, revisions, predictions and labels](heldout.json)

## Reproduction

From the repository root after installing the package and pyarrow 20.0.0, use a temporary checkout with Git and network access. The split reads the original ranks. The regular workspace workflow rebuilds those ranks independently.

```bash
export PYTHONPATH=src:tools
python benchmarks/workspace/verified.py prepare
python benchmarks/workspace/heldout.py split
python benchmarks/workspace/heldout.py
python benchmarks/workspace/heldout.py probes
python benchmarks/workspace/check_issue.py
```

One local Linux x86-64 Python 3.12 run with 10,000 synthetic paths and 101 probes per method recorded medians of 13.24 µs indexed and 12,590 µs scanning. This isolates path matching in a warm in-memory SQLite database, index first. Building and storing one alias per file costs extra. It excludes full-text search, I/O and build time. Deep inputs take the bounded-memory fallback. The update and alias migration share the revision transaction.

## Optional developer pilot

[Try matched tasks](https://aryansaini.dev/demo/stratum/#experiment). Start with a randomized tool, switch tools for a different prompt in the same repository and record elapsed time, incorrect first picks and skips. Treat a missing answer in the top five as a retrieval miss. Keep incomplete sessions separate. Do not repeat a case within a session. Report prior exposure, later voluntary reuse and any sharing separately. No remote collection. No developer outcomes have been inferred from the benchmark.

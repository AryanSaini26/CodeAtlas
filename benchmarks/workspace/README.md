# Revision benchmarks

Run **Revision consistency and issue retrieval** on a fork. It uses disposable runners with public read access, never imports the inspected repositories and publishes per-query results. The recorded [run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50831366019) used CPython 3.12. Query IDs overlap the earlier experiments. The second group excludes every ID in both earlier issue studies.

| Method | All 500 top 1 | All 500 top 5 | Disjoint 435 top 1 | Disjoint 435 top 5 |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 201 | 361 | 173 | 311 |
| Weighted source | 230 | 368 | 197 | 316 |
| Import reranking | 226 | 370 | 194 | 318 |

Each first line queries only its own Git base. A hit means any original Python package path modified or deleted by the reference patch appeared at the requested depth. The reference paths never enter ranking. The lexical control uses the same parsed query, with equal path and body weights and no identifier weight. Source weighting gives identifiers and paths more influence. The experimental reranker boosts import neighbors of the first five hits within the first 50 candidates. On all 500 it gained five top-five hits and lost three. These are file-localization outcomes, not resolved issues or evidence of a statistically significant improvement. [Ranks](ranks.csv) use zero for misses.

## Index changes and readers

[Consistency](consistency.py) streams historical changes in reverse commit order from Poetry into an initially empty, partial source tree. Each batch collapses repeated paths to the latest observed operation. The 1,000 operations include 15 deletion requests and do not represent 1,000 commits. Each checkpoint compares paths and hashes, symbols, relationship endpoints and confidence, and selected FTS results against a clean build. A separate rename and delete fixture exercises unchanged callers. Timings exclude obtaining the inputs and comparing outputs.

A revision transaction on the writer connection updates the files, drops disappeared files under the configured root and resolves original targets again. Use a separate connection and a read transaction for snapshot queries. The engine checks for deletions on disk. An existing file that merely becomes ignored is outside that guarantee. Earlier resolved edges without original tokens are refreshed from source. Keep one repository root per symbol database.

## Cross-project search

The separate [workspace CLI](../../tools/workspace_search.py) builds a persistent SQLite source index. It approximates static absolute Python imports with text patterns and ignores ambiguous module names. Dynamic, relative and re-exported imports may be missed. The cache key includes the ordered repository roots, HEAD revisions and ranking version. A changed revision replaces the workspace in a transaction. Use a private database since it contains committed source. A cache hit requires the identical issue title and revision.

The [scale script](scale.py) read 5,019,009 Python lines from 12,559 files, recording 26,189 import edges. Fetch and indexing took 56.36 s together. Python process CPU time was 12.76 s, peak resident memory was 111,028 KiB, and the database occupied 273,653,760 bytes. Across 22 cookbook queries, uncached p95 was 138.47 ms and repeated lookups after reopening SQLite took 0.066 ms at p95. All returned rankings matched. The timing excludes interpreter startup. The operating system could retain file pages. This measures source search and import extraction, separate from the full Tree-sitter graph.

## What changes when a developer provides the whole issue?

[Run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50840128456) · [All 680 ranks](comparison.csv) · [Ranking code](../../tools/issue_search.py)

Each issue queries a snapshot at its own base commit. The CLI option `--explain` contributes reciprocal ranks from title, issue text and code identifiers with weights 1, 0.65 and 0.85 and constant 5. It adds 0.27 for an explicit matching package path. It returns the five highest-scoring paths with their evidence. An explicit path in the issue can make localization easy. The raw issue is bounded to 16,384 characters, with a 4,096-character limit for the normal text query. No gold path enters the index or the ranker.

| Query | Verified top 1 | Verified top 5 | Disjoint Lite top 1 | Disjoint Lite top 5 |
| --- | ---: | ---: | ---: | ---: |
| Weighted title | 230 | 368 | 61 | 119 |
| Title and imports | 226 | 370 | 65 | 120 |
| Weighted issue text | 238 | 394 | 81 | 133 |
| Combined | 271 | 410 | 96 | 140 |
| Total | 500 | 500 | 180 | 180 |

The 180 Lite issues exclude all Verified IDs and all IDs in the three listed prior issue runs. Some repositories recur. The stronger text baseline matters. On Verified the combined ranker gained 34 top-five hits and lost 18 versus plain issue text. With 5,000 paired bootstrap samples, the central 95% interval for the net gain was +2 to +30 hits. The disjoint set had 12 gains and five losses, with an interval from −1 to +15. That interval includes zero. It resamples issues, not repositories. Ranks of zero mean a miss. Files from outside Python packages are excluded as in the original study.

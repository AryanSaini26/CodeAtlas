# When a bug report has no filename

Weighted BM25 ranks a file from the patch first on 319 of 680 reports. The default combined ranker hits 367. Among the 475 reports with no Python path the results are much closer, 223 and 226 respectively. [Per-issue comparisons](PATHS.md) use pre-fix revisions and the same file budget. The 259 figure in earlier summaries used a simpler lexical baseline.

Try `stratum investigate --definitions 'refund_total() omits delivery'` or `stratum-trace --definitions --file failure.txt --fixed-by HEAD` to compare a known fix locally. The option looks for exact, case-sensitive declarations across all indexed sources, including files outside the original top 30. It considers eight identifiers, requires a unique file and stops checking an identifier when a tokenized match exceeds 16 files. Ambiguity, ordinary prose and explicit paths leave the original ranking alone. Decorators, dynamic attributes and re-exports can lead to a wrong file. A unique definition is a lead, not a root-cause label.

## Reading the results

The [retrieval workflow](../../.github/workflows/workspace.yml) recomputes weighted BM25, combined ranking and the candidate against 500 Verified and 180 disjoint Lite reports. Read the DECLARATIONS lines in the score job for paired gains and losses at one and five files. All cases stay in the denominator. The existing benchmark informed development.

The prepare job also checks [12 public issue titles](title_cases.json) across Click, Werkzeug, attrs and Black. This small convenience sample uses public fix references, one per issue, with no explicit Python path. It includes feature requests. The original title may have been edited. Search runs on the first parent before reading modified or deleted paths from the fix. No target code is executed. Run `PYTHONPATH=src:tools python benchmarks/workspace/paired_rank.py` with public Git access to repeat it. Treat it separately from the historical benchmark. Neither experiment measures time saved.

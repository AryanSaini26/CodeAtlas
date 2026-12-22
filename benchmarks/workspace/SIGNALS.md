# Does one hop help when the issue gives no Python path?

[56 issues and per-query observations](signals.json) · [Recompute](signals.py) · [Implementation](../../tools/rank_signals.py)

I kept the current search as the default. Without a path, the extra signals moved three fixes to first place, yet plain BM25 still found two more than the experiment. In [Black #4510](https://github.com/psf/black/issues/4510), BM25 put trans.py first. The experiment sent me to linegen.py and pushed the changed file to second. In [Black #2795](https://github.com/psf/black/issues/2795), the new signals moved the right file to first.

| Query | Method | First | Top 5 | MRR@5 | p95 ms | Max bytes |
|---|---|---:|---:|---:|---:|---:|
| No path (39) | Body BM25 | 22 | 34 | .685 | 4.69 | 65724 |
| | Current | 17 | 33 | .591 | 9.71 | 70647 |
| | + definitions | 17 | 34 | .596 | 12.32 | 70647 |
| | + imports | 20 | 33 | .642 | 11.52 | 72023 |
| | + both | 20 | 33 | .642 | 12.77 | 70647 |
| Path (17) | Body BM25 | 9 | 13 | .647 | 4.45 | 65724 |
| | Current | 12 | 15 | .794 | 11.00 | 73446 |
| | + definitions | 14 | 15 | .853 | 11.44 | 73446 |
| | + imports | 12 | 15 | .794 | 19.21 | 73446 |
| | + both | 14 | 15 | .853 | 12.93 | 73446 |

I searched recent non-merge fixes in shallow histories of HTTPX, Black, pip, Rich and Click for a single closing reference and a modified or deleted package Python file. I took up to 18 distinct references per repository in log order. All 56 linked issues predated the fixing commit and had indexable labels. Titles and bodies were fetched together, capped at 16,384 characters and hashed. Text may have been edited since the fix. A path is a match to the existing slash-qualified Python path regex. This small convenience sample is separate from SWE-bench. It excludes new-file-only fixes and can't measure review speed.

Each method uses the parent revision. The baseline runs the same body query directly. The current method combines title, body, identifier and path evidence. The experiment reranks existing candidates using exact definition names and/or one-hop import neighbors of the first five original seeds. Votes decay with seed rank and incoming degree. It misses relative imports. One point for a changed file at rank one, half at rank two and so on through five, zero otherwise, averaged over all cases gives MRR@5. Timing is nearest-rank p95 across medians of five warm in-memory searches in a shared Linux workspace. Methods rotate by issue. Max bytes are peak Python allocations on a separate invocation, excluding native SQLite memory and indexing.

From the installed checkout, use the first command to rescore. The second repeats retrieval with Git and authenticated GitHub CLI. It stops if issue text has changed. No target code is executed.

~~~sh
PYTHONPATH=src:tools python benchmarks/workspace/signals.py
PYTHONPATH=src:tools python benchmarks/workspace/signals.py "$(mktemp -d)"
PYTHONPATH=src:tools python tools/workspace_search.py 'BadInput in request parser' . --signal both --db "$(mktemp)"
~~~

For a separate [timed pilot](https://aryansaini.dev/demo/stratum/?pilot=1), alternate tool and prompt order between volunteers. Use a fresh pair per participant, collect exported results only with consent and run tools/review_sessions.py on the local files. Report shown-first counts, availability, skips, wrong picks and elapsed time including skips alongside completed-pair timing. No human timings are included here.

## What happens back on the original 680 issues?

I rebuilt every pre-fix index for a regression check. The baseline ten-result CSV matched the [original](equal_budget.csv) byte for byte. The same optional weights that I used on the 56 issues above produced the following [per-issue ranks](signals_transfer.csv). These issues influenced the original search design. They do not constitute a new holdout.

| Method | First | Top five | Top ten | MRR@10 | First gains / losses vs current |
|---|---:|---:|---:|---:|---:|
| Current | 367 | 550 | 602 | .6547 | — |
| + definitions | 375 | 547 | 602 | .6633 | 27 / 19 |
| + imports | 355 | 548 | 604 | .6444 | 4 / 16 |
| + both | 373 | 548 | 604 | .6618 | 31 / 25 |

Across the 475 reports without paths, both signals gained 25 first hits and lost 19 (226 to 232). The count at ten held at 411. Among 205 path-bearing reports, first hits stayed at 141, with six gains and six losses. The combined method lost two top-five hits across all 680 cases. Looking only at the 604 top-ten hits would hide this cost. I kept the defaults.

Recompute the table from the repository root. For a fresh replay prepare queries and mirrors as described in the [equal-budget study](EQUAL_BUDGET.md). The script checks every baseline rank and path flag against the earlier CSV.

~~~sh
PYTHONPATH=src:tools python benchmarks/workspace/signals_transfer.py benchmarks/workspace/signals_transfer.csv
PYTHONPATH=src:tools python benchmarks/workspace/signals_transfer.py queries.json mirrors replay-signals.csv
~~~

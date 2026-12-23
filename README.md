# Stratum · CodeAtlas

**Which callers could break if a function changes?** CodeAtlas uses Tree-sitter and SQLite to turn a repository into a searchable graph. Stratum lets developers and coding agents query that graph through a web UI, CLI, HTTP API and **30 MCP tools**.

**[Search Stratum’s source](https://aryansaini.dev/demo/stratum/?symbol=search%2Flocalize.py%3A28)** · Inspect `rank_files` and trace its caller across a snapshot of 172 Python functions. [Try the three-function example](https://aryansaini.dev/#try-stratum).

**[30-second demo](https://aryansaini.dev/demo/stratum/)** · [CI](https://github.com/AryanSaini26/CodeAtlas/actions/workflows/ci.yml) · [Fresh issue study](benchmarks/workspace/SIGNALS.md)

**[Does the new excerpt help outside Django?](benchmarks/workspace/ADAPTIVE.md)** In the same 8 KiB budget, syntax-aware excerpts put a changed line in view for 226 of 530 eligible issues, up from 180. Django accounted for 23 of the 46 additional hits. Excluding it leaves a net gain of 23. Results improved in six repositories and tied in six. Run `python benchmarks/workspace/compare_excerpts.py` to exclude each repository in turn. This measures visibility before a fix.

Adding one-hop import evidence put a changed file first on **20 of 39 path-free issues**, up from 17. Plain BM25 got 22, so the new option stays experimental. Recompute the tables from the checkout with `PYTHONPATH=src:tools python benchmarks/workspace/signals.py`.

## Can the reader see the line that changed?

[Adaptive source excerpts](benchmarks/workspace/ADAPTIVE.md) located a changed line in **226 of 530** scorable issues, up from 180 under the same 8 KiB limit. I measured 62 gains and 16 regressions. On a separate 2026 sample, the improvement narrowed to one case. The VS Code extension exposes this as an opt-in command.

## Which ten files should I read?

I replayed 680 bug reports at their original Git revisions. At the same ten-file limit, the combined ranking found a file in the reference fix for **602 reports**, compared with 578 for BM25 and 593 for a mixed ranking. The combined method gained 34 matches and lost ten against BM25. I kept five suggestions as the default for shorter reviews.

[Compare rankings](https://aryansaini.dev/demo/stratum/#decision) · [Reproduce the benchmark](benchmarks/workspace/EQUAL_BUDGET.md) · [All 680 ranks](benchmarks/workspace/equal_budget.csv)

Use `--limit 10` for ten suggestions with evidence or `--compare-ten` for all three rankings in one read transaction.

## When the first five files miss

[Try a second search](https://aryansaini.dev/demo/stratum/#decision) · [Replay the ranks](benchmarks/workspace/second_look.py) · [Rebuild 100 historical indexes](benchmarks/workspace/check_expansion.py)

Use `--second-look` to append up to five unseen full-text matches, each marked `fallback`. The first five stay in order. Both lists come from the same SQLite read transaction. The ranker already fetched the full-text rows, so it needs no extra search query.

```bash
PYTHONPATH=src:tools python tools/workspace_search.py --second-look --db /tmp/stratum-demo.sqlite "put your issue here" .
python benchmarks/workspace/second_look.py
```

Across the [frozen rankings](benchmarks/workspace/comparison.csv), the wider list recovered a relevant file on **23 of 130 misses**. Coverage rose from 410 to 428 of 500 Verified issues and from 140 to 145 of 180 separate Lite issues. Of the 23 recoveries, 18 were reports without a Python path. The wider list can contain ten files. First-place accuracy is unchanged. These ranks cannot show how many extra files a developer reads or how a different top-ten ranker would compare.

I also tried using full text alone on reports with no Python path and at least 11 lines. That rule improved first hits on Verified (271 to 278) but reduced them on Lite (96 to 91), so the default ranking stays unchanged. Rebuilding 100 historical indexes across cattrs, twine, marshmallow and parsel preserved every original suggestion and added nine file suggestions in total, with no extra hits (89/100 in both cases). To reproduce, run `heldout.py` with an empty mirror directory as its argument and pass the same directory to `check_expansion.py` with `PYTHONPATH=src:tools`.

## Can a developer trust the first result?

**[Try two timed search tasks](https://aryansaini.dev/demo/stratum/#experiment)** · On 500 SWE-bench Verified issues, a hit means the first result was a file changed by the reference fix. Adding identifiers and traceback paths to text search raised first hits from **238 to 271 (47.6% to 54.2%)**. On the 340 reports without an explicit Python path, the combined ranker lost two net first hits. On 100 commit subjects from four other repositories, it scored 58 first hits versus 57 for BM25 and 40 for a fixed git grep shortcut.

[Results and caveats](benchmarks/workspace/GENERALIZATION.md) · [Ranking implementation](tools/issue_search.py) · [Reproduce the four-repository test](benchmarks/workspace/heldout.py)

```bash
# From an installed checkout
PYTHONPATH=src:tools python benchmarks/workspace/heldout.py
```

## Did a developer actually find the file faster?

[Run paired searches](https://aryansaini.dev/demo/stratum/#experiment), then choose **Export all results**. Use only the final export from each session. The export is cumulative. Keep files local and get permission before analyzing someone else's results.

```bash
python tools/review_sessions.py stratum-searches.json
PYTHONPATH=tools python benchmarks/workspace/check_sessions.py
```

The [reader](tools/review_sessions.py) verifies prompt pairs, picks and outcomes against the frozen catalog and rejects duplicate exports or unknown prompts. Two of the ten prompts have no correct file among the grep suggestions. These counts describe the catalog only. The report separates missing files, skips and prior exposure. Only pairs completed with both methods contribute to median elapsed time differences. A negative value favors Stratum. A null value means there are no comparable completions.

Completion-only timings can favor a tool that fails on hard tasks. Report both completion and timing, and remember that prompts differ within a pair. A session is not a unique user. Do not infer adoption, preference or time savings from synthetic tests.

## What if the code changes during a search?

**60.6% less indexing time** · Replaying 1,000 historical file operations from Poetry took 18.046 seconds with incremental graph updates and 45.830 seconds with full rebuilds. Both produced the same graph at all 100 checkpoints. [Inspect the comparison](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50894337208/job/157098380181) · [Method and limitations](EXPERIMENTS.md)

**[Replay a commit between reads](https://aryansaini.dev/demo/stratum/#reliability)** · A reader could report zero files and one Python file when a writer committed between two queries. The file-backed API now uses one SQLite snapshot per response. [See the regression tests](tests/test_api/test_reindex_isolation.py) and [CI results](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50894337273/job/157098380393).

## Quick start

Use Git and Python 3.11 or newer. On macOS or Linux, install directly from this checkout. The package named `codeatlas` on PyPI belongs to a different project.

```bash
git clone https://github.com/AryanSaini26/CodeAtlas.git
cd CodeAtlas
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
codeatlas index .
codeatlas stats
codeatlas query "index"
codeatlas query --prose "find dependencies for a symbol" --limit 5
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1` in PowerShell. For semantic search, install `python -m pip install ".[search]"`. For MCP, use `python -m pip install ".[mcp]"`. See the [web UI setup](PROJECT_REFERENCE.md#web-ui) for frontend build steps.

[Full experiment archive](EXPERIMENTS.md) · [Architecture and configuration](PROJECT_REFERENCE.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

### Back up an active graph

Run `codeatlas backup snapshots/today.db --db .codeatlas/graph.db --timeout 60` after creating the snapshots directory. The CLI copies committed SQLite pages, including the active write-ahead log, into a temporary database. It validates the graph schema, foreign keys, SQLite integrity and full-text index against symbol contents before publishing to a new path. Existing files are never overwritten. The destination filesystem must support hard links. The timeout covers the copy phase.

Check a saved graph with `codeatlas doctor --check db --db snapshots/today.db --json`. This quick check opens the graph read-only without installing missing tables or triggers. Errors return exit status 1 in both text and JSON modes. For recovery, point a new process at a working copy of the snapshot, run a known search and compare the reported counts before switching readers. Keep backups outside the indexed tree. Repository files, configuration and optional vector indexes need separate copies.

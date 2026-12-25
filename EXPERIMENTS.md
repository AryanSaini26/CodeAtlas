# Stratum · Experiment archive

**Which callers could break if a function changes?** CodeAtlas uses Tree-sitter and SQLite to turn a repository into a searchable graph. Stratum lets developers and coding agents query that graph through a web UI, CLI, HTTP API and [MCP tools](docs/mcp-tools.md).

**[Search Stratum’s source](https://aryansaini.dev/demo/stratum/?symbol=search%2Flocalize.py%3A28)** · Inspect `rank_files` and trace its caller across a snapshot of 172 Python functions. [Try the three-function example](https://aryansaini.dev/#try-stratum).

**[Replay a commit between reads](https://aryansaini.dev/demo/stratum/#reliability)** · A reader could report zero files and one Python file when a writer committed between two queries. The file-backed API now uses one SQLite snapshot per response. [See the regression tests](tests/test_api/test_reindex_isolation.py) and [CI results](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50894337273/job/157098380393).

## Where should I look first?

Stratum now explains its top five suggestions using the issue title, body, identifiers and traceback paths. Across **500 SWE-bench Verified issues** the combined ranker found a changed file in the top five **410 times** versus 394 using the issue text alone. First-place hits rose from 238 to 271. On 180 separate Lite issues the corresponding top-five counts were 140 and 133.

[CI run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50840128456) · [680 per-issue ranks](benchmarks/workspace/comparison.csv) · [Sampling, uncertainty and limits](benchmarks/workspace/README.md)

```bash
python tools/workspace_search.py --explain "$(cat issue.txt)" /path/to/repo --db ~/.stratum-issues.db
```

## Can a reader see half a rebuild?

Full and incremental indexing publish file changes, removals and import resolution in one SQLite transaction. A separate WAL reader sees the prior revision until commit. [Crash tests](tests/test_index_publication.py) stop a writer after its first 50-file batch and check the previous symbols, search results and next rebuild. Reproduce with `pytest -o addopts="" -q tests/test_index_publication.py` after installing the development dependencies.

The file-backed API [keeps reads available](tests/test_api/test_reindex_isolation.py) during a rebuild. It uses a dedicated writer connection in a worker thread. Overlapping reindex requests in the same app receive HTTP 409 with a retry interval. Each graph response reads from one snapshot, even if the writer publishes between queries. Streaming statistics take a fresh snapshot per event. In-memory graphs still use the original connection.

Use one writer per database and a separate connection for readers. Discovery and parsing hold the writer slot, so a long rebuild may delay other writers. Use a stable checkout for reproducible inputs. A scan cannot freeze concurrent edits on disk. Incremental hashing retains the previous version of a temporarily unreadable file. Explicit parser errors abort publication.

## Will the index still be right after a rename?

I replayed **1,000 historical file operations** in 100 batches from Poetry. The incremental graph matched a fresh rebuild at every checkpoint. Updating the index took **16.9 seconds** in total versus **35.6 seconds** for rebuilding. A separate WAL reader retained the previous revision until it ended its snapshot. [Compare all 100 batches](https://github.com/AryanSaini26/CodeAtlas/actions/runs/51716163019/job/159871613423).

In a [separate scale test](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50894337208/job/157098380228), uncached queries over **5,019,009 lines** took **110.58 ms at p95**. The ranking study measures whether the right file appears, while this test measures lookup time.

Using only the first issue line on the same 500 issues, an import-aware search put a changed file in the first five results 370 times. Weighted source search found 368, with four more first-place hits. The import boost stays optional.

[Earlier import-ranking run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50831366019) · [All 500 ranks](benchmarks/workspace/ranks.csv) · [Five-million-line profile and limitations](benchmarks/workspace/README.md)

To query two committed Python repositories, run this in the installed checkout. Use a new, private database outside the source trees. Results include both rankings and up to 100 cross-project import edges. Prefixes 0 and 1 identify repositories in argument order.

```bash
python tools/workspace_search.py "retry failed payments" /path/to/service /path/to/library --db ~/.stratum-workspace.db
```

## Measure it on your own project

[Public history check](https://github.com/AryanSaini26/CodeAtlas/actions/workflows/field-check.yml) · [Share a result or miss](https://github.com/AryanSaini26/CodeAtlas/issues/new?template=reproduction.md)

From this checkout with Git and Python 3.12, run `python -m pip install .` in a virtual environment and then `python tools/history_check.py --repo /path/to/project --limit 20`. Only committed data is read. Output contains commit IDs, ranks and counts. Commit IDs can still identify a project, so review results before sharing.

The [checker](tools/history_check.py) uses each commit subject as a query against its parent. It scores the first five results against modified or removed Python package files, excluding tests, documentation and new files. A rank of zero means a miss. The comparison ranks files by how often they changed in the preceding 20 non-merge commits. Subjects can mention a filename or reveal the fix. These are retrospective checks with different labels from the issue benchmark below.

To repeat the public comparison, fork this repository, enable Actions and run **Historical file ranking**. The job takes the first 20 eligible changes each from fixed revisions of Poetry, Celery and Django REST framework. The artifact includes misses and the number of inspected commits. No sampled package is installed or executed.

**Start from a bug report.** On 51 SWE-bench Verified issues across six repositories, package source search placed a changed file in the first five suggestions **42 times**. The same queries gave 40 hits with plain full-text search and 38 with symbol search. [Inspect every ranking and miss](benchmarks/transfer/issues.md).

```bash
codeatlas locate-source "What happens when an import is retried?" --root . --source-only --limit 5
```

This reads committed Python files without executing them. Omit `--source-only` to include tests, docs and top-level scripts. In a [replay through the installed CLI](benchmarks/transfer/cli-replay.json), filtering raised first-place source hits from **10 to 25** on the same 51 issues. For repeated searches, use the persistent index below.

**Triaging more than one issue?** Pipe one title per line to `codeatlas locate-batch --root . --source-only < issues.txt`. Each output array corresponds to one input line, including duplicates and empty results. The command reads committed files once and discards its in-memory SQLite index on exit. It accepts up to 256 lines of 4,096 characters each.

On [339 files and 100,055 lines](benchmarks/transfer/batch-results.json), ranking 22 distinct queries took a median **167 ms in one batch vs 2,839 ms separately**. All 88 paired rankings matched across four alternating trials. [Reproduce the comparison](benchmarks/transfer/batch.py) with the [pinned packages](benchmarks/transfer/corpus.txt) and `python benchmarks/transfer/batch.py`. Timings include index construction and ranking from in-memory source bytes. They exclude Git and process startup. The logging questions measure throughput and ranking parity only.

**Where would you start debugging?** Given a fix title, `codeatlas locate` placed a changed file in the top five for 242 of 360 fixes across 18 Python repositories. [See why exact matching stayed optional](benchmarks/transfer/locations.md).

[Explore a caller trace](https://aryansaini.dev/work/stratum/#graph-view) · [Quick start](#quick-start) · [Benchmark results](#what-the-benchmarks-show) · [Technical reference](PROJECT_REFERENCE.md) · [Architecture decisions](docs/retrieval-case-study.md)

[![Stratum shows why changes to verify_token affect create_invoice and admin_overview](docs/assets/walkthrough.gif)](https://aryansaini.dev/work/stratum/#graph-view)

**Try a plain-English search** · After [indexing](#quick-start), run `codeatlas query --prose "find dependencies for a symbol"`. The optional SQLite mode found the target in the first ten results for **135 of 202** withheld function descriptions across five Toolz and more-itertools modules. A definitions-first baseline found 98. [Inspect the comparison and nine regressions](benchmarks/transfer/prose.md).

**Find a file from an issue title.** After indexing, try `codeatlas locate "fix duplicate refund" --json`. The command returns file paths, line numbers and candidate symbols. On [360 historical fixes in 18 Python projects](benchmarks/transfer/locations.md), the first five suggestions included a changed file 242 times. Promoting exact identifiers won 21 first matches and lost 20, so the option stays off by default.

**Check the release decision offline** · `python benchmarks/transfer/gate.py` replays 87 separate hybrid comparisons without model downloads. Definition ranking helped 18 questions, hurt 12 and tied 57. [Inspect losses and export a blind review](benchmarks/transfer#should-the-boost-be-the-default) or [reproduce the logging cookbook comparison](benchmarks/transfer#when-lexical-boosts-hurt).

![A dependency graph with nodes sized by PageRank and coloured by community](docs/assets/screenshots/03-graph.png)

## Performance snapshot

[Search at one million lines](benchmarks/transfer/scale.md) · 5,764 public functions, **5.6 ms p95** for 200 local prose queries at the largest checkpoint. Every temporary symbol appeared after editing and disappeared on restore. This isolates SQLite lexical retrieval. [Raw three-run results](benchmarks/transfer/scale-results.json).

On the smaller 202-description corpus the target ranked **first 75 times**, up from 31. The new mode lost nine previous top-ten hits, so exact identifier lookup stays available.

The [indexing run](https://github.com/AryanSaini26/CodeAtlas/blob/ae5893b24a55efe52a2fc588f3d00077a6ec8342/benchmarks/perf/report.md) indexed **481 files · 11,077 symbols · 33,036 edges in 2.28 s**. The corpus was mostly CodeAtlas itself. In a [separate retrieval study](benchmarks/transfer), fixing symbol IDs and prioritizing definitions raised mean recall from **23.8% to 52.2%** on 27 complex queries. Median latency rose from 39 to 53 ms.

## Follow a change

In the [demo repository](examples/demo-monorepo), [`create_invoice`](examples/demo-monorepo/billing/invoice.py) calls [`verify_token`](examples/demo-monorepo/auth/session.py) directly. [`admin_overview`](examples/demo-monorepo/admin/dashboard.py) calls it indirectly through billing. A change to authentication could affect both paths. The diff view shows a reviewer where to look first.

![Comparing two revisions and inspecting affected callers](docs/assets/screenshots/06-diff.png)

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

## How it works

```mermaid
flowchart TD
  A[Repository files] --> B[Tree-sitter parsers]
  B --> C[SQLite symbol graph]
  C --> D[FTS5 text search]
  C --> E[Optional FAISS index]
  D --> F[Ranking and context selection]
  E --> F
  F --> G[CLI, API and MCP]
```

## What the benchmarks show

On **27 harder queries** in Requests, Click and Rich, prioritizing definitions raised mean symbol recall from **23.8% to 52.2%**. Median retrieval time rose from 39 to 53 ms. The policy improved 15 queries and regressed on 3. It preserved 18/18 direct lookups and found 17/20 targets on Flask and Jinja, up from 16. An extra graph hop added no recall.

[Inspect a query](https://aryansaini.dev/work/stratum/#results) · [Reproduce the five-repository test](benchmarks/transfer) · [Raw hits, timings and token counts](benchmarks/transfer/observations.json)

The [CI run](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50660543068/job/156322096032) rejected silent semantic fallbacks and enforced the same 2,000-token budget for every policy. Exact scoring distinguishes `Session` from `session` and ignores imports. The vector lookup now uses symbol IDs so qualified methods survive the database lookup.

On a separate 30-query local suite, hybrid search and the cross-encoder both achieved 96.7% symbol recall. The cross-encoder increased context savings from 71.9% to 88.3%, but mean latency rose from 156 to 1,107 ms. This is a different policy from the definition ranking above. [Earlier experiments](benchmarks/oss/report.md) used fallback modes and a different scoring rule.

### Reproduce the ranking comparison

From the indexed checkout with the search extra installed, run the following command. The models may require a download. Requiring semantic search makes an unavailable model visible instead of silently accepting fallback results.

```bash
codeatlas eval --suite benchmarks/eval-suite.json --db .codeatlas/graph.db --out .codeatlas/comparison --compare --with-rerank --build-semantic --require-semantic
```

[Benchmark inputs](benchmarks/eval-suite.json) · [Observability](docs/observability.md) · [Development](PROJECT_REFERENCE.md#development) · [MIT license](LICENSE)

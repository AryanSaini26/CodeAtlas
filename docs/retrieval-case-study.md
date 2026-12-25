# Retrieval tradeoffs in a local code graph

CodeAtlas is code-intelligence infrastructure for AI coding agents. It turns a
repository into a persistent graph, then serves that graph through a CLI, HTTP
API, React UI, and MCP server so agents can retrieve the right context before
editing code.

## When should search prioritize definitions?

A developer tracing a call needs the implementation. Someone asking how to use
a library may learn more from an example. We can measure the cost of treating
both questions alike by giving two rankings the same 2,000-token budget.

| Evaluation | Hybrid recall | Definitions first | Interpretation |
|---|---:|---:|---|
| 27 complex questions on Requests, Click and Rich | 23.8% | 52.2% | The boost improved 15, tied on 9 and hurt 3. |
| 22 Python logging cookbook topics | 40.9% | 9.1% | Hybrid won 8, tied on 13 and lost 1. |

In the [logging context example](https://aryansaini.dev/work/stratum/?case=cookbook-9#results),
hybrid retrieval returned `LoggerAdapter`. Promoting definitions displaced it.
For that reason, the boost remains optional. The first study also had a latency
cost. Median retrieval time rose from 39 to 53 ms, then from 30 to 43 ms on a
rerun. Both studies use small, author-labelled sets.

[Review the protocol and recorded cases](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/transfer)
or [inspect the ranking code](https://github.com/AryanSaini26/CodeAtlas/blob/main/src/codeatlas/search/definitions.py).

## System Shape

The architecture has five layers:

1. **Parsing**: tree-sitter parsers extract symbols, spans, docstrings,
   signatures, imports, calls, and test markers across 24 languages.
2. **Storage**: SQLite stores files, symbols, relationships, FTS rows, and graph
   metadata in a local database that can be copied, inspected, and benchmarked.
3. **Retrieval**: FTS, optional FAISS semantic search, reciprocal-rank hybrid
   search, and PageRank-boosted graph ranking produce candidate symbols.
4. **Agent context**: `codeatlas context` trims ranked results into
   token-budgeted packs containing definitions, callers, callees, file summaries,
   relationship confidence labels, and context-savings estimates.
5. **Surfaces**: the same graph backs CLI commands, FastAPI endpoints, MCP tools,
   MCP resources, MCP prompts, SARIF export, and a React visualization.

## Measuring search quality

Generate the local report and machine-readable results with these commands.

```bash
codeatlas bench . --profile --eval-suite benchmarks/eval-suite.json --output benchmarks/report.md
codeatlas bench . --profile --eval-suite benchmarks/eval-suite.json --json --output benchmarks/results.json
```

Run the pinned open-source comparison with semantic search required.

```bash
codeatlas bench-suite \
  --repos benchmarks/repos.lock.yml \
  --suite benchmarks/oss-eval-suite.json \
  --out benchmarks/oss \
  --build-semantic \
  --require-semantic
```

The benchmark captures:

- Indexing throughput: files/sec, symbols/sec, LOC/sec.
- Graph scale: files, symbols, relationships, LOC.
- Runtime metadata: Python version, platform, machine, timestamp.
- Retrieval quality: symbol recall@k, file recall@k, MRR, latency, misses,
  and context savings.
- Mode comparison: FTS, PageRank-boosted ranking, semantic, hybrid, and
  context-pack.
- Real-repo reproducibility: exact commits for `requests`, `click`, and `rich`
  are locked in `benchmarks/repos.lock.yml`.

The committed OSS baseline currently covers 314 files, 7,581 symbols, and
21,443 relationships across the three pinned repos. It reports 0.778 file
recall@k, 0.476 multi-symbol recall@k, 0.578 MRR, and about 60% estimated context savings under the historical heuristic. These are internal estimates, not observed client bills.
Semantic/hybrid rows are explicitly fallback rows in that committed artifact;
use `--build-semantic --require-semantic` before publishing vector-search claims.

The committed suite intentionally runs against the local repository so CI can
reproduce it without network access. `benchmarks/oss-eval-suite.json` is the
manual or scheduled suite for pinned OSS repos where cloning commits is
acceptable.

## Agent Outcome Evaluation

Finding the target symbol is one step. Does an agent complete more tasks when
it receives a CodeAtlas context pack?

`codeatlas agent-eval` adds that A/B harness without making CI depend on a paid
LLM or a specific agent vendor:

```bash
codeatlas agent-eval \
  --suite benchmarks/agent-suite.json \
  --repos benchmarks/repos.lock.yml \
  --out benchmarks/agent \
  --dry-run

codeatlas agent-eval \
  --suite benchmarks/agent-suite.json \
  --repos benchmarks/repos.lock.yml \
  --out benchmarks/agent-live \
  --agent-command "<your-agent-command>" \
  --compare-baseline
```

The dry-run path validates the suite and writes deterministic artifacts. The
live path creates isolated prompt-only and CodeAtlas-context repository copies,
runs a generic command adapter with `CODEATLAS_*` environment variables, then
executes task-specific verification commands. Reports include solve rate,
verification pass rate, runtime, context tokens, retrieval recall, and the
baseline-vs-context delta. CodeAtlas only claims agent improvement when both
variants actually ran.

The upgraded harness also supports issue-to-edit metadata: setup commands,
expected patch files, expected tests, difficulty, tags, token/cost fields, and
per-variant JSONL traces. Adapters are explicit (`shell`, `codex`, `claude`,
`aider`, `mock`) and reports carry safety labels such as `dry_run`,
`mock_agent`, `live_agent_unsandboxed`, and `live_agent_sandboxed`.

Reproduce the local mock-agent run with this command.

```bash
codeatlas agent-eval \
  --suite benchmarks/local-agent-suite.json \
  --repos benchmarks/local-repos.json \
  --out benchmarks/agent-live \
  --agent-adapter mock \
  --compare-baseline
```

## Retrieval Modes

`codeatlas context` supports:

- `fts`: lexical FTS over symbol names, qualified names, signatures, and docs.
- `pagerank`: FTS candidates re-ranked with graph centrality.
- `semantic`: FAISS-backed vector search when an index is present, with a
  deterministic FTS fallback in local CI.
- `hybrid`: reciprocal-rank fusion between FTS and semantic candidates, with a
  deterministic PageRank fallback when semantic dependencies are absent.

Compare the graph ranking against keyword search on the same queries. Check
the effective mode in each report before comparing results.

Retrieval V2 adds hard-negative-aware suite fields and reports precision@k,
nDCG@k, edit-localization recall, useful context density, and failure classes.
The comparison table includes FTS/BM25, PageRank, semantic, hybrid,
graph-neighborhood, and context-pack rows. Semantic and hybrid rows remain
honest about fallback behavior unless generated with `--build-semantic
--require-semantic`.

## Scale and runtime

`codeatlas perf-report` renders a single scale artifact from pinned or local
repos:

```bash
codeatlas perf-report --repos benchmarks/local-repos.json --out benchmarks/perf --profile
```

The report includes files, symbols, relationships, LOC, wall time, files/sec,
symbols/sec, and relationships/sec. `codeatlas doctor --check
env,db,semantic,mcp,api,bench` checks the local environment, graph DB,
semantic-search dependencies, MCP/API dependencies, and benchmark tooling.

## Tradeoffs

SQLite was chosen over Neo4j because the product goal is local-first developer
infrastructure. SQLite keeps install friction low, supports FTS5, works in CI,
and lets the API/MCP server share the same store with the CLI.

Tree-sitter was chosen over regex parsing because CodeAtlas needs stable symbol
spans, nested definitions, decorators, imports, and cross-language consistency.
The cost is parser maintenance across languages, but the benefit is credible
navigation data.

Optional FAISS search was kept optional because benchmark correctness should not
depend on model downloads or external APIs. Semantic and hybrid modes are still
public interfaces, but the deterministic fallback keeps tests and CI reliable.
Publishing-quality benchmark runs should use `--require-semantic`, which fails
instead of reporting semantic/hybrid fallback numbers.

## Bottlenecks

The main bottlenecks are:

- Parsing large repos with many files, especially when relationship resolution is
  enabled.
- Recomputing PageRank on dense graphs during repeated context-pack generation.
- Optional embedding model startup time when semantic search is built from
  scratch.
- Rendering very large force graphs in the browser without filtering.

The current benchmark isolates indexing throughput from relationship resolution
by running `index_full(resolve=False)` in the bench command. That makes parser
throughput easier to compare across changes. Full correctness tests still cover
relationship behavior.

## Failure Modes

Known failure modes are tracked explicitly:

- **Ambiguous symbol names**: mitigated with qualified names, file paths, and
  graph-neighborhood context in context packs.
- **Missing semantic index**: semantic/hybrid modes report an effective fallback
  mode instead of silently pretending vector search ran.
- **Over-large context packs**: budget trimming keeps the first relevant result
  and skips later entries that would overflow the budget.
- **Presentation drift**: README counts, benchmark artifacts, and CI smoke tests
  are updated together so public claims stay reproducible.

## Data Lineage Angle

CodeAtlas includes a SQL parser, which means the same graph model can represent
code impact and data-pipeline lineage. The eval suite includes SQL lineage tasks
against `SQLParser`, framing dbt/Airflow-style dependency analysis as an
extension of the same core engine rather than a separate demo.

This matters for data engineering and ML infrastructure roles: the project can
explain how a code-intelligence graph generalizes to tables, models, DAG tasks,
and downstream consumers.

The data bridge now includes static extraction for dbt manifest resources,
Airflow DAG/task metadata, SQL reads/writes, downstream impact, and
OpenLineage-shaped export:

```bash
codeatlas data-lineage --repo examples/data-pipeline --format openlineage
codeatlas lineage-impact raw_orders --repo examples/data-pipeline --json
```

## What Changed After Profiling

Profiling led to several changes in the reporting tools.

- `codeatlas eval --compare` now reports retrieval quality by mode.
- `codeatlas bench --profile --eval-suite` emits one publishable Markdown/JSON
  artifact.
- `codeatlas agent-eval` separates deterministic dry-run validation from
  optional live-agent A/B outcome measurement.
- `codeatlas perf-report` packages scale numbers into one artifact.
- `codeatlas data-lineage` shows the graph can represent code and data-pipeline
  impact with the same mental model.
- Context packs expose both requested and effective mode, making optional
  semantic dependencies auditable.
- README now points to one reproduction command instead of unsupported claims.

## How to test a new repository

1. Ask a maintainer to pick a public revision, five real tasks and acceptable
   target definitions before running either search. Reserve this set for evaluation.
2. Index that revision once. Compare hybrid context with and without
   `--definitions-first`. Keep `--require-semantic`, the model, the query and the
   token budget identical. Alternate the order of the two modes.
3. Record the commit, effective mode, qualified symbol names, elapsed time
   and tokens for every result. Count an import as a miss when a definition
   was requested. Keep ties and regressions in the report.
4. Separately record whether the maintainer found the code needed for their
   task. A gain in recall alone says little about time saved.

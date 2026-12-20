# Stratum · CodeAtlas

**Which callers could break if a function changes?** CodeAtlas uses Tree-sitter and SQLite to turn a repository into a searchable graph. Stratum lets developers and coding agents query that graph through a web UI, CLI, HTTP API and **30 MCP tools**.

[Explore a caller trace](https://aryansaini.aryansaini2626.chatgpt.site/work/stratum/#graph-view) · [Quick start](#quick-start) · [Benchmark results](#what-the-benchmarks-show) · [Technical reference](PROJECT_REFERENCE.md) · [Architecture decisions](docs/ai-infra-case-study.md)

![A dependency graph with nodes sized by PageRank and coloured by community](docs/assets/screenshots/03-graph.png)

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

[![Hybrid versus reranked search on 30 local tasks](docs/assets/stratum-results.svg)](https://aryansaini.aryansaini2626.chatgpt.site/work/stratum/#graph-view)

Each row links to a separate experiment. Local timings depend on the machine and workload.

| Experiment | Recorded result |
|---|---|
| [Indexing](benchmarks/perf/report.md) | 481 files, 11,077 symbols and 33,036 relationships in 2.281 seconds. Almost all symbols came from CodeAtlas itself. |
| [Ranking on 30 local tasks](benchmarks/rerank-report.md) | Hybrid search averaged 426 ms with 68.5% context savings. Reranking averaged 1,918 ms with 88.5% savings, while MRR fell from 0.983 to 0.933. Reranking stays optional. |
| [45 tasks across Requests, Click and Rich](benchmarks/oss/report.md) | Full-text search recorded 0.778 file recall@k and 0.476 symbol recall@k. The semantic and hybrid modes used fallbacks in this run. |

The local suite contains many short symbol queries. The external results show why the local scores alone are a poor estimate of performance on an unfamiliar repository. These tests measure retrieval. Coding-task completion requires a separate evaluation.

### Reproduce the ranking comparison

From the indexed checkout with the search extra installed, run the following command. The models may require a download. Requiring semantic search makes an unavailable model visible instead of silently accepting fallback results.

```bash
codeatlas eval --suite benchmarks/eval-suite.json --db .codeatlas/graph.db --out .codeatlas/comparison --compare --with-rerank --build-semantic --require-semantic
```

[Benchmark inputs](benchmarks/eval-suite.json) · [Observability](docs/observability.md) · [Development](PROJECT_REFERENCE.md#development) · [MIT license](LICENSE)

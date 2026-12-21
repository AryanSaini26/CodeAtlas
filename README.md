# Stratum · CodeAtlas

**Which callers could break if a function changes?** CodeAtlas uses Tree-sitter and SQLite to turn a repository into a searchable graph. Stratum lets developers and coding agents query that graph through a web UI, CLI, HTTP API and **30 MCP tools**.

**[Search Stratum’s source](https://aryansaini.dev/demo/stratum/?symbol=search%2Flocalize.py%3A28)** · Inspect `rank_files` and trace its caller across a snapshot of 172 Python functions. [Try the three-function example](https://aryansaini.dev/#try-stratum).

## Can a developer trust the first result?

**[Try two timed search tasks](https://aryansaini.dev/demo/stratum/#experiment)** · On 500 SWE-bench Verified issues, a hit means the first result was a file changed by the reference fix. Adding identifiers and traceback paths to text search raised first hits from **238 to 271 (47.6% to 54.2%)**. On the 340 reports without an explicit Python path, the combined ranker lost two net first hits. On 100 commit subjects from four other repositories, it scored 58 first hits versus 57 for BM25 and 40 for a fixed git grep shortcut.

[Results and caveats](benchmarks/workspace/GENERALIZATION.md) · [Ranking implementation](tools/issue_search.py) · [Reproduce the four-repository test](benchmarks/workspace/heldout.py)

```bash
# From an installed checkout
PYTHONPATH=src:tools python benchmarks/workspace/heldout.py
```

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

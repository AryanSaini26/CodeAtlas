# CLI reference

Common CodeAtlas CLI subcommands. Run `codeatlas <cmd> --help` for option details.

## Setup

| Command | Purpose |
|---|---|
| `codeatlas init` | Write `codeatlas.toml` and create `.codeatlas/` |
| `codeatlas install-completion [bash\|zsh\|fish]` | Print shell completion script (autodetects shell) |
| `codeatlas languages` | List all 24 supported parsers |
| `codeatlas clean` | Remove `.codeatlas/` state |

## Indexing

| Command | Purpose |
|---|---|
| `codeatlas index [PATH] [--workers N] [--watch]` | Parse + ingest into graph |
| `codeatlas bench [PATH] [--workers N] [--json] [--eval-suite SUITE] [--build-semantic]` | Benchmark indexing throughput and optional eval quality |
| `codeatlas bench-suite --repos REPOS --suite SUITE --out DIR` | Run pinned multi-repo benchmark/eval suite |
| `codeatlas agent-eval --suite SUITE --repos REPOS --out DIR [--agent-adapter shell\|codex\|claude\|aider\|mock]` | Validate or run labeled agent outcome A/B tasks |
| `codeatlas perf-report --repos REPOS --out DIR [--profile]` | Generate a scale and performance report |
| `codeatlas doctor [--db DB] [--check env,db,semantic,mcp,api,bench] [--json]` | Diagnose install, DB, semantic, API, MCP, and benchmark health |
| `codeatlas hosted bootstrap --hosted-db DB` | Create a local-dev hosted user, team, and bearer token |
| `codeatlas hosted register-repo --team TEAM --path PATH --name NAME` | Register a repo in the hosted metadata store |
| `codeatlas hosted sync --repo NAME_OR_ID` | Index a hosted repo into its repo-specific graph DB |
| `codeatlas list-files` | Enumerate files that would be indexed |

## Querying

| Command | Purpose |
|---|---|
| `codeatlas query <text> [--kind K] [--file F] [--semantic] [--hybrid]` | Search symbols (FTS / semantic / hybrid) |
| `codeatlas context <text> [--mode MODE] [--budget N] [--json]` | Build a token-budgeted context pack |
| `codeatlas eval --suite SUITE [--compare] [--build-semantic]` | Run deterministic retrieval/context evals |
| `codeatlas data-lineage --repo PATH [--format text\|json\|openlineage]` | Extract static dbt/Airflow/SQL lineage |
| `codeatlas lineage-impact <dataset-or-model> [--repo PATH]` | Show downstream data-lineage impact |
| `codeatlas show <symbol>` | Print full details for a symbol |
| `codeatlas find-path <src> <dst>` | Shortest path between two symbols |
| `codeatlas find-usages <symbol>` | Incoming edges (callers, importers) |
| `codeatlas stats [--json]` | Repository stats |

## Analysis

| Command | Purpose |
|---|---|
| `codeatlas audit [--cycles] [--unused] [--centrality]` | Dead code + cycles + centrality |
| `codeatlas rank [--kind K] [--limit N]` | PageRank centrality |
| `codeatlas communities [--min-size N]` | Label-propagation clusters |
| `codeatlas hotspots [--limit N]` | git_churn × in_degree ranking |
| `codeatlas coupling [--limit N]` | Tightly-coupled file pairs |
| `codeatlas coverage-gaps [--file-filter F]` | Public symbols with no test references |
| `stratum pr-analyze --base REF --head REF [--format json]` | Review changed symbols, test hints and Python import paths |
| `codeatlas impact <symbol>` | Transitive change-impact set |
| `codeatlas diff --since <ref>` | Symbol-level git diff |

## Export

| Command | Purpose |
|---|---|
| `codeatlas export --format {dot,json,mermaid,graphml,csv,cypher} [-o FILE]` | Export the graph |
| `codeatlas viz --out FILE.html` | Interactive D3 force graph |

## MCP + sync

| Command | Purpose |
|---|---|
| `stratum serve [--profile full\|lean]` | Start the stdio [MCP server](mcp-tools.md) |
| `stratum mcp-cost [--encoding o200k_base] [--issue TEXT]` | Compare tool definitions and optional response text |
| `codeatlas server --hosted-db DB` | Start the HTTP API with hosted-MVP routes mounted |
| `codeatlas ui --hosted-db DB` | Start the web UI with the `/hosted` dashboard enabled |
| `codeatlas watch` | Foreground file watcher |
| `codeatlas webhook --port 8000` | GitHub webhook endpoint |
| `codeatlas pre-commit install` | Install the git pre-commit hook |

## Watch a checkout

From a checkout with the full package installed, start `stratum watch .` in one terminal. Run `stratum stats --json` in another. The watcher catches up at startup and coalesces filesystem events for 150 ms before each incremental pass. A rename, atomic save, checkout or ignore-file change triggers a new inventory. The scan hashes eligible files and reparses changes. A delivered event during a pass invalidates that pass before commit and schedules another.

The `watch` object reports the observed Git HEAD, tracked worktree status, publication timestamp (Unix seconds) and `event_lag_ms` from the first observed event in a batch to the commit boundary. This includes debounce and any retries. It does not measure filesystem notification delay. Untracked code may be indexed even when Git reports clean tracked files. A missing Git revision yields `unknown`. A manual index clears the last watch observation.

Watch mode is a local working-tree view. An editor saving a file can race a notification. Stop the watcher and run `stratum index . --incremental` to reconcile after a missed filesystem event. Use `stratum investigate` for a committed snapshot. For a post-commit refresh without a watcher, run `stratum pre-commit --hook-type post-commit` and `pre-commit install --hook-type post-commit` in a repository that uses pre-commit.


## Check a Python change

From a checkout with both revisions available, index the head before running the existing PR command.

```sh
stratum index .
stratum pr-analyze --base origin/main --head HEAD --format json
```

When more than one symbol could match a name such as `run`, the graph can mark its choice as ambiguous. The PR report lists those matches separately in `ambiguous_dependents` and `ambiguous_tests`. They add no downstream risk points. An ambiguous test reference alone leaves a changed public symbol in `untested_changes`.

If the same dependent also has a stronger link to a changed symbol, it appears once in `impacted`. The same rule applies to test files in `suggested_tests`. For example, a test file that calls a unique `submit` and an ambiguous `run` is worth running for `submit`. Its presence gives no assurance that the changed `run` is covered. These links are static hints, including when a name has a single match.

For Python changes, the existing PR Action and CLI now include a `python_impact` section. It pins both commits independently of the local graph. The rest of the report still uses the index and working copy. Keep those aligned with the requested head.

- `cycles` shows one shortest closing path per newly added module import, with rotations deduplicated.
- `removed` pairs a missing top-level definition at its old location with up to five possible calls through imports at the head.
- `tests` and `paths` trace imports toward a changed file, up to two edges. A test path identifies a file to inspect.
- `skipped` records ambiguous, unavailable, oversized or unparsable Python files. The parser considers module-level imports and ordinary package paths with an optional `src/` root.

Shadowed aliases, re-exports, dynamic imports and runtime dispatch can change these results. Review the evidence before acting. Missing references do not prove dead code or absent tests. These paths add no points to the score and never fail a build.

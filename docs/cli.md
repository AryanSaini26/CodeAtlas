# CLI reference

Common CodeAtlas CLI subcommands. Run `codeatlas <cmd> --help` for option details.

## Trace rank history

`stratum rank-history BASE HEAD --out history.json` tracks the file defining each eligible name over 2–65 first-parent commits. Use `--repo PATH` to inspect another checkout or repeat `--query NAME` for specific names. Add `--fail-on-drop` to return 1 for a confirmed loss, including a temporary loss, or 2 for gaps without a confirmed loss. Invalid input also exits 2.

[Inspect a recorded loss](https://aryansaini.dev/stratum/rollout/?plan=history) · [Understand the evidence and limits](https://github.com/AryanSaini26/CodeAtlas/tree/main/examples/rollout#trace-rank-history)

## Verify a search release

`stratum fingerprint BASE HEAD --out plan.json` searches two Git snapshots under two SQLite BM25 configurations. Supply `--queries terms.txt` for your own workload. `stratum select-probes pool.json --out plan.json` starts from recorded top results from another search engine.

`stratum observe-search plan.json --ref HEAD --scorer weighted --out run.json` executes the selected queries on a fresh local index. For a service, capture its replies and build information separately. `stratum rollout run.json --expect both` exits 2 for incomplete data, a conflicting reply, a different build or a missing build label. The unqualified command prints the analysis without gating.

[Try the recorded example](https://aryansaini.dev/stratum/rollout/?plan=release) · [Collect your own results](https://github.com/AryanSaini26/CodeAtlas/tree/main/examples/rollout#check-two-git-revisions)

## Check a pytest version cap

`stratum cap-sites pyproject.toml requirements.txt` finds literal pytest caps, xdist constraints and nearby explanations. Confirm each reason with the original change.

`stratum workarounds policy.json captures/*.json --run "$RUN_ID" --revision "$REVISION" --format markdown` compares approved worker evidence across installation jobs. Add `--require-ready` for exit code 1 on incomplete or conflicting evidence. Use `--format json` for the local file viewer. These commands never run consumer tests. The separate recorder runs explicit test IDs in trusted environments.

[Inspect the recorded example](https://aryansaini26.github.io/CodeAtlas/workarounds/) · [Collect worker evidence](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/workarounds)

## Downstream test order

`stratum downstream policy.json base.json --budget-ms 300000 --format markdown` ranks checks across approved Python packages. Add `--candidate head.json` to score the order against recorded outcomes or `--strategy all` to compare five strategies. Use `--also-base` and repeat `--candidate` for separate captures.

[Try the budget replay](https://aryansaini26.github.io/CodeAtlas/downstream/) · [Set up the pytest recorder](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/downstream)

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
| `stratum origin RUN [--strict] [--handoff FILE]` | [Verify which Python definitions pytest called](https://github.com/AryanSaini26/CodeAtlas/tree/main/examples/origin) |
| `stratum runners JOBS [--base PREVIOUS] [--observed RUN]` | [Compare CI job eligibility with recorded calls](https://aryansaini.dev/stratum/origin/) |
| `stratum backend-diff --base REF --backend NAME[=MARK]` | [Compare pytest eligibility and owner-supplied evidence](#compare-backend-tests) |
| `stratum merge-contracts --base REF --peer REF` | [Inspect tuple consumers across branches](#compare-a-caller-and-a-return-annotation-across-branches) |
| `stratum test-plan --base REF [--coverage-json FILE] [--ranking changed]` | [Prioritize pytest cases with prior line evidence](#choose-which-pytest-cases-to-run-first) |
| `stratum patch-audit --base REF --full-json REPORT [--early-json REPORT]` | [Audit which changed lines ran](#audit-which-changed-lines-ran) |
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

## Compare backend tests

[Open the interactive vLLM comparison](https://aryansaini.dev/stratum/coverage/) to see a skip move to another test while the totals stay constant. [Reproduce the source check](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/backend) without running the target package.

Use the full Stratum CLI from a local Git root. A backend name identifies a particular build target, hardware, version or runtime. Give each target the unconditional custom markers that exclude a test there. The caller defines this policy. Stratum does not infer it from arbitrary hooks.

```sh
stratum backend-diff --base HEAD~1 --head HEAD \
  --backend Rust=skip_rust_frontend --backend Python \
  --format json > ../comparison.json
```

For a proposed two-parent merge that already exists in Git, use `--base HEAD^1 --peer HEAD^2 --head HEAD`. The command reads committed objects without changing the working tree, importing Python modules or running tests. It compares the candidate separately with each parent. Jobs cover both comparisons. A new eligible test, a changed exclusion or an unresolved rule gets a collection suggestion. Deleted tests need human review. Check the `rows` in the JSON to distinguish these outcomes.

By default the comparison uses all changed `test_*.py` and `*_test.py` files between the candidate and either supplied parent. Use repeated `--file` options to replace that scope. Explicitly include affected modules when only a hook, fixture, build setting or dependency changed. Use [the line and import planner](#choose-which-pytest-cases-to-run-first) to find other tests whose eligibility stayed the same.

The model uses top-level tests, test methods on top-level `Test*` classes, direct pytest marks, literal `pytestmark` assignments and a single parameterization with simple unique explicit IDs. It distinguishes absent, eligible, skipped and unknown. Conditions other than literal booleans, unfamiliar decorators, unresolved IDs and dynamic test generation can require inspection. A custom marker declared for another backend has no effect here unless also declared for this backend. Fixture behavior, inherited tests, imported aliases, generated IDs and custom collection rules can escape this model. The JSON records definition lines, policy and source blob IDs. Eligible means the declared source policy permits a test. Run outcomes come only from supplied logs.

### Confirm a trusted run

**Test collection executes project code.** Use the recorder only inside a trusted runner with the project’s normal configuration and dependencies. Install the full Stratum package there, use a clean checkout and write logs outside the tree. Set the actual backend separately using the project's regular command or environment. Recorder labels identify the runner and do not configure it.

```sh
python -B -m pytest -p codeatlas.backend_probe --collect-only \
  --stratum-backend Python --stratum-environment py312-linux-lock7 \
  --stratum-run build17 --stratum-log ../collected.json

stratum backend-diff --base HEAD~1 --head HEAD \
  --backend Python --environment py312-linux-lock7 \
  --log ../collected.json --format json > ../selection.json
```

The sample environment and run IDs are illustrative. Choose an immutable environment label covering hardware, runner, dependencies and flags, plus a unique run label. For execution, review the selected test IDs, run the trusted command without `--collect-only` and choose a new log and run ID. Pass the execution log instead of the collection log. The viewer accepts the **comparison JSON**, which can include either type of evidence. Never pipe selectors from another person's report into a shell.

A node observed only at collection can advance to a focused run. A clean pass on an eligible test is observed. A skip, failed run, retry, unexpected pass, unresolved removal or contradiction between outcome and policy still calls for review. No supplied observation means missing evidence. Review intentional changes with the responsible engineer before changing CI.

For an existing sharded run, identify each shard with `--stratum-shard 1/3`, `2/3` or `3/3`. This flag labels a shard, it does not partition tests. Keep the run label identical for its shards and repeat `--log` once per file. Mixed runs, overlapping nodes and duplicate shard IDs are rejected. Missing shards and interrupted sessions cannot supply a clean pass. Recollect after any change to the candidate commit or environment. Logs contain test IDs and results. Owners supply the environment and backend names. The files are unauthenticated and may expose internal names or parameter values.

The viewer works offline from `docs/coverage/index.html` and can export a text review for the selected backend. The planner accepts 1–16 targets, up to 128 files of 512 KiB each, 8 MiB of source per revision, 10,000 test/target pairs and 8 MiB of logs. Narrow the scope for reports above the viewer’s 16 MiB limit. Preserve required jobs and the independent full suite.

### Compare a caller and a return annotation across branches

```sh
stratum merge-contracts --base HEAD^1 --peer HEAD^2 --head HEAD \
  --format json > ../merge.json
```

One branch can add `for key, value in rows()` while another changes `rows` from returning a list of pairs to returning a list of objects. At the merge commit, this check looks for a caller present on only one parent, its original fixed-width tuple annotation and the new return annotation from the opposite parent. Open `merge.json` in the same viewer or omit `--format json` for terminal output.

The default scope is changed Python files on either side. Include both files when using `--file`. The check follows direct absolute `from` imports, including aliases, for annotated top-level functions. It handles direct assignment, iteration and comprehensions. It can miss dynamic dispatch, string annotations, re-exports, methods and starred unpacking. Shadowed names or objects supporting iteration can produce false alarms. Review both locations, run a type checker and keep normal CI.


## Choose which pytest cases to run first

Start from a Git checkout with both revisions available. The planner reads committed files and requires no Stratum index or hosted service. It does not collect or execute tests.

### Start without coverage

Use `--ranking changed` to request only the added or edited pytest files, even on the first CI run. This mode never reads a coverage artifact. It produces no unchanged selectors or line metrics. If the request is empty, go directly to the full suite.

```sh
stratum test-plan --base origin/main --head HEAD --ranking changed --format manifest
```

To add unchanged tests that exercised modified code, use the default greedy ranking with a coverage report from the clean **base commit**.

### Record a baseline once

In a clean checkout of the base revision, install your project's test dependencies plus pytest-cov. From the repository root, set a static [coverage.py context](https://coverage.readthedocs.io/en/latest/contexts.html) to the full Git SHA. Keep the config and report outside your repository. Change `your_package` to the import name your tests exercise.

```sh
git rev-parse HEAD > ../baseline-revision
printf '[run]\ncontext = %s\n' "$(cat ../baseline-revision)" > ../baseline.ini
python -m pytest --cov=your_package --cov-context=test --cov-config=../baseline.ini --cov-report=
python -m coverage json --show-contexts -o ../base.json
```

Export the JSON on the same checkout after the test suite passes. If your project already uses a coverage configuration, add the static context to a copy of it. [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/contexts.html) records a node ID and execution phase. Parameter values can appear in those IDs, so keep the artifacts and command output private. The planner rejects missing and mixed commit labels. A matching label cannot verify a clean working tree or a successful run.

### Compare a later commit

From the same repository at the changed commit, with both revisions available, run the following commands using the full Stratum CLI.

```sh
stratum test-plan --base "$(cat ../baseline-revision)" --coverage-json ../base.json --limit 3
stratum test-plan --base "$(cat ../baseline-revision)" --coverage-json ../base.json --format json
```

The default `--head` is `HEAD`. The planner reads the exact endpoint diff with zero context. Use the merge base as your recorded base for a branch comparison. It matches repository-relative file paths exactly. A selector qualifies when it ran on a replaced or removed line in the base and its test file still exists unchanged. Setup, teardown and collection alone do not qualify.

Run every changed test file first. The limit applies only to additional unchanged selectors. The first pick reaches the most distinct old lines. Each subsequent pick must add a previously unrepresented line. Ties go to the lexically first node ID. The default is five selectors and the limit is 1–50. This greedy rule favors breadth and can return fewer tests than requested. It does not estimate runtime or predict failures. To compare a simpler strategy, pass `--ranking individual`. This sorts tests by their own line counts, which can select several tests covering identical lines. A redundant pick contributes zero `new_hits`.

- `picks[].new_hits` lists the exact **base** file and line for each newly explained observation.
- `files[].deferred` lists lines reached by another eligible selector outside the chosen batch.
- `files[].unobserved` includes lines without a usable unchanged selector. These can include comments, blank lines, gaps in the report and lines exercised only by tests that changed.
- `added_lines` counts all head-side additions in the analyzed Python files, including replacements. Only a fresh run can establish what exercises new code.
- `changed_tests` lists added or edited `test_*.py` and `*_test.py` files to run first. `review` lists other changes such as deleted tests, configuration and non-Python files.

The comparison accepts up to 256 changed paths, 100,000 old lines per analyzed file and a 128 MiB JSON report. For a larger report use [coverage json --include](https://coverage.readthedocs.io/en/latest/commands/cmd_json.html) to scope the export to the affected source files. Missing files have no usable observations. Renames are treated as deletion and addition.

### Follow imports and diversify overlapping tests

An import can disappear without a test ever recording a direct hit on the import line. Two tests can also reach exactly the same edited line through different branches. Use the optional `impact` strategy when those differences matter.

```sh
stratum test-plan --base "$(cat ../baseline-revision)" --head HEAD \
  --coverage-json ../base.json --ranking impact --limit 3 --format json
```

1. Keep the changed files and every greedy pick in the same order. The remaining budget can be zero.
2. For an explicit module-level import whose binding was removed or changed, parse both committed versions. Look for loads of the name on surviving lines and match those lines to prior run contexts. An unchanged doctest on the edited module can qualify if it still has the same owner and example text, references the name and has a previously observed ID. Run pytest with the same doctest options at both revisions.
3. Spend spare slots on the most new inferred uses, breaking ties by other distinct source lines the candidate reached in that file, then lexically by node ID. A test needs a direct hit or a possible use to qualify. Stop when no additional evidence remains.

Only `new_hits` contributes to direct coverage. `new_uses` records each inferred binding, source path, base line and kind once. A doctest location points to its docstring. `other_lines` counts additional context, excluding edited lines and inferred use locations. For an import-only edit, `selected` can stay at zero while the plan recommends several tests. The compact `--format manifest` uses the [same five fields](#verify-what-ran-on-the-reviewed-commit) for every strategy.

This is a static approximation. It can miss re-exports, dynamic or wildcard imports, names shadowed in nested scopes, changed examples, or examples with no recorded run context. It can also flag a use that no longer depends on that binding. The planner skips import analysis on malformed or oversized sources (over 1 MiB per version) and lists them in `impact.skipped`. Test discovery remains the runner's responsibility. Use a fresh collection at the reviewed commit and keep the independent full suite.

[Reproduce the six-change comparison and packaging experiment](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/impact). The [pytest doctest guide](https://pytest.org/en/stable/how-to/doctest.html) explains how to collect examples. Python's [doctest execution context](https://docs.python.org/3/library/doctest.html#what-s-the-execution-context) explains why a deleted module import can break a docstring.

### Find tests around inserted statements

An early return can break working code without replacing a single line. For that change, even `impact` can return an empty batch. In a full Stratum checkout, use the coverage export above and run the following command.

```sh
stratum test-plan --base "$(cat ../baseline-revision)" --head HEAD \
  --coverage-json ../base.json --ranking anchors --limit 1 --format json
```

The opt-in strategy keeps the entire `impact` ordering, then spends any spare slots on **pure insertions** in modified Python files. It compares the two committed syntax trees. For a new statement inside a function, the planner looks for the following unchanged statement in the same statement list. For a trailing insertion it can use a preceding assignment or expression. It checks the base line, syntax, indentation and enclosing definition names before accepting the neighbor. Only unchanged test files with a prior pytest run label on the neighbor qualify.

A selector can explain several insertions. The planner prefers the selector that reaches the most remaining sites, then the first node ID alphabetically. If `impact` already picked that selector, it counts once. The same [manifest](#verify-what-ran-on-the-reviewed-commit) works with CodeTrials.

- `anchors.insertions` shows the head line range, base neighbor and direction, candidate count and any chosen selector. `anchors.selected` counts represented insertion sites, including those covered by earlier picks.
- `observed` means at least one test reached the neighbor. `unobserved` means no eligible label. `unsupported` means there was no suitable neighbor. `unavailable` means a source exceeded 1 MiB or could not be parsed.
- The original coverage totals and `new_hits` only count old lines. A branch, exception, new condition or different test input can invalidate the hint. Newly created files have no old version to compare.

[Explore 102 seeded changes in the browser](https://aryansaini26.github.io/CodeAtlas/try/tests.html) or [repeat both experiments](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/anchors). Compare an unconditional early return with an input-dependent guard at exactly the same location. The test selection can stay the same while the outcome changes.

### Audit which changed lines ran

A green first batch can exercise every changed statement and still miss the other exit from a condition. `stratum patch-audit` compares the head side of a Git diff with **measured branch coverage on that head**. It reads local JSON and committed Git objects. The command never runs tests or imports the target.

[Inspect six patches in the browser](https://aryansaini26.github.io/CodeAtlas/try/coverage.html) · [Repeat the measurements](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/patch_audit)

#### Collect two independent runs

Work in a clean checkout at the reviewed commit with both revisions available. Install the full Stratum CLI, pytest and pytest-cov. Replace `src` with the measured package and the first test path with a real test in your project. Use a source root so the export includes files no test imported. Use the same coverage configuration for both runs. If your project has a configuration already, add the static context to a copy of it.

```sh
set -e
head=$(git rev-parse HEAD)
base=$(git merge-base origin/main "$head")
reports=$(mktemp -d)
printf '[run]\ncontext = %s\nbranch = True\n' "$head" > "$reports/run.ini"

COVERAGE_FILE="$reports/early.cov" python -m pytest tests/test_cart.py \
  --cov=src --cov-config="$reports/run.ini" --cov-report=
COVERAGE_FILE="$reports/early.cov" python -m coverage json \
  --rcfile="$reports/run.ini" --show-contexts -o "$reports/early.json"

COVERAGE_FILE="$reports/full.cov" python -m pytest \
  --cov=src --cov-config="$reports/run.ini" --cov-report=
COVERAGE_FILE="$reports/full.cov" python -m coverage json \
  --rcfile="$reports/run.ini" --show-contexts -o "$reports/full.json"

stratum patch-audit --base "$base" --head "$head" \
  --early-json "$reports/early.json" --full-json "$reports/full.json"
```

For a single commit on main, use `HEAD^` as the base instead of the merge base. On a branch, use the real target branch. Keep the coverage files private. Dynamic contexts are optional and can include parameter values. A matching SHA is a label, so verify the clean checkout, successful test runs and intended test scope separately.

#### Read the result

For `--format json`, the schema is `stratum.patch-audit.v1`. Files report changed statements by line number and branch exits as `[source, destination]`. A negative destination denotes a scope exit. Only a branch **starting** on a changed line counts. A changed target of an unchanged branch can count as a statement independently.

| Group | Meaning |
| --- | --- |
| `both` | The early and reference runs reached the location. |
| `full_only` | The reference run reached a location the early run missed. |
| `early_only` | Only the early run reached it. Check for different inputs, ordering or environment. This counts as a gap. |
| `missed` | The reference run missed the location and there is no early hit. |
| `covered` | The reference run reached it and there is no paired early report for that file. |

Omit `--early-json` for a reference-only review. A missing reference file stays unmeasured. A missing early file in a paired review cannot count as a gain. The command rejects mixed labels, reports without branch data, inconsistent counts and incompatible sets of statements, exclusions or branch destinations. Exact repository-relative paths must match.

The audit counts added or replaced Python source lines. Deleted files, test filenames matching `test_*.py` or `*_test.py`, `conftest.py`, non-Python changes and deletion-only edits are listed for separate review. Renames count as deletion and addition. Exclusions and physical lines that have no executable statement are counted separately. A diff with no readable hunk, such as a binary or mode-only Python change, needs manual review. Limits are 256 paths, 100,000 new lines per analyzed file and 128 MiB per export.

#### Add a CI summary

After the independent test jobs pass, keep their ordinary success checks. In GitHub Actions, append this optional report to the job summary using the variables above.

```sh
stratum patch-audit --base "$base" --head "$head" \
  --early-json "$reports/early.json" --full-json "$reports/full.json" \
  --format markdown --fail-on-gap >> "$GITHUB_STEP_SUMMARY"
```

The default is advisory. With `--fail-on-gap`, exit 1 means a reference statement or branch gap, a missing report file entry in a requested comparison, or an unreadable Python diff. Invalid reports, missing input files and invalid revisions exit 2. An empty in-scope diff has no measured gaps. No mode verifies assertions, completeness of the test suite or production safety.

### What one real change looked like

On [Stratum PR 28](https://github.com/AryanSaini26/CodeAtlas/pull/28), 1,274 tests passed at base `5f3c216`. Comparing that coverage with `dea6c0a` yielded one eligible selector, `tests/test_demo_monorepo.py::test_demo_monorepo_blast_radius`. It had executed five of the nine replaced or removed lines in `src/codeatlas/pr_analysis.py` at lines 88, 119, 121, 126 and 128. Four old lines had no eligible observations. The patch also added 46 source lines and edited `tests/test_pr_analysis.py`. That file belongs in the next run. **Run the full suite before merging**, even when every old line has a match.

### Verify what ran on the reviewed commit

Export an execution request from the repository root. Save the richer `--format json` report separately if you also want the line evidence.

```sh
head=$(git rev-parse HEAD)
stratum test-plan --base "$(cat ../baseline-revision)" --head "$head" \
  --coverage-json ../base.json --limit 3 --format manifest > ../plan.json
```

The `stratum.test-plan.v1` object has exactly five fields.

| Field | Meaning |
| --- | --- |
| `schema` | `stratum.test-plan.v1` |
| `base` | Full earlier commit ID, matching the coverage label when coverage is used |
| `head` | Full commit ID under review |
| `changed_tests` | Ordered repository-relative test paths to expand against a fresh collection at head |
| `selectors` | Ordered, exact pytest node IDs, including parameter values and any qualifying unchanged doctests |

Keep the manifest private if test IDs contain sensitive values. Treat each ID as one string. Do not interpolate IDs into shell commands. If either list is empty, run the other. If both are empty, proceed directly to the complete suite.

[CodeTrials](https://github.com/AryanSaini26/CodeTrials/tree/main/examples/jobs) independently collects the reviewed checkout, expands each changed file in collection order and appends the exact selectors. It checks the commit, rejects missing IDs and verifies receipts against the expected jobs. The complete suite has its own job even if every early test passes. A manifest by itself cannot establish that any test ran.

### Try a deliberate miss locally

Use Python 3.12 with the full Stratum package, pytest-cov and a local CodeTrials checkout installed. From the Stratum source tree, point `ct` at that checkout. This demo creates a new temporary directory and two tiny Git commits. It runs only the generated cart tests.

```sh
ct=$(cd ../CodeTrials && pwd)
out=$(mktemp -d)
python tools/test_plan_demo.py "$out/demo"
cd "$out/demo/repo"
python "$ct/examples/jobs/run.py" ../plan.json "$out/proof" \
  --commit "$(git rev-parse HEAD)" --run cart --configuration py312
```

Expect exit **1** with `status: not_clean`. The receipt test passes and the selected discount test fails. The complete suite catches a second failure in `test_quantity`. Check `comparison.missed_by_early` and both verified jobs in `$out/proof/review.json`. Exit 2 indicates an invalid or incomplete run. The [six-case timing study](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/early_batch) compares both rankings, changed tests alone and ordinary pytest order.

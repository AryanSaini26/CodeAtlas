# Stratum

**Where should you look when a Python test fails inside a dependency?** Give Stratum a pytest node ID, traceback or bug report. It shows the last local path alongside ranked alternatives, relevant source lines and suggested tests. Git supplies the committed snapshot. The local CLI needs no account, API key or running service.

**[Reproduce the traceback benchmark](benchmarks/field/tracebacks/#root-cause-retrieval)**. The [Agent Retrieval Bench maintainer](https://github.com/eyuansu62/agent-retrieval-bench/issues/22#issuecomment-8307885385) independently reproduced all 101 rankings. Mean Recall@20 was 59.08% using file and symbol chunks, compared with 46.20% using file chunks alone. [Report a result or mismatch](https://github.com/AryanSaini26/CodeAtlas/issues/new?template=reproduction.md) without sharing private code.

**[Which files would you open first?](https://aryansaini.dev/validation/#stratum)** On 483 historical test and source changes across 12 Python repositories, adding calls ranked a modified source file first 279 times, up from 219 using only the test name. The optional `--keep-test-lead` recovered nine top-two hits but displaced eleven on four new repositories. [Check the gains and losses on your own history](benchmarks/workspace/COCHANGE.md#if-you-have-time-to-open-two-files).

**[Trace a ranking regression](examples/rollout/README.md#trace-rank-history)** · [Try a traceback](https://aryansaini.dev/demo/stratum/) · [Run the regression tests](tests/test_rank_history.py)

**[See two files change the ranking together](https://aryansaini.dev/stratum/rollout/?plan=history&example=paired)**. In this synthetic Git history, restoring any one file leaves the wrong result on top. One of three pairs recovers the definition. Stratum checks every pair when no single restore works and up to eight package files changed.

**[Which edit changed the first result?](https://aryansaini.dev/stratum/rollout/?plan=history)** The file defining `metric` fell out of first place for 28 commits in Stratum’s search of humanize. The first and last commits looked fine. Restore one edit in memory to see the ranking flip, then [trace a Python repository locally](examples/rollout/README.md#trace-rank-history).

**[Did the index or scorer change?](https://aryansaini.dev/stratum/rollout/?plan=release)** Replay a wrong result and an unexpected build. On two Git snapshots, three queries out of 312 separated four SQLite search configurations even with one wrong reply. On 14 intervening commits, 36 of 84 comparisons matched a planned configuration exactly. [Check your build ID and rankings together](examples/rollout/README.md#check-two-git-revisions) or [bring an existing search export](examples/rollout/README.md#use-a-different-search-engine).

**[Which shards kept the old ranking?](https://aryansaini.dev/stratum/rollout/)** Replay a search deployment across 16 shards. Four queries distinguish all 65,536 binary assignments on one frozen SciFact index. [Remove a response](https://aryansaini.dev/stratum/rollout/?plan=full&omit=15) or [calibrate an offline reference and check a local capture](examples/rollout/README.md).

**[Should we upgrade ONNX Runtime?](https://aryansaini.dev/stratum/runtime/)** Compare repeated CPU measurements and check the noise on the same host. In a 16-session study, four of 16 comparisons crossed the 10% slowdown limit even with identical binaries. [Capture your own upgrade or isolate a synthetic FP16 Gemm](examples/runtime/README.md) with output checks, per-worker build evidence and a repeatability gate.

**[Which copy did pytest run?](https://aryansaini.dev/stratum/origin/)** In a recorded example, both tests pass even when the checkout shadows the installed wheel. [Trace your own definitions](https://github.com/AryanSaini26/CodeAtlas/tree/main/examples/origin) and check whether any eligible CI job still runs them.

**[Compare backend tests](https://aryansaini.dev/stratum/coverage/)** on three vLLM revisions. A single marker moved between two tests. [Check your merge](docs/cli.md#compare-backend-tests) against both parents, then compare the plan with actual pytest outcomes. The browser viewer reads local reports without uploads.

**[Review a pytest version cap](https://aryansaini26.github.io/CodeAtlas/workarounds/)** across two Linux installs. All 144 synthetic probe calls passed, yet the known broken pair split the group on all six runs. [Collect your own evidence](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/workarounds).

**[Replay four package upgrades](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/release_pairs)** with `stratum release-pairs`. Compare the working, broken and repaired versions of Starlette, Flask, Typer and requests-toolbelt across 36 isolated runs.

**[Compare downstream test orders](https://aryansaini26.github.io/CodeAtlas/downstream/)** on recorded HTTPX and Click upgrades. Adjust the CI budget to see the failures an order missed. [Record your own consumer tests](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/downstream).

**[Try three real fixes in your browser](https://aryansaini26.github.io/CodeAtlas/try/)** · [Download the portable Python CLI](https://aryansaini26.github.io/CodeAtlas/try/#local)

On [680 SWE-bench issues](https://github.com/AryanSaini26/CodeAtlas/actions/runs/51716163019/job/159873196493), the optional definition ranker put a changed file first on **390 of 680** reports. The default ranked 367 first and weighted BM25 ranked 319 first. The optional strategy gained 38 first hits and lost 15 against the default.

Pick a file before seeing the patch. Compare the leads when they disagree, then try a bug in your own repository.

**[Compare file rankings in the lab](https://aryansaini.dev/lab/?project=stratum)** on 100 historical fixes. Try a one-file inspection budget, then expand to five and check the original patch.

For a separate replay on 680 SWE-bench issues, run `python benchmarks/workspace/budget.py --files 1` from the repository root. Combined ranking found a changed file first on **367 of 680** reports versus 319 for weighted BM25 and 259 for the lexical baseline. Without Python paths the lead over weighted BM25 narrowed to 226 versus 223 on 475 reports. [Try the optional declaration search](benchmarks/workspace/DEFINITIONS.md). Use `--group verified` or `--group transfer` for a single cohort and `--fail-on-loss` to flag any lost hits in CI.

Stratum is the product name. The GitHub repository and original Python package retain the CodeAtlas name for compatibility.

[Capture both test runs and generate a patch coverage summary](CAPTURE.md) with one command on a trusted checkout.

## Run a Local Example

Try the lightweight investigator with Git and Python 3.11+ with SQLite FTS5. It has no third-party runtime dependencies. The demo creates two temporary Git revisions, ranks the original files, shows the actual patch and cleans up after itself. You can run it outside a repository.

```sh
uvx --from https://aryansaini26.github.io/CodeAtlas/try/stratum_trace-1.2.0-py3-none-any.whl stratum-trace --demo
```

![Synthetic refund demo. The traceback points to checkout.py. The second lead, returns.py, contains the missing delivery fee.](https://aryansaini26.github.io/CodeAtlas/try/terminal.png)

To keep the command, install the [wheel](https://aryansaini26.github.io/CodeAtlas/try/stratum_trace-1.2.0-py3-none-any.whl) with uv or pipx. [Check the SHA-256 digest](https://aryansaini26.github.io/CodeAtlas/try/stratum_trace-1.2.0-py3-none-any.whl.sha256). For plain Python, download [stratum.pyz](https://aryansaini26.github.io/CodeAtlas/try/stratum.pyz) and its [checksum](https://aryansaini26.github.io/CodeAtlas/try/stratum.pyz.sha256), then run `python3 -IS stratum.pyz --demo`.

```sh
uv tool install https://aryansaini26.github.io/CodeAtlas/try/stratum_trace-1.2.0-py3-none-any.whl
stratum-trace --version
# From your own repo, point to a pre-fix report and a single-parent fix.
stratum-trace --file failure.txt --fixed-by HEAD --json
```

`stratum-trace` accepts the same investigation arguments as `stratum investigate`. The portable `stratum-trace` wheel (1.2.0) handles failure reports. The full `stratum-investigator` checkout (1.1.0) provides `stratum` and `codeatlas` with graph indexing, language parsers and optional integrations. The two packages have separate version histories. Build both portable artifacts from source with `python tools/build_portable.py dist --wheel` using uv 0.9.18.

[Try two timed examples in your browser](https://aryansaini.dev/demo/stratum/#experiment) · [Check all 680 outcomes](benchmarks/workspace/PATHS.md) · [Report a miss](https://github.com/AryanSaini26/CodeAtlas/issues/new?template=investigation.yml)

## Try One Failure

From a Python package repository with Git and uv, substitute a failing node ID from your own test suite.

```sh
uvx --from git+https://github.com/AryanSaini26/CodeAtlas.git stratum investigate 'tests/test_orders.py::test_refund'
```

For a repeatable example, clone Stratum and try its own tests. This path uses Python 3.11+ with SQLite FTS5 and Git. It requires no pip install.

```sh
git clone --depth 1 https://github.com/AryanSaini26/CodeAtlas.git
cd CodeAtlas
python3 -IS stratum.py 'tests/test_investigation.py::test_limits'
```

For recurring Python investigations install with `pipx install git+https://github.com/AryanSaini26/CodeAtlas.git`. Use a short report, up to 16,384 characters. Supply a whole node ID on its own to inspect calls in that test without collecting or executing it.

```sh
stratum investigate --file failure.txt --ref HEAD
stratum investigate --repo ./service --json --bytes 8192 - < failure.txt
```

The **entire JSON response** fits the requested byte budget, including metadata and newline. A smaller budget can omit secondary leads or excerpts. The CLI reads committed package files up to 2 MB, excludes root-level scripts and ignores working-tree edits. It uses name matches for possible callers and tests. Check aliases, dispatch and parametrization before acting. A traceback path can be right even when another file ranks first.

## Would It Have Found Your Last Fix?

Use the original failure text and a single-parent fix commit in a repository with history.

```sh
stratum investigate --file failure.txt --fixed-by HEAD --json
```

The command searches the **parent** first, freezes the packet, then checks its leads against files touched by the fix. The summary contains only counts, a rank and flags. No filenames, hashes, tracebacks, source or telemetry. A null rank with eligible files means a miss. Zero eligible files means the case cannot be scored. Use a pre-fix report to avoid giving away the answer. A file hit alone cannot establish the cause.

### Would the experimental ranker help your team?

Compare the default and `--definitions` on the same fixes. Keep a private `cases.json` outside the repository. Replace these examples with original reports and distinct single-parent fixes from one project. Pin commit hashes for repeatable runs.

```json
[
  {"fix": "HEAD~1", "report": "refund_fee() applied twice on returns"},
  {"fix": "HEAD", "report": "tests/test_cart.py::test_tax_rounding"}
]
```

From a Stratum checkout, run the [local comparison](tools/compare_replays.py) with Git and Python 3.11+.

```sh
python3 -IS tools/compare_replays.py ../cases.json --repo ../shop --limit 5 --bytes 8192
```

Each strategy gets the same file and byte limits. The table counts changed-file hits in the **returned leads** at each cutoff from one through five files. A tie can hide a tradeoff. If both rankers score one hit at the first file, `1 / 2` means the experiment gained case 1 and lost case 2. Case numbers start at one in input order. The tool excludes fixes with no eligible files from the denominator.

Add `--json` for per-case ranks without report text, paths or commit IDs. Add `--fail-on-loss` for CI. It exits 1 if any cutoff loses a hit, even if the totals improve, and 2 for invalid input or no scorable fixes. Each fix runs two independent local investigations, so start with a small sample.

## Which tests should I run first?

[Prioritize pytest cases using a local coverage report](docs/cli.md#choose-which-pytest-cases-to-run-first) recorded at the base commit. The planner picks the test that executed the most changed lines in that revision, then adds tests that reach different lines. It shows exactly which old lines each test exercised, which observations fell outside your budget and where evidence is missing.

```sh
# First run, without a coverage artifact
stratum test-plan --base origin/main --head HEAD --ranking changed --format manifest
# Subsequent runs, using an earlier coverage report
stratum test-plan --base origin/main --head HEAD --coverage-json ../base.json --limit 3
```

Use [`--format manifest`](docs/cli.md#verify-what-ran-on-the-reviewed-commit) to put changed tests first and pass both commit IDs to [CodeTrials](https://github.com/AryanSaini26/CodeTrials). It checks the early batch and the independent full suite against the reviewed checkout. [Run the local demo](docs/cli.md#try-a-deliberate-miss-locally) to see a failure that only the full suite catches.

In a [six-case replay](benchmarks/early_batch/README.md) across Click, Humanize and more-itertools, changed tests alone found 24 of 36 newly failing pytest IDs. Both ranking methods found 28 when allowed up to three more tests. They missed the same eight. Three cases were historical and three deliberately seeded. Keep the full suite as the release gate.

The optional [`--ranking impact` strategy](docs/cli.md#follow-imports-and-diversify-overlapping-tests) keeps every greedy pick and uses spare slots for possible import users and different execution paths. In a [follow-up on the same six changes](benchmarks/impact/README.md), it found 32 of 36 failing IDs. The four extra detections cost seven more tests. Three were doctests on an edited module. One came from a deliberate spacing regression. These cases informed the design, so the follow-up also measures renamed imports on a different project.

If the patch only adds statements, [`--ranking anchors`](docs/cli.md#find-tests-around-inserted-statements) can use prior tests of an unchanged neighbor. [Try one test at a time](https://aryansaini26.github.io/CodeAtlas/try/tests.html). In [two seeded experiments](benchmarks/anchors/README.md), it caught **49 of 51** failing early returns versus four for the widest test in each module. With input guards at the same sites, 15 edits broke the reference subsets. It caught just **six of 15**.

### What actually ran on the patch?

[`stratum patch-audit`](docs/cli.md#audit-which-changed-lines-ran) compares an early test batch with an independent reference run on the same commit. It reports missed statements, untaken branch exits and missing files. Use it locally or add a Markdown summary to CI.

[Inspect six historical patches](https://aryansaini26.github.io/CodeAtlas/try/coverage.html) · [Reproduce the results](benchmarks/patch_audit/README.md)

In those six examples, the broader test subsets reached **10 more changed statements and 13 more branch exits**. Seventeen changed statements and nine exits still went unobserved, all on the same Toolz change. These counts describe execution under Python 3.12. Keep the full suite and review what the tests actually assert.

## When It Helps

On [680 historical reports](benchmarks/workspace/PATHS.md#what-does-the-actual-8-kib-packet-deliver), the command put a changed file first 370 times and in the first five 550 times. The last local path and the first suggestion disagreed on 42 reports. Stratum alone hit on 19, the path alone on 13, both on 2 and neither on 8. That is why the command shows both. On reports without paths, the original ranker led BM25 by just three first hits in 475 cases. The [replay](https://aryansaini26.github.io/CodeAtlas/try/#evidence) separates first-file hits from changed lines visible in the 8 KiB packet. No time savings or repair success are inferred. See the [proposed field trial](docs/field-trial.md).

A [separate 50-title pilot](benchmarks/workspace/LATER.md) went the other way. Weighted BM25 put a changed file first 18 times and Stratum did so 17 times. Lean kept the same first hits but showed a changed line in 9 of 39 eligible cases, compared with 10 for full. No local path resolved on these short titles.

## Use It in Your Workflow

- **VS Code** · Install the [extension](vscode-extension/README.md), select a traceback and run **Stratum: Investigate Python Failure**. Download the VSIX from the `stratum-editor` artifact of a passing [CI run](https://github.com/AryanSaini26/CodeAtlas/actions/workflows/ci.yml).
- **MCP** · From a checkout install `python -m pip install ".[mcp]"`. Start `stratum serve --profile lean` in the target repository for five tools including `investigate_failure`. The default `stratum serve` keeps all 31. [Compare the profiles](docs/mcp-tools.md) with `stratum mcp-cost`. The requesting client receives source excerpts. Review its data policy first.
- **GitHub Actions** · Use [this composite action](action.yml) after checkout on a Linux runner with Python 3.11+ and Git. Pin a reviewed commit. The `packet` output is a temporary path on that runner. No automatic comments, artifact uploads or test runs.
- **Code graph** · [Review Python import paths across two commits](docs/cli.md#check-a-python-change) with `stratum pr-analyze`. The [CodeAtlas engine](PROJECT_REFERENCE.md) also supports persistent indexing, impact queries, a web UI and symbol search. [Explore a snapshot](https://aryansaini.dev/demo/stratum/).

```yaml
- uses: AryanSaini26/CodeAtlas@main
  id: investigate
  with:
    report: failure.txt
    revision: HEAD
```

<details>
<summary>Benchmark history, graph consistency and paired search protocol</summary>

**[Does the new excerpt help outside Django?](benchmarks/workspace/ADAPTIVE.md)** In the same 8 KiB budget, syntax-aware excerpts put a changed line in view for 227 of 530 eligible issues, up from 180. Django accounted for 23 of the 47 additional hits. Excluding it leaves a net gain of 24. Results improved in seven repositories and tied in five. Run `python benchmarks/workspace/compare_excerpts.py` to exclude each repository in turn. This measures visibility before a fix.

Adding one-hop import evidence put a changed file first on **20 of 39 path-free issues**, up from 17. Plain BM25 got 22, so the new option stays experimental. Recompute the tables from the checkout with `PYTHONPATH=src:tools python benchmarks/workspace/signals.py`.

## Can the reader see the line that changed?

[Adaptive source excerpts](benchmarks/workspace/ADAPTIVE.md) located a changed line in **227 of 530** scorable issues, up from 180 under the same 8 KiB limit. I measured 62 gains and 15 regressions. On a separate 2026 sample, the improvement narrowed to one case. The investigation packet shares its budget with metadata, so these figures apply only to the standalone selector.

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

[Results and caveats](benchmarks/workspace/GENERALIZATION.md) · [Ranking implementation](src/codeatlas/investigation/issue_search.py) · [Reproduce the four-repository test](benchmarks/workspace/heldout.py)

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

**52.4% less indexing time** · Replaying 1,000 historical file operations from Poetry took 16.9 seconds with incremental graph updates and 35.6 seconds with full rebuilds. Both produced the same graph at all 100 checkpoints. [Inspect the comparison](https://github.com/AryanSaini26/CodeAtlas/actions/runs/51716163019/job/159871613423) · [Method and limitations](EXPERIMENTS.md)

**[Replay a commit between reads](https://aryansaini.dev/demo/stratum/#reliability)** · A reader could report zero files and one Python file when a writer committed between two queries. The file-backed API now uses one SQLite snapshot per response. [See the regression tests](tests/test_api/test_reindex_isolation.py) and [CI results](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50894337273/job/157098380393).

</details>

## Quick start

Use Git and Python 3.11 or newer. On macOS or Linux, install directly from this checkout. The package named `codeatlas` on PyPI belongs to a different project.

```bash
git clone https://github.com/AryanSaini26/CodeAtlas.git
cd CodeAtlas
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ".[languages]"
codeatlas index .
codeatlas stats
codeatlas query "index"
codeatlas query --prose "find dependencies for a symbol" --limit 5
```

**Choose your parser set.** A plain install now includes only the Python grammar. Install `.[languages]` to retain all 24 parsers when upgrading or indexing mixed repositories. The registry warns about missing grammars. A partial index cannot answer questions about omitted files. The dev and all extras include the full set. The container runs as UID 10001 and needs write access to its graph directory.

On Windows, activate the environment with `.venv\Scripts\Activate.ps1` in PowerShell. For semantic search, install `python -m pip install ".[search]"`. For MCP, use `python -m pip install ".[mcp]"`. See the [web UI setup](PROJECT_REFERENCE.md#web-ui) for frontend build steps.

[Full experiment archive](EXPERIMENTS.md) · [Architecture and configuration](PROJECT_REFERENCE.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

### Operate the hosted service

Use a writable volume owned by UID 10001 at `/data`. Migrate ownership before starting the non-root image with a pre-existing volume. The hosted service exposes `/api/hosted/v1` and `/health`. Run the single-repository API separately and restrict its root with `STRATUM_REPO_ROOT`. MCP file reads default to the current working directory.

Use `X-Stratum-Admin` with `STRATUM_ADMIN_TOKEN` for hosted metrics. With no admin token, that endpoint is disabled. Keep local development mode off on shared deployments. GitHub setup waits for a signed installation event. Provide the webhook secret before installing the app. A manual hosted sync queues work, so poll its status before fetching a graph. SQLite state, worktrees and graphs must stay together on persistent storage.

### Back up an active graph

Run `codeatlas backup snapshots/today.db --db .codeatlas/graph.db --timeout 60` after creating the snapshots directory. The CLI copies committed SQLite pages, including the active write-ahead log, into a temporary database. It validates the graph schema, foreign keys, SQLite integrity and full-text index against symbol contents before publishing to a new path. Existing files are never overwritten. The destination filesystem must support hard links. The timeout covers the copy phase.

Check a saved graph with `codeatlas doctor --check db --db snapshots/today.db --json`. This quick check opens the graph read-only without installing missing tables or triggers. Errors return exit status 1 in both text and JSON modes. For recovery, point a new process at a working copy of the snapshot, run a known search and compare the reported counts before switching readers. Keep backups outside the indexed tree. Repository files, configuration and optional vector indexes need separate copies.

## Architecture decisions

[SQLite reads](docs/adr/001-storage.md) · [Index publication](docs/adr/002-index-publication.md) · [Hosted access](docs/adr/003-hosted-boundary.md) · [Capacity limits](docs/adr/004-capacity.md)

### Replaying cross-platform traceback frames

A lone Python frame with a unique local path now leads the results. Windows separators, quoted paths with spaces and installed packages that omit the source tree's `src/` prefix work in both excerpt modes. Reports with additional text still use the combined ranking.

The [frame replay](benchmarks/workspace/trace_frames.py) selects the middle eligible line in each committed Python package file with at least 20 nonblank lines shorter than 120 bytes. It generates one Windows frame and one POSIX frame for each file. Success requires the first result to contain the correct source line within a 256-byte JSON excerpt. This measures synthetic frame handling on public code. It does not measure bug localization on human reports.

With Stratum installed from this checkout, run the following in a workspace with two fresh fixture directories.

```sh
git clone https://github.com/jseutter/ofxparse.git sample-ofxparse
git -C sample-ofxparse checkout 25aa80072be71da9f4ea0924ae1d1aaea2d5820c
git clone https://github.com/csingley/ofxtools.git sample-ofxtools
git -C sample-ofxtools checkout 7bede081ed5dd3da0696b168b2b6568ea1777655
python benchmarks/workspace/trace_frames.py sample-ofxparse sample-ofxtools
```

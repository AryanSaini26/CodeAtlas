# Which downstream checks belong in the first few seconds?

[Open the interactive replay](https://aryansaini26.github.io/CodeAtlas/downstream/) or inspect [the ranking code](../../src/codeatlas/downstream.py). Stratum ranks an approved list of consumer checks from **baseline** Python calls and timings. Its report shows the ordering, excluded tests, missing evidence, and which failures actually fit the budget. Keep full CI running.

## Replay an existing record

Use the full CLI from this checkout, Python 3.11 or newer. No API keys, model calls or archived packages are needed for replay.

```sh
python -m pip install -e .
D=benchmarks/downstream/httpx
stratum downstream "$D/policy.json" "$D/base.json" --budget-ms 2200
stratum downstream "$D/policy.json" "$D/base.json" --budget-ms 2200 \
  --candidate "$D/candidate.json" --strategy all --format json
```

For an advisory CI summary, redirect the Markdown output to `"$GITHUB_STEP_SUMMARY"`. Use an explicitly reviewed policy, built independently of the candidate. The report engine reads JSON and never imports a project or starts a test. Exit status reflects whether the report could be produced. A report with no detected failure is **not** a compatibility certificate.

```sh
stratum downstream "$D/policy.json" "$D/base.json" \
  --candidate "$D/candidate.json" --budget-ms 2200 --format markdown >> "$GITHUB_STEP_SUMMARY"
```

The cross-project plan uses `stratum.downstream-plan.v1`. It does not change the five-field `stratum.test-plan.v1` interchange used by CodeTrials.

## What actually happened

The [HTTPX 0.28.0 release](https://github.com/encode/httpx/releases/tag/0.28.0) removed the deprecated `app` and `proxies` keywords. We ran constructor checks against actual released wheels, including [Starlette’s earlier fix](https://www.starlette.io/release-notes/#0372-march-5-2024) and [OpenAI Python’s later fix](https://github.com/openai/openai-python/blob/v1.55.3/CHANGELOG.md#L3-L9). No remote requests are part of the probes.

| Consumer | Check | HTTPX 0.27.2 | HTTPX 0.28.0 |
|---|---|---|---|
| Starlette 0.36.3 | Override the user agent in TestClient | Pass with a deprecation warning | TypeError for app |
| Starlette 0.36.3 | Same initialization, deprecations treated as errors | Fails already | TypeError for app |
| Starlette 0.37.2 | Both checks | Pass | Pass |
| OpenAI 1.55.2 | Create synchronous and asynchronous clients | Pass | Both reject proxies |
| OpenAI 1.55.3 | Same two initializations | Pass | Pass |

The older Starlette release [treats warnings as errors](https://github.com/Kludex/starlette/blob/0.36.3/pyproject.toml#L80-L91). That strict check was already red. It is **not** a fourth new failure. The two OpenAI failures reach different constructors but share a cause. At 2,200 ms, the diverse order missed all three new signals. Shortest-first found one. At 4,000 ms all five orders caught all three. The demonstration deliberately includes later fixes as controls.

The [Click 8.3 case](https://typer.tiangolo.com/release-notes/) was recorded after the ranking rules were frozen. Typer 0.17.4 no longer produced the expected missing-argument usage error. With a supplied argument, it still printed the right greeting. Typer 0.18.0 passed both. The trace contained no direct calls from Typer into the targeted Click internals. Ordering by direct coverage alone cannot explain this change.

These are deliberately selected examples on one Linux machine. They measure individual compatibility probes, not entire consumer test suites, user traffic, prevented incidents or elapsed time saved on a production system.

## How the queue is scored

1. Accept only named test aliases and pinned consumer, environment and upstream artifact digests. Reject duplicated attempt IDs, mismatched builds and unknown evidence. A baseline failure, skip, missing result or disagreement is held out.
2. Estimate the cost of a sequential queue using median baseline duration plus startup once per consumer. A cheap check may become available after its worker starts. Recompute the next choice at every step. Ties use consumer ID and test name.
3. The default order favors new target symbols, then a new package with fresh evidence, then new caller locations and shorter tests. A site is the package, target, caller module and line. A moved line can look new. If no observed call helps, use estimated time. Other orders use marginal symbol coverage, shortest duration, words shared with the test alias, or maintainer priority. In this study priority means list order, **not** observed popularity.
4. Freeze the queue without candidate observations. For replay, use medians from the candidate to estimate when each check would finish. Only count new failures finishing inside the budget. Missing candidate timing stops the clock for all later checks. Report every repeatable observed failure outside the deadline as a miss. Larger budgets can change which check is scheduled first.
5. Count by consumer, phase and signature. Require two or more consistent observations on each side. Skips, missing data, infrastructure errors, one-off results and disagreements remain unresolved. A new setup or collection failure is distinct from a test failure. They are evidence to investigate, not proof the upstream patch caused a bug.

The timings reflect fresh Python worker processes with local wheels, cached files and shared machine load. They include the cost of loading the recorder and imports. They exclude environment provisioning and package downloads. Summing median costs is a simulation of a sequential schedule. A different order can affect cache reuse. The matrix below also times an immediate second invocation in the same worker. Failed imports can leave a partially warmed interpreter.

## Record your own checks

Run the optional bridge **only in a trusted serial pytest job**. Supply an allowlist in the shape of [policy.json](httpx/policy.json), then record one side of one consumer at a time. Use SHA-256 of the actual built wheels. The environment fingerprint should cover Python, platform, dependencies other than the varied upstream, test revision and command. Test IDs in the policy are short stable aliases. Map them to the exact node IDs actually collected by pytest.

For example, adapt the policy and the following run descriptor to your test environment. Replace the digest placeholders with full lowercase SHA-256 values.

```json
{
  "consumer": "service-1.2",
  "wheel": "<consumer wheel digest>",
  "environment": "<test environment digest>",
  "upstream": "<base or candidate wheel digest>",
  "attempt": 1,
  "module": "service",
  "symbols": ["library._api.Client.__init__"],
  "selectors": {"client-headers": "tests/test_client.py::test_headers"}
}
```

```sh
python -m pytest -p codeatlas.downstream_pytest \
  --stratum-run run.json --stratum-output base-1.json \
  tests/test_client.py::test_headers
```

The recorder preserves pytest's exit status. It writes a new file only for a complete serial run. It refuses extra tests, duplicate selectors, retries within one process, an active profiler, xdist workers or a preexisting destination. A collection abort yields no file. Preserve the original CI error separately. A trusted external reporter can represent a known collection failure with the `collection` state. Never interpret a missing capture as a pass.

Repeat in clean workers with incremented attempt numbers. Feed each additional file with `--also-base` or `--candidate`. To compare a new build against the same baseline, change the approved upstream head digest and use the corresponding candidate captures.

```sh
stratum downstream policy.json base-1.json --also-base base-2.json \
  --candidate head-1.json --candidate head-2.json --budget-ms 300000
```

A direct observation includes target symbol, caller module and line. The recorder uses Python profiling on the current thread. It stores no arguments, local variables, traceback text or source paths. It sees calls through wrappers such as [TestClient's call to super()](https://github.com/Kludex/starlette/blob/0.36.3/starlette/testclient.py#L429-L436) when a target Python frame is entered. It can miss native code, imports, indirect calls, separate threads, binding failures and calls beyond the first 256 unique sites. The pytest bridge measures startup from configuration through collection, excluding process creation. It hashes a check alias and crash line as a coarse failure signature. Different causes on one line can be grouped.

**Trust boundary.** The bridge trusts the build metadata supplied by your runner. The replay validates matching declarations, not their authenticity. Verify installed wheel digests and environment identity independently in CI. Use your own runner isolation, a trusted base policy and per-run artifact provenance. Do not run unreviewed dependencies or PR code in a job with secrets, write permissions or unrestricted networking. Keep report artifacts private if module names or release information are sensitive. Reports are bounded to 8 MiB per input, 128 consumers, 2,048 checks, and 2,048 runs per side.

## Reproduce the measurements

The data and the scripts are versioned together. Inspect the small probes before running any packages. Use a disposable Python 3.12 environment without secrets and restrict network access during the measurements. Download the reviewed Python wheels individually because multiple releases of each package are intentionally present. The scripts verify the selected wheel hashes against the committed lists. No credentials are needed.

```sh
P=benchmarks/downstream
python -m pip install -e .
python -m pip install -r "$P/runtime.txt"
mkdir -p .codeatlas/approved-wheels
for lock in "$P/wheels.txt" "$P/matrix-wheels.txt"; do
  while read -r package digest; do
    python -m pip download --no-deps --only-binary=:all: "$package" -d .codeatlas/approved-wheels
  done < "$lock"
done
python -I "$P/record.py" .codeatlas/approved-wheels httpx --out .codeatlas/fresh-httpx
python -I "$P/record.py" .codeatlas/approved-wheels click --out .codeatlas/fresh-click
python -I "$P/matrix.py" --wheels .codeatlas/approved-wheels --output .codeatlas/fresh-matrix.json
```

Use `python benchmarks/downstream/export.py` to regenerate the offline page's compact queue data from the committed captures. The browser selects precomputed CLI results, without duplicating the ranking algorithm. Each slider step is 100 ms.

## Eight upstream updates

[Full probe matrix](matrix.json) · [Per-release outcomes at 2,200 ms](results.json) · [Evaluation code](evaluate.py)

The frozen corpus has **30 checks across eight upstream updates**, each repeated three times per side. Twelve checks had a repeatable new failure, 17 remained green and one failed on the baseline. These 12 signals include two failures of separate SDK constructors with the same cause. They are not 12 independent production incidents.

With seven later controls excluded, the queue has 23 checks, including 12 regressions, 10 stable passes and one old failure. At 2,200 ms per update, diversity caught the two affected SDK constructors and missed Starlette. Fastest-first caught Starlette and missed those two SDK checks. Fastest-first reported the HTTPX break in 1,102 ms against 1,815 ms for diversity. More failure signals and earlier warnings are different goals.

| New signals found out of 12 | Call diversity | Fastest | Symbol coverage | Name match | List order |
|---|---:|---:|---:|---:|---:|
| 1,000 ms per update | 8 | 8 | 8 | 8 | 8 |
| 2,200 ms per update | 11 | 10 | 11 | 10 | 10 |
| 2,500 ms per update | 12 | 12 | 12 | 12 | 12 |
| 2,200 ms with later controls | 8 | 9 | 8 | 9 | 10 |

There is no consistent winner. These budgets are illustrative, selected after inspecting the timing distribution. Only the HTTPX example has direct cross-package call evidence. The warm-only comparison at 50 ms caught all eight signals for every method on the six additional release pairs.

This corpus adds import and behavior checks against additional released wheels. No direct calls were recorded for these extra probes. The evaluator preserves the resulting gap by providing no observed sites, so the two coverage-based methods use time for those checks. Separate import probes that exercise different APIs can share an upstream release and budget.

| Change | Observed failure | Consumers checked |
|---|---|---|
| Click 8.1.8 to 8.2.0 | Formatting CLI help raised a TypeError in make_metavar | Typer 0.15.3, 0.16.0 |
| Jinja2 3.0.3 to 3.1.0 | Import of escape | Flask 1.1.2, 2.0.2, 2.0.3 |
| itsdangerous 2.0.1 to 2.1.0 | Import of json | Flask 1.1.2, 2.0.3 |
| Werkzeug 2.0.3 to 2.1.0 | Imports of BaseResponse and safe_str_cmp | Flask 1.1.2, 2.0.3 and Flask-Login 0.5.0, 0.6.2 |
| Werkzeug 2.3.7 to 3.0.0 | Imports of url_quote and url_decode | Flask 2.2.2, 2.2.5, 2.3.3 and Flask-Login 0.6.2, 0.6.3 |
| Werkzeug 3.0.6 to 3.1.0 | Building a test client accessed the removed version attribute | Flask 2.2.5, 2.3.3 |

```sh
python benchmarks/downstream/evaluate.py --budget-ms 2200
python benchmarks/downstream/evaluate.py --budget-ms 2200 --include-controls
python benchmarks/downstream/evaluate.py --budget-ms 50 --warm
```

The default evaluation removes seven probes from later consumer fixes before ranking. These fixes are OpenAI 1.55.3, Typer 0.16.0 and 0.18.0, and Flask-Login 0.6.2 for Werkzeug 2.1 and 0.6.3 for Werkzeug 3.0. It preserves earlier compatible releases and uses baseline timings alone to order the queue. The full demo includes every control. The environment uses a modern interpreter and support dependencies for both sides, not a reconstruction of every historical deployment.

The six additional upstream pairs have separate fresh-process and warm measurements. Fresh cost includes interpreter startup, first invocation and shutdown, subtracting the timed second invocation. Warm cost measures only the second invocation. Cached imports can finish in microseconds. The planner rounds up to 1 ms. The two interactive families have fresh-process costs only, so warm results use a smaller denominator. These timings are machine-specific and susceptible to concurrent load.

The examples were chosen because the API changes were known. Both release pairs involving Click are shown separately from HTTPX. The corpus is too small to estimate field recall. The list order is deliberately simple and often favorable to older broken releases. It should not be interpreted as an objective popularity ranking.

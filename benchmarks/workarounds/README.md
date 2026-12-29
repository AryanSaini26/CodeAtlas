# Review a pytest version cap

[Inspect the worker assignments](https://aryansaini26.github.io/CodeAtlas/workarounds/) · [Raw captures](captures/) · [Opt-in CI example](workflow.yml)

A suite can pass while tests that share a resource run in different processes.
[pytest #15303](https://github.com/pytest-dev/pytest/issues/15303) documents this failure with pytest 9.2.
[pytest-xdist 3.9.0](https://pytest-xdist.readthedocs.io/en/latest/changelog.html)
fixed the grouping mechanism. Stratum checks what ran on each worker in your environment.
It never changes dependencies or opens a pull request.

## Replay the measured example

From this repository's root with Python 3.11 or newer, install the full CLI in a separate tools environment.

```sh
python -m pip install .
stratum workarounds benchmarks/workarounds/policy.json benchmarks/workarounds/captures/*.json \
  --run local-20261228-final --revision 21214ab4405018f8cdece99d728b188ad3e26a7a \
  --format json > report.json
```

Choose **Open local report** in the [viewer](https://aryansaini26.github.io/CodeAtlas/workarounds/).
The browser reads the file locally. It displays the CLI's result and does not verify its origin.
For decisions, run the CLI on trusted artifacts. Use `--format markdown` for a CI summary.
Add `--require-ready` to exit 1 on a hold. By default a valid hold exits 0.
Invalid or mixed evidence returns an error.

The [recorded fixture](https://github.com/AryanSaini26/CodeAtlas/tree/21214ab4405018f8cdece99d728b188ad3e26a7a/benchmarks/workarounds)
is a synthetic project on Linux x86-64. Its consumer checks that two jobs sharing a scratch
directory see the same worker. These results describe this fixture only.

| Installed pair | uv, CPython 3.12.16 | pip, CPython 3.13.5 | Selected consumer tests |
| --- | --- | --- | --- |
| pytest 9.1.1 + xdist 3.8.0 | Together 3/3 | Together 3/3 | Passed twice per path |
| pytest 9.2.0 + xdist 3.8.0 | Split 3/3 | Split 3/3 | Deliberately omitted |
| pytest 9.2.0 + xdist 3.9.0 | Together 3/3 | Together 3/3 | Passed twice per path |

All 144 synthetic probe calls passed. Only the observed worker assignments exposed
the split. Each installation path has its own interpreter. Comparing paths cannot
isolate an installer effect. The browser's missing capture, stale lock and unrelated
reason scenarios are explicitly simulated from the same data. Rebuild them with
`python benchmarks/workarounds/build_demo.py` after installing the CLI.

## Bring a real consumer

1. Find candidate sites in approved files with `stratum cap-sites pyproject.toml setup.cfg`.
   Include every relevant requirements file, test extra and CI config. Add `--json` for
   machine-readable output. This is a narrow text search for literal pytest caps and
   paired xdist constraints. It reads UTF-8 files up to 1 MiB, uses nearby hash
   comments as hints and cannot resolve generated manifests or infer intent.
2. Copy [policy.json](policy.json). Confirm the reason with the maintainer or the
   original change. Set `source` to its repository and issue reference or a path and
   line. Only `reason: loadgroup` is eligible. Use `other` for a pytest-forked or
   pytest.approx concern and `unknown` for an undocumented restriction. Neither can
   be cleared by a worker check.
3. Define a unique path label for each required installation job and interpreter.
   Set `system` from Python's `sys.platform`, `python` to major.minor and `tests`
   to exact pytest node IDs, including parametrizations. In `groups`, name subsets
   of those tests that must run on one worker. Each subset needs at least two
   members. Other tests can remain ungrouped. Use an existing project assertion
   where possible. Keep the regular test workflow.
4. In isolated, trusted jobs install the working pair, the known bad pair and the
   proposed pair using each project's actual installation commands. Run against
   one fixed consumer revision. Keep other installed Python distributions constant
   within each path. If a resolver refuses a pair, leave that capture missing.
   Avoid forced overrides for a purportedly verified install path.
5. Record each stage from the consumer's pytest root. The standalone collector
   uses the selected Python interpreter, pytest and pytest-xdist. It needs no
   Stratum installation. Supply a fresh run ID shared across the comparison,
   your consumer's exact commit and a new output file for each job.

For example, with `STRATUM` set to the absolute path of this checkout and
`OUT` set to a fresh, private output directory, this records the candidate
in one job. Replace the node IDs with your approved tests.

```sh
python -I "$STRATUM/src/codeatlas/worker_probe.py" \
  --path pip-linux --stage candidate --run "$RUN_ID" --revision "$REVISION" \
  --test 'tests/test_store.py::test_write' --test 'tests/test_store.py::test_read' \
  --output "$OUT/pip-linux-candidate.json"
```

Repeat with `working` and the same tests. For `broken`, **omit every --test**
so the known-bad pair only runs the small generated probe. Every call runs
three new two-worker probes. The working and candidate jobs also run the
selected tests twice. The default timeout is 120 seconds per subprocess.
Use `--timeout` for 1–3600 seconds. The collector records failures in the
capture. A successful write alone does not mean the conditions passed.

Evaluate the collected files in the tools environment. Supply trusted expected
identifiers from the workflow rather than extracting them from an incoming file.

```sh
stratum workarounds policy.json "$OUT"/*.json --run "$RUN_ID" --revision "$REVISION" \
  --format markdown --require-ready
```

## CI integration and limits

[workflow.yml](workflow.yml) is a manual six-job example for this repository.
Copy it to `.github/workflows/` to run the fixture. For another project,
reuse its own installers, lockfiles, runners and test lists. The example
provisions uv and pip environments only. Include Conda separately if it
is a supported path. A missing capture holds the comparison even when other
jobs were green. Run the whole matrix together on retry because the attempt
ID changes.

The policy compares exact three-component final versions. Across the first
two stages only pytest changes. Between broken and candidate only xdist changes.
The recorder checks installed and imported versions in the pytest controller.
Each probe starts in a temporary directory with third-party plugin auto-loading
disabled except for xdist. It tracks four grouped tests plus four independent
ones. Both workers must be active. Every marked member must run exactly once.
Worker identity comes from test reports rather than node ID suffixes.
The [grouping guarantee](https://pytest-xdist.readthedocs.io/en/latest/distribution.html)
applies to the combined group name when a test carries multiple markers.

Consumer tests run with their normal project configuration and plugins under
`-n 2 --dist=loadgroup`. A test run with skipped, missing, duplicate, additional,
unstable or failing results holds the decision. A matching fingerprint checks
installed Python distribution names and versions other than the two under test.
It cannot distinguish compiled builds, drivers or external services.
Run IDs, revision and installer names are provided by the operator. The CLI
validates consistency, not authenticity. Captures include node IDs, which may
contain private parameters. Keep them private unless reviewed for publication.

Never run a downloaded policy or capture as code. Only start the collector
on a trusted checkout in a disposable environment without credentials. It
executes real tests and plugins. The separate report command reads JSON only.
A positive result means the exact pair warrants review on the declared paths.
It cannot certify every later version, another platform or a full release.

## Test the viewer

With the optional Python Playwright package and browser binaries installed, run
`python benchmarks/workarounds/browser_check.py chromium firefox webkit`.
The check opens the page offline at six widths, replays the scenarios, imports a downloaded
report, rejects an invalid file and checks that no HTTP requests were made.

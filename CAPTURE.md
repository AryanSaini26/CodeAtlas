# Compare two test selections on a patch

Run this on trusted Python changes only. The command executes tests, fixtures and repository configuration with the privileges of the caller. Use an isolated CI runner with no credentials, no deployment access and no sensitive files. Install Stratum, coverage.py 7, pytest and the project’s test dependencies in that environment. Fetch both revisions and run from the Git root.

```sh
stratum capture-patch --base HEAD^ --source src/codeatlas \
  --early tests/test_capture_patch.py --reference tests/test_capture_patch.py \
  --reference tests/test_patch_audit.py --out /tmp/patch-example
```

For a first run, append `--check` to this command. It resolves both revisions, checks installed pytest and coverage versions, and verifies both sets of paths against the committed archive before running any tests. It leaves the output directory uncreated. Check the displayed HEAD against the intended commit, then remove `--check` to capture. This check does not collect node IDs, import project dependencies or verify that tests will pass. An uncommitted test file will be absent from HEAD.

For your project replace the source and test paths. Repeat either selection flag for additional paths or pytest node IDs. Use a new output directory. Add `--fail-on-gap` to exit 1 for missing evidence or gaps in the reference selection. Advisory mode prints the same report on success. Standard error and a nonzero status indicate a failed or incomplete capture. Only a completed pair produces `capture.json`. Inspect the logs before retrying into a new directory.

## In a GitHub Actions step

```sh
set -eu
out="$RUNNER_TEMP/audit-$GITHUB_RUN_ATTEMPT"
code=0
stratum capture-patch --base HEAD^ --source src \
  --early tests/test_core.py --reference tests --out "$out" --fail-on-gap || code=$?
if [ -f "$out/capture.json" ]; then
  cat "$out/summary.md" >> "$GITHUB_STEP_SUMMARY"
fi
exit "$code"
```

Use the actual reviewed base commit when HEAD is a merge. Keep your ordinary full CI running. This step covers one process per selection. It disables plugin autoload and clears pytest addopts, including project coverage gates. Test dependencies that require extra plugins or generated files may need the manual `patch-audit` path. The snapshot omits uncommitted changes and requires plain Git files without symlinks. Files excluded from execution can be absent from the measurement. Missing evidence stays visible.

## Inspect the evidence

1. Check head, base, tree, interpreter, coverage configuration digest, tool versions, selectors, worker count and outcome counts in `capture.json`.
2. Inspect `early.tests.json` and `full.tests.json` for test IDs, including skips. Check each run's log. Test names and logs may include local data. Keep them private unless reviewed.
3. Use `summary.md` in the review. Inspect branches and exclusions in `patch.json`. A green coverage result says nothing about the assertions, runtime savings or future detection rate.
4. Run `stratum patch-audit --base HEAD^ --head HEAD --early-json /tmp/patch-example/early.json --full-json /tmp/patch-example/full.json` to regenerate the comparison.

Each selection runs in an independent Git archive at the same pinned HEAD. Python bytes are checked against Git before the tests and compared again afterward. The manifest binds the reports and test inventories by digest. It is a local record, not a signed attestation. It cannot prove where dependencies came from, that a test has no side effects or that the reference selection is exhaustive.

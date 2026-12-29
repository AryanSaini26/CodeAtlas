# Which copy did pytest run?

[Open the local report viewer](https://aryansaini.dev/stratum/origin/) or serve
`docs/origin/` on localhost. Two tests pass with the checkout on the import path.
Remove it and the same tests pass against the wheel. The Python definitions have
identical source bytes in both runs. Only the second run exercises the installed copy.

## Reproduce the three captures

From the repository root in a fresh virtual environment with Python 3.11 or newer, run

```sh
python -m pip install . pytest hatchling uv
python examples/origin/record.py recordings
stratum origin recordings/checkout.json
stratum origin recordings/isolated.json --strict --handoff bridge.json
stratum origin recordings/unseen.json --json
```

The script builds a small Rankkit wheel, installs it offline in a temporary directory,
then varies the import path and the requested definitions. The third run asks for
symbols the tests never call. All six test invocations pass. The three reports show
two mismatches, two matches and two unknowns respectively. Each invocation of the
script needs a fresh destination. Process IDs in these reports are random aliases.

Choose **Open report** to inspect one of the three JSON files. To reproduce the
bundled examples, copy the generated `sample.js` into `docs/origin/`. Keep private
reports out of that directory. The optional [CodeTrials handoff](https://aryansaini.dev/codetrials/trace/)
uses `bridge.json`. It carries a release alias, attempt number, origin verdict and
counts only. Keep test outcomes separate. A matched origin can still fail a test.

## Does a passing child use the intended file?

In a trusted local environment with Stratum installed, try

```sh
python examples/origin/children.py child-runs
stratum children child-runs/plan.json child-runs/correct.json child-runs/shadowed.json
stratum children child-runs/plan.json child-runs/correct.json --json --strict
```

Both Python processes return 42. The first uses the expected source. The second uses byte-identical code at a different location. The final command omits the second receipt on purpose. It returns 1 because a passing child cannot cover a missing sibling.

For your own workflow, keep the plan local. The parent should write a unique parent test and attempt alias, a separate check ID per process, the module and qualified symbol names, an expected source path relative to the plan, and a SHA-256 file digest from the **intended revision**. See [the example](children.py) for the format. Give each trusted child its own output path and wrap its task.

```python
from pathlib import Path
from codeatlas.child_origin import observe_child

with observe_child(Path("plan.json"), "retrieval", Path("retrieval.json")):
    verify_ranking()
```

The child records the chosen call on its current thread. It compares the observed code object to definitions compiled from the expected file at call time. Different roots or a verified file with the wrong digest cause a mismatch. Missing calls, stale bytecode, conflicting observations, an existing profiler, or more than 64 calls remain unknown. Native functions, work on a different thread and other processes are outside the probe. Use a separate check ID for an intentionally different source location. The context outcome describes the wrapped task, so preserve the child’s exit code and parent test outcome independently.

Only the expected source is read. Receipts omit paths, source text and call arguments. They contain local identity digests and a random process alias. Treat receipts as trusted test output. The parent checks that their plan and labels agree and rejects duplicates. It never launches code from an imported report. Use `--strict` to require both matching source and successful execution for every planned child.

## Check your own job

Install Stratum from this checkout into the same environment as pytest. Save a local
`policy.json` like the following and adjust the paths, aliases, exact pytest node ID,
module and qualified function or method name for the job.

```json
{
  "release": "v2",
  "job": "cpu",
  "image": "python312",
  "attempt": 1,
  "checkout": ".",
  "wheel": "dist/rankkit-2.0-py3-none-any.whl",
  "checks": [
    {
      "id": "scale",
      "node": "test_score.py::test_scale",
      "module": "rankkit.score",
      "symbol": "Scale.apply",
      "mode": "wheel"
    }
  ]
}
```

```sh
python -m pytest -p codeatlas.origin_pytest --stratum-origin policy.json --origin-out run.json
stratum origin run.json --strict
```

Retain the original pytest exit status in CI. The plugin records observations
independently of that status. The second command exits 1 unless every requested
check passed and every origin matched. Files are limited to 4 MiB. Output files
must be new. Resolve roots relative to the policy file. An optional `install` path
overrides the interpreter's pure Python package directory.

| Mode | Evidence for a match |
| --- | --- |
| `wheel` | Python code in the install root with the same file digest as the corresponding member of the specified wheel |
| `installed` | Python code in the install root |
| `source` or `editable` | Python code in the checkout. Editable installation metadata remains unchecked. |

Each match requires a Python call whose code object agrees with a definition compiled
from the module's current source file. Different roots for the same target in one
test count as a mismatch. An absent call, a conflicting profiler or an unverifiable
definition can leave the origin unknown. The recorder observes the serial pytest
call phase on the invoking thread. Setup, teardown, child processes, background
threads and native kernels are outside its scope. Disable xdist and record retries
as separate attempts. Repeated phases in one run are incomplete.

Only run the plugin on trusted code in a trusted environment. The tests can modify
their interpreter, files or reports. Reports are unsigned and carry user-selected
aliases, module and symbol names, line numbers and SHA-256 digests. Review those
fields before sharing. Keep node IDs, paths and command arguments in the private job.

## Did a runner disappear?

```sh
stratum runners examples/origin/jobs.json --base examples/origin/previous.json \
  --observed recordings/isolated.json --out plan.json
```

The two CPU checks have recorded calls. The fictional attention check loses its
last eligible job when the GPU image changes. The example never runs on a GPU.
Open `plan.json` in the viewer to inspect the reasons for each job.

Supply the actual selected case IDs, known capabilities, image identifiers,
attempt numbers, cost units and trust decisions from your CI configuration.
Use stable case IDs across revisions. Set `dynamic` on cases that depend on
runtime selection. Unknown requirements stay unresolved. Suggestions pick the
lowest-cost eligible trusted job per check with no observation, without scheduling it.

Pass one `--observed` per job. The release, job, image, attempt, check, module,
symbol and mode must agree with the current inventory. To pin an exact artifact,
set the inventory's optional `wheel` to its lowercase SHA-256 digest. Use
`--strict` to require confirmed evidence for every case. A confirmed case needs
a matching pass on an eligible trusted job without conflicting evidence.
Inventory data and the browser's interactive runner example describe expected
eligibility. Neither inspects a live CI service.

## Exercise the viewer locally

With Playwright installed, run `python -m playwright install chromium` or set
`CHROMIUM_PATH` to a local executable. Run `python examples/origin/check_viewer.py`
to exercise the examples, plan editor, imports, malformed files and downloads
at four viewport sizes. The browser test serves only the viewer on a temporary
loopback port.

# Can I lift a dependency cap?

A passing test after a bulk upgrade leaves two questions. Which release broke the old
consumer? Did changing the consumer alone fix it? Each row below holds every other
installed distribution constant. Each cell was exercised in three fresh Python processes
on Linux x86-64 and CPython 3.12.16, using one virtual environment per cell.

| Consumer / dependency | Working | Broken | Candidate | Observed failure |
| --- | --- | --- | --- | --- |
| Starlette / HTTPX | 0.36.3 / 0.27.2 | 0.36.3 / 0.28.0 | 0.37.2 / 0.28.0 | TestClient passes the removed app argument |
| Flask / Werkzeug | 2.2.2 / 2.3.8 | 2.2.2 / 3.0.0 | 2.3.3 / 3.0.0 | Import of url_quote fails |
| Typer / Click | 0.15.3 / 8.1.8 | 0.15.3 / 8.2.0 | 0.16.0 / 8.2.0 | Positional argument help fails in make_metavar |
| requests-toolbelt / urllib3 | 0.10.1 / 1.26.20 | 0.10.1 / 2.0.7 | 1.0.0 / 2.0.7 | Import of appengine fails |

## Review the saved observations

From the repository root with this checkout installed, run the following commands.

```sh
stratum release-pairs benchmarks/release_pairs/*.json
stratum release-pairs benchmarks/release_pairs/*.json --json --require-verified
```

The CLI reads local data. It never executes commands in a supplied record. A hold
returns exit code 1 with the flag. Check every declared path for the same probe digest,
an unchanged platform, and an unchanged set of unrelated package versions. Missing
observations, inconsistent symptoms, and a control that unexpectedly passes block a
positive result. The CLI compares the recorded package labels literally. Keep them
canonical and obtain them from the installed metadata.

## Repeat all 36 observations

Review the pins in [specifications](specifications) first. They intentionally include old
versions. Use a disposable Linux machine with Python 3.12 and uv, without credentials or
private data. The first command downloads wheels and refuses to reuse a directory. The
second runs only the fixed probes using those interpreters, verifies package metadata,
and rewrites the four records. The probes use in-process requests and fixture strings.

```sh
d="$(mktemp -d)"
bash benchmarks/release_pairs/install.sh "$d/envs"
python3 benchmarks/release_pairs/capture.py "$d/envs"
git diff -- benchmarks/release_pairs
stratum release-pairs benchmarks/release_pairs/*.json --require-verified
```

These are historical interaction tests. They cover the exact operations in [probe.py](probe.py)
on one platform. A verified record says nothing about the rest of a repository, an
untested environment or the provenance of a third-party JSON file. Run the repository's
own suite and review its full support matrix before changing a bound. For a failure that
ordinary assertions miss, see [worker placement under pytest-xdist](../workarounds).

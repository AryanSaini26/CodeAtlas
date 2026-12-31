# When do calls help?

A test name often points straight to a source file. Calls inside it can either sharpen that hint or lead into a helper. Compare both on your project with Git and Python 3.11+ from a source checkout. No test collection or repository imports are required.

```sh
python3 -IS tools/cochange.py /path/to/project --count 100 > report.json
stratum investigate --no-test-calls 'tests/test_api.py::test_total'
```

Open the counts and ranks in the [comparison viewer](https://aryansaini.dev/validation/#stratum). Reports omit paths, hashes, names, source and test bodies. They still reveal sample sizes and per-case ranks.

## Method

For each of the last 300 first-parent commits, compare it to its first parent, including merges. Require a modified existing package file and a modified existing test function. Take the first changed test by sorted path and qualified name. Both searches use the same selector and the parent's source and test body. The only switch is whether to extract call names. Score the first modified package path in the five results. A null rank is a miss. Changes to comments alone do not change the test AST.

The later diff selects the test and supplies the label. This measures co-change, not pre-fix issue retrieval, failing tests, bug causality or time saved. More active projects get more weight. The 1,299 other commits are counted by reason in [the data](cochange.json). These are runs by the project author on upstream histories, without endorsement from those maintainers.

| Project | Eligible | First hit with selector | First hit with calls |
| --- | ---: | ---: | ---: |
| Click | 56 | 26 | 34 |
| Jinja | 29 | 14 | 9 |
| Werkzeug | 81 | 38 | 54 |
| attrs | 19 | 8 | 10 |
| pluggy | 16 | 10 | 12 |

Run from the Stratum root with a local upstream clone that contains the pinned revision and 300 parents. Repeat for each key in the data file. Python 3.12 was used for the recording.

```sh
python3 -IS tools/cochange.py ../click --count 300 --head $(python3 -c 'import json;print(json.load(open("benchmarks/workspace/cochange.json"))["click"]["commit"])')
```

## If you have time to open two files

Try `stratum investigate --keep-test-lead 'tests/test_api.py::test_total'`. When the first results differ, this keeps the call-based result first and reserves the second position for the top file from the test name alone. The remaining files stay in order without duplicates. The option also works with `--fixed-by`. A one-file limit stays unchanged and a small output budget may truncate the list.

I repeated the five histories above, added packaging, Babel and Rich, then tested the same strategy on four further repositories. The original selector and call ranks matched previous recordings on the first eight. Each study scans 300 first-parent changes per repository. [All ranks and upstream revisions](paired.json) · [Every top-two gain and loss for Jinja and the four new repositories](paired-cases.json).

| Repositories | Eligible | Name first | Calls first | Calls top two | Both leads top two | Gained | Lost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Eight earlier histories | 363 | 170 | 226 | 269 | 272 | 16 | 13 |
| Flask, HTTPX, Requests, urllib3 | 120 | 49 | 53 | 76 | 74 | 9 | 11 |
| All twelve | 483 | 219 | 279 | 345 | 346 | 25 | 24 |

The second slot recovered five hits and displaced two on Flask. On urllib3 it recovered one and displaced seven. I left the alternative opt-in. The later diff supplies both the target and the test to search for. This cannot establish that these tests actually failed. Neither sample is an independent human evaluation.

Run from a checkout with a local clone containing the requested revision and at least 300 first parents. Substitute the project key and path to try a different recorded history. Compare the resulting `ranks` and `skipped` with that key in `paired.json`.

```sh
ref=$(python3 -c 'import json;print(json.load(open("benchmarks/workspace/paired.json"))["flask"]["commit"])')
python3 -IS tools/cochange.py ../flask --head "$ref" --count 300 --paired > report.json
```

To inspect a **public** history locally, add `--public`. That includes commit IDs, test names and target paths. Omit that flag for private code. The default report contains only ranks and exclusion counts. [Open it in the viewer](https://aryansaini.dev/validation/#stratum) or [report a rerun](https://github.com/AryanSaini26/CodeAtlas/issues/new?template=reproduction.md) with counts, version and any public evidence. Please keep private repositories, selectors and failure messages out of the report.

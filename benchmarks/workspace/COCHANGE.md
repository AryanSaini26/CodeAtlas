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

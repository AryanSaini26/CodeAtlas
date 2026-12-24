# When is it worth following a different lead?

Opening the last matching Python path is a good shortcut. On **156** reports where it resolved to package code, it put a file from the reference change first **115** times. Stratum did so **120** times. Both hit on 103. Stratum alone hit on 17, the shortcut alone on 12, and neither on 24. A net gain of five on this subset leaves substantial uncertainty. The CLI preserves the shortcut and calls out disagreements.

[Per-report ranks](paths.csv) · [Runner](paths.py) · [Check all denominators](check_paths.py)

| First reference file within | First file | Three files | Five files | Ten files |
| --- | ---: | ---: | ---: | ---: |
| Last matching paths, 156 resolved reports | 115 | 135 | 138 | 138 |
| Stratum, same 156 | 120 | 138 | 146 | 151 |
| Literal ripgrep, all 680 | 191 | 266 | 297 | 330 |
| Weighted BM25, all 680 | 319 | 466 | 527 | 578 |
| Stratum, all 680 | 367 | 507 | 550 | 602 |

A bare path anywhere in the report counts, including examples and prose. Of 205 reports with a path, 49 had no eligible local match. On the 475 reports without a path, Stratum placed a changed file first on 226 versus 223 for BM25. This explains why a broad search claim would be misleading.

## Reproduce

Follow the [mirror preparation steps](EQUAL_BUDGET.md#rebuild), install ripgrep (tested with 15.2.0), then run from the repository root.

```sh
PYTHONPATH=src:tools python benchmarks/workspace/paths.py queries.json mirrors 4 replay.csv
diff -u benchmarks/workspace/paths.csv replay.csv
python benchmarks/workspace/check_paths.py
```

All methods use the same pre-fix Python package sources. The path shortcut checks matching suffixes in reverse mention order, keeping unique paths. The ripgrep baseline uses a single weighted report term, case-sensitive whole-word search and matching line counts, then alphabetical ties. It represents one automated query. An experienced reader can reformulate and search again. The previous [excerpt comparison](CONTEXT.md) uses a different ripgrep query strategy.

These are 500 Verified and 180 disjoint Lite cases seen during development. The scorer reads gold files only after retrieval. A changed file can be incidental. This benchmark cannot establish correctness of individual lines, test suggestions, repair success, developer time or superiority to an agent. For one real example, compare [the Django change](https://github.com/django/django/pull/13297/files) with the report at base commit `8954f255bbf5f4ee997fd6de62cb50fc9b5dd697`. The last path is in SQLite, while the leading file is in generic views.

## What does the actual 8 KiB packet deliver?

[Shipped packet outcomes](packets.csv) · [Packet runner](packets.py) · [Validation](check_packets.py)

The installed command normalizes Windows path separators. That changes 12 reports from no local path to a resolved path and changes the first-hit outcome on five cases (four gains and one loss). Keep this separate from the frozen comparison above, which passes the original text to all methods.

- 370 of 680 first hits. 550 of 680 within five. The exact JSON packet kept every lead on these cases. The largest packet was 8,191 bytes.
- 168 reports had a resolvable path. Opening the last such path hit on 123. The command's first lead hit on 129. The suggestions disagreed **42** times. The ranker alone hit on 19, the last path alone on 13, both on two different changed files on 2, and neither on 8.
- 224 of 530 scorable reports showed a changed line. Reserving space for metadata changed the windows relative to the standalone 227. Six gained and nine lost a line hit.
- 227 packets contained a test hint and 364 contained a possible caller. These are availability counts. We have no human relevance labels for these hints.

Use the [context replay inputs](CONTEXT.md) with old-line patches. The evaluator checks every emitted excerpt against the parent source before matching changed lines. It never imports that source.

```sh
PYTHONPATH=src:tools python benchmarks/workspace/packets.py queries-patches.json mirrors 4 packets.csv
diff -u benchmarks/workspace/packets.csv packets.csv
python benchmarks/workspace/check_packets.py
```

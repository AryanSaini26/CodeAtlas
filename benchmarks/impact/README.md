# What did the first batch miss?

The [original replay](../early_batch/README.md) exposed two blind spots. Deleting a Python import broke doctests that never executed the import line under a test context. A spacing change reached eleven Click tests with identical coverage of the edited line. The greedy planner chose a passing test and stopped.

The optional [impact ranking](../../docs/cli.md#follow-imports-and-diversify-overlapping-tests) keeps the entire greedy prefix, then spends unused slots on inferred import consumers and additional source context. An earlier prototype used context to break ties within the greedy prefix and displaced a useful test. The shipped rule protects the existing prefix at every budget. The planner never reads head failures to make a selection.

**At the original cap of three extra tests per change, impact detected a failure in all six cases. It still missed four failing IDs and cost more to run.** These six changes informed development. The separate packaging experiment checks a different project and one deliberately narrow class of edits.

## Same six changes, one additional strategy

The replay retains the [original cases and harness](../early_batch/replay.py). Each strategy led one of five rotating rounds. A detection is a failing pytest ID at the reviewed head after excluding any failure already present at the base. One unrelated more-itertools doctest failed at both endpoints. The following counts concern new failures only.

| Case | Full | Changed files | Individual | Greedy | Impact |
| --- | ---: | ---: | ---: | ---: | ---: |
| Click, historical | 1 | 1 | 1 | 1 | 1 |
| Humanize, historical | 23 | 23 | 23 | 23 | 23 |
| more-itertools, historical | 5 | 0 | 0 | 0 | 3 |
| Click, seeded | 3 | 0 | 0 | 0 | 1 |
| Humanize, seeded | 2 | 0 | 2 | 2 | 2 |
| more-itertools, seeded | 2 | 0 | 2 | 2 | 2 |
| **Failing IDs detected** | **36** | **24** | **28** | **28** | **32** |
| **Total tests requested** | **2,275** | **314** | **323** | **319** | **326** |

Twenty-three Humanize parameterizations describe one timezone symptom. The historical changes contribute 24 failures on new IDs and five doctest failures in an edited source file. The seven stable failures on unchanged test files all come from seeds. Impact selected five of those seven. A new failing ID by itself says little about whether production behavior regressed.

### Latency and cost

All values below are milliseconds. Each case shows the median time to the first new failure, including planning, pytest startup and collection. A dash means an empty batch. A miss means the batch ran without exposing a new failure. The totals sum each case's median through process exit.

| Case | Normal | Changed files | Individual | Greedy | Impact |
| --- | ---: | ---: | ---: | ---: | ---: |
| Click, historical | 535 | 311 | 394 | 647 | 334 |
| Humanize, historical | 1,900 | 1,680 | 1,586 | 1,652 | 1,657 |
| more-itertools, historical | 1,154 | — | — | — | 1,167 |
| Click, seeded | 959 | — | Miss | Miss | 909 |
| Humanize, seeded | 1,066 | — | 749 | 478 | 673 |
| more-itertools, seeded | 1,475 | Miss | 1,390 | 1,300 | 1,690 |
| Planning total | 0 | 133 | 553 | 555 | 1,127 |
| Elapsed total including planning | 14,904 | 4,135 | 6,913 | 6,447 | 8,528 |

At the one-second cutoff, normal, changed, individual, greedy and impact found 19, 5, 16, 16 and 19 of 180 failure opportunities across five rounds. At two seconds the counts were 93, 64, 93, 63 and 97. These are retrospective cutoffs on complete runs. The [timings](results.json) were recorded on a shared Linux host while other jobs were active. Even identical requests for the Humanize historical case gave different results near a deadline. There is no reliable speedup claim.

Across all six base runs, collecting labelled coverage and exporting JSON took 26.76 seconds versus 13.60 seconds for ordinary pytest. This includes repeated collection for shared parent revisions. Reuse compatible artifacts when available. Every early batch still incurs cost in addition to the independent complete suite.

### What changes when the cap moves?

Each cell gives additional tests requested beyond the changed files, then how many of the 36 new failing IDs were included. [The sensitivity check](sensitivity.py) compares requests against complete-suite outcomes. The primary cap is three. The other caps are post-hoc checks on these same six cases.

| Extra slots per change | Greedy | Individual | Impact |
| --- | ---: | ---: | ---: |
| 1 | 3 → 26 | 3 → 26 | 4 → 27 |
| 3 | 5 → 28 | 9 → 28 | 12 → 32 |
| 5 | 5 → 28 | 14 → 28 | 18 → 36 |
| 10 | 5 → 28 | 24 → 30 | 18 → 36 |

At three, [CodeTrials](https://github.com/AryanSaini26/CodeTrials) verified two attempts per nonempty batch, giving [12 complete base jobs and 24 reviewed jobs](verification.json). At five, it verified [24 additional reviewed jobs](verification-5.json) against those same 12 base jobs. That wider batch actually ran 332 selected IDs and exposed all 36 newly failing IDs. It still omitted the pre-existing failure. This is a retrospective result on known cases. Keep the full suite.

## Held-out project, seeded import changes

After freezing the rule, I tested [packaging 24.1](https://github.com/pypa/packaging/commit/85442b8032cb7bae72866dfd7782234a98dd2fb7). The experiment renames every explicit top-level import in `specifiers.py`, `requirements.py` and `markers.py` in isolation, excluding `typing` and `__future__`. The same three matching test files supply **8,310 tests**. The complete subset was green on the parent and ran twice per mutation. Every nonempty shortlist for a collected case also ran against that mutation.

| Outcome | Mutations | Treatment |
| --- | ---: | --- |
| Repeatable failing tests | 18 | Compare the first batch against both full subset runs |
| No observed test failure | 3 | Retain all three, including any unnecessary selections |
| Collection error | 4 | Report separately because a per-test comparison was impossible |

| Strategy on the 18 failing runs | Mutations detected | Selected IDs | Failing selected IDs |
| --- | ---: | ---: | ---: |
| Direct greedy coverage | 0 | 0 | 0 |
| Widest coverage in the affected module | 14 | 54 | 42 |
| Impact | 18 | 46 | 45 |

The widest baseline picks up to three unchanged tests by how many different lines each executed anywhere in the edited module. It missed `requirements.ParserSyntaxError` and three bindings in markers, `Value`, `ParserSyntaxError` and `canonicalize_name`. On the three unaffected mutations it selected nine passing tests. Both other strategies abstained. Renaming `specifiers.abc`, `specifiers.re`, `specifiers.Version` or `markers.operator` broke collection. Keep these failures visible when interpreting the denominator.

These are [25 deliberately seeded alias changes](mutations.json) in a single project. They favor the specific capability under test. A detected mutation means at least one selected test failed. Many other failing IDs can remain unselected. This does not measure general defect recall or predict savings on a production CI workload.

## Reproduce

From the Stratum checkout, run `python -m benchmarks.impact.summary` to cross-check the published counts against timing records and confirm both comparisons reference the same base results. Digests identify the detailed local job results. Reproduce the runs to obtain fresh receipts and full traces.

For a full replay, use an isolated Linux environment with Python 3.12 and trusted copies of the pinned histories. The scripts execute test code. Follow [the original setup](../early_batch/README.md#reproduce-the-measurements) through cloning the three projects and CodeTrials, then run these commands. Use a fresh output directory for each experiment.

```sh
git -C "$lab/CodeTrials" checkout --detach b14aa727b480cbb667bd62983f754d6778153eeb
git clone --no-checkout https://github.com/pypa/packaging.git "$lab/packaging"
python -m pip install pretend==1.0.9
python -m benchmarks.impact.replay "$lab/projects" "$lab/study"
python -m benchmarks.impact.sensitivity "$lab/study"
python -m benchmarks.impact.pairs base "$lab/projects" "$lab/pairs" "$lab/CodeTrials"
python -m benchmarks.impact.pairs head "$lab/study" "$lab/pairs" "$lab/CodeTrials"
python -m benchmarks.impact.pairs head "$lab/study" "$lab/pairs" "$lab/CodeTrials" --limit 5
python -m benchmarks.impact.holdout "$lab/packaging" "$lab/holdout" --workers 4
mkdir "$lab/results"
cp "$lab/study/results.json" "$lab/holdout/mutations.json" "$lab/pairs"/verification*.json "$lab/results"
python -m benchmarks.impact.summary "$lab/results"
```

The primary job replay reused the earlier run's SHA-labelled parent reports. The new five-round replay and the wider verification used fresh exports. Both reproduced the same primary requests. The packaging experiment exports coverage one module at a time to stay inside the planner's 128 MiB report limit. All times exclude installation, checkout and CI queueing.

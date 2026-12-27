# Does an early pytest batch find failures sooner?

**Start with changed tests and keep the full suite.** On six selected changes, each coverage ranking found 28 of 36 new failing test IDs. Changed tests alone found 24. All four additional detections came from deliberate regressions. On the three historical commits, the rankings added zero detections. The sample gives no persuasive reason to prefer greedy ranking over independent line counts.

## Time to first new failure

The numbers are medians in milliseconds over four runs, including planning. **Miss** means the early tests ran and found no new failure. **Empty** means the planner had no eligible test to request. Both count as zero detections. A bold time is the smallest observed median for that case. Small differences can reflect shared-host noise.

| Case | New failing IDs | Normal order | Changed only | Individual | Greedy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Click • historical | 1 | 563.5 | **304.8** | 394.4 | 327.8 |
| Humanize • historical | 23 | 1,684.7 | 1,313.2 | **1,265.7** | 1,302.4 |
| more-itertools • historical | 5 | **603.6** | Empty | Empty | Empty |
| Click • seeded | 3 | **609.0** | Empty | Miss | Miss |
| Humanize • seeded | 2 | 445.4 | Empty | 247.3 | **232.8** |
| more-itertools • seeded | 2 | 498.6 | Miss | **401.5** | 433.1 |

The simplest early strategy won once. Ordinary pytest was the only method to catch two changes. Individual won twice and greedy once. The historical Humanize case is a reminder about timing noise. All three early methods requested the same 311 tests there.

## Equal budgets and cost

The first three columns count one run per change. The deadline columns count all four repeats, giving 144 opportunities to see a newly failing ID. For cost, sum each change's median time through process exit, including planning. Each early strategy adds work to a required full run.

| Method | Tests requested | Cases detected | New failures found | At 1 second | At 2 seconds | Planning | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Normal | 2,275 | 6/6 | 36/36 | 49/144 | 96/144 | 0 ms | 9.34 s |
| Changed | 314 | 2/6 | 24/36 | 4/144 | 85/144 | 71 ms | 2.92 s |
| Individual | 323 | 4/6 | 28/36 | 20/144 | 106/144 | 312 ms | 4.33 s |
| Greedy | 319 | 4/6 | 28/36 | 20/144 | 97/144 | 287 ms | 4.11 s |

The entire two-second gap between individual and greedy comes from timing on that same Humanize test file. Both selected the same failing IDs across the study. The greedy batch requested four fewer tests. There is no demonstrated CI speedup here.

Across six parent runs, ordinary pytest took **7.92 s**. Recording per-test coverage and exporting JSON took **15.14 s**, an extra **7.22 s**. These totals intentionally include repeated collection when two cases share a parent. Cache compatible artifacts by commit and test configuration if you already produce them. Running both the greedy batch and full suite sequentially would cost about **13.45 s** using these medians, before recording coverage or verifying receipts.

The separate two-attempt CodeTrials replay verified **22 of 22 jobs** in **34.62 s**. That clock includes fresh collection, job planning, serial execution and receipt verification, starting from the existing manifests. It is a separate experiment with different execution overhead. Do not add it to the direct pytest times.

## Which failures counted?

I searched public Python project histories for commits that mentioned failing tests, fixes and reproductions. I kept three existing failing commits that ran here with a direct parent comparison and added one deliberate regression scenario per project. This is a small convenience sample. Earlier exploratory runs guided the selection, so it cannot estimate how often a random pull request fails. Candidate changes that passed, such as Click `6ca1f700`, and incompatible old test environments such as boltons `05563d7` are outside the measured set.

| Historical change | What the independent suite found |
| --- | --- |
| [Click formatting](https://github.com/pallets/click/commit/4336a5d3eaf5500a6f3041b30c7887361dea5737) | A new long-option wrapping test failed. Its edited file alone caught it. |
| [Humanize time zones](https://github.com/python-humanize/humanize/commit/f425205cee88d6d77021f78a92619d3f4909c8b6) | All 23 new parameter cases exposed the same time-zone symptom. They dominate the ID totals. The only changed file was the test file. |
| [more-itertools imports](https://github.com/more-itertools/more-itertools/commit/20c41eae5e58e5a92edd3756c42a705a42294c19) | Five doctests failed after imports were removed. No edited test file or eligible run context produced an early batch. An unrelated `IterOnlyRange` doctest already failed on the parent. Its failure stays in the job evidence and is excluded from all new-failure counts and timings. |

The other three cases use the same parent revisions. [The exact substitutions](replay.py) change Click's help spacing, break two Humanize byte labels and change how more-itertools handles an empty input and the last element. The last case includes an added test that passes. The Click change is a useful counterexample. Both rankings picked tests that had exercised the edited line. None failed, while three other tests in the suite did. The two remaining seeds account for **all four** new failing IDs gained over changed tests alone.

## How the comparison works

- Each case starts from a fresh local clone. Run the parent once normally, then with per-test pytest-cov contexts labelled with its full Git commit. Export coverage.py JSON before checking out or creating the evaluated change.
- Run four strategies once per round for four rounds with a rotating start order. Normal executes the entire suite in its ordinary order. Changed requests only added or edited pytest files. Individual adds up to three unchanged test IDs sorted by their own distinct old-line counts. Greedy adds up to three that each reach an additional old line. Both rank from the parent report alone and break ties lexically.
- A monotonic clock starts before calling the in-process planning API. It includes Git operations, report parsing where applicable, new pytest process startup, collection and execution through each failure report. It excludes importing the Stratum CLI, dependency installation, clone time and CI queueing. The full suite starts immediately with no planning. Every nonempty run goes to completion. Retrospective cutoffs give each method the same wall-clock budget. Empty requests score zero.
- Compare the exact failing node IDs against the independent full runs. Require the same new failure sets on all repetitions and the same order as the requested IDs after expanding files in full collection order. A failed assertion stops the replay. Run with ordinary Python, without optimization.
- The separate [CodeTrials check](verify.py) independently collects the reviewed commit and runs two attempts of every nonempty greedy and full job. It compares the order and failures against the direct runs and records misses by ID. For the empty batch there are only two full jobs. A verified job can still contain failed tests. The reports correctly return `not_clean` on all six cases.

## Reproduce the measurements

Use Linux and Python 3.12 in a fresh environment. The replay runs public test code, so inspect the pinned revisions first and use an isolated machine. Start in the Stratum source tree. The following example uses local copies of the three project histories and the exact [CodeTrials revision](https://github.com/AryanSaini26/CodeTrials/commit/99a88b61a90d00b363953c3b73fcf08c0c9b32a0) used here.

```sh
lab=$(mktemp -d)
python3.12 -m venv "$lab/venv"
. "$lab/venv/bin/activate"
python -m pip install -e . pytest==8.4.2 pytest-cov==7.1.0 coverage==7.18.1 \
  humanize==4.10.0 freezegun==1.5.5 python-dateutil==4.0.0 pydantic==2.14.4
mkdir "$lab/projects"
git clone --no-checkout https://github.com/pallets/click.git "$lab/projects/click"
git clone --no-checkout https://github.com/python-humanize/humanize.git "$lab/projects/humanize"
git clone --no-checkout https://github.com/more-itertools/more-itertools.git "$lab/projects/more-itertools"
git clone https://github.com/AryanSaini26/CodeTrials.git "$lab/CodeTrials"
git -C "$lab/CodeTrials" fetch origin refs/pull/30/head
git -C "$lab/CodeTrials" checkout --detach 99a88b61a90d00b363953c3b73fcf08c0c9b32a0
python benchmarks/early_batch/replay.py "$lab/projects" "$lab/run"
python benchmarks/early_batch/verify.py "$lab/run" "$lab/CodeTrials"
python benchmarks/early_batch/summarize.py "$lab/run"
```

The installed Humanize distribution supplies metadata required by this historical source tree. The actual checkout's `src` directory comes first on the pytest import path. The Click tests need `-p no:warnings` to see a legacy warning in captured CLI output. The historical more-itertools case includes package and test doctests with `--doctest-modules more_itertools tests`. The seed uses the standard pytest suite. Automatic pytest plugin loading is disabled. The exact environment used CPython 3.12.16 on a shared Linux host.

The [raw timings and selectors](results.json) and [verification summary](verified.json) include full commit IDs. The summary preserves result digests and comparisons. Full job receipts, local test logs and each coverage report remain in the generated run directory. To recalculate the tables using the checked-in data, run `python benchmarks/early_batch/summarize.py benchmarks/early_batch`.

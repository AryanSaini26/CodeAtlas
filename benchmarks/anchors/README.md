# Which test deserves the first slot?

[A browser replay for every edit](https://aryansaini26.github.io/CodeAtlas/try/tests.html) · [Paired data](../../docs/try/insertions.json) · [Planner](../../src/codeatlas/selection_anchors.py) · [CLI guide](../../docs/cli.md#find-tests-around-inserted-statements)

A new guard can alter behavior without replacing a line. Direct old-line matching then has no evidence. The prior import strategy also abstained on every change here. Could an unchanged neighboring statement supply a useful first test?

With one test per edit, **49 of 51** unconditional early returns were caught. The broadest test in the same module caught four. Adding a condition to the same 51 edits changed the picture. Only 15 broke their reference subset, and the same picks caught **six of those 15**.

| Edit | Project | All edits | Edits with a failure | Anchors caught | Widest caught | Failing test/edit pairs |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Early return | Toolz | 14 | 14 | 13 | 2 | 61 |
| Early return | JMESPath | 37 | 37 | 36 | 2 | 141 |
| Guarded return | Toolz | 14 | 4 | 3 | 0 | 12 |
| Guarded return | JMESPath | 37 | 11 | 3 | 0 | 12 |

Both strategies selected 102 tests across 102 edits, including the 36 edits on which the reference subset stayed green. Repeated runs count once. No selected test failed on a green edit. **Detecting an edit differs from listing every failure.** Only 55 of 226 failing test/edit pairs appeared in the first slot with anchors. Run the complete suite even after a successful first pick.

## What went wrong

- For [Toolz line 138](https://github.com/pytoolz/toolz/blob/451af60dec590a6010e2babdbf391ea8f815122f/toolz/dicttoolz.py#L138), Stratum picked a namespace test that had reached `valfilter`. That test passed after inserting an early return. Three other tests failed.
- For [JMESPath line 209](https://github.com/jmespath/jmespath.py/blob/2812594e69d43098ef60f81f4efc404c071b0418/jmespath/functions.py#L209), the selected sum expression passed. Three other tests exposed the early return. A line event on a return expression can also occur before an exception.
- For [JMESPath line 186](https://github.com/jmespath/jmespath.py/blob/2812594e69d43098ef60f81f4efc404c071b0418/jmespath/functions.py#L186), the selected `to_array('foo')` caught an unconditional return. The same test passed with the guard. Its input is truthy. Two other tests failed. [Compare this miss](https://aryansaini26.github.io/CodeAtlas/try/tests.html#jmespath/guarded/186).

## Protocol

Start from [pytoolz/toolz](https://github.com/pytoolz/toolz/tree/451af60dec590a6010e2babdbf391ea8f815122f) and [jmespath/jmespath.py](https://github.com/jmespath/jmespath.py/tree/2812594e69d43098ef60f81f4efc404c071b0418). Both have focused pure-Python tests and ordinary functions with multiple inputs. Public Toolz operations in `dicttoolz.py` and JMESPath built-ins named `_func_*` in `functions.py` supply the sites. Use each explicit return with a value other than a literal `None`. The script inserts exactly one line before each such return, in isolation.

1. Collect passing tests and [pytest-cov run labels](https://pytest-cov.readthedocs.io/en/latest/contexts.html) on the original commit. The reference subsets are three Toolz files (62 tests) and two JMESPath files (925 tests). See [replay.py](replay.py) for the exact paths and revisions.
2. With one test slot, freeze all choices before evaluating the edited checkouts. **Widest** chooses the test that had reached the most distinct lines in the affected module. **Anchors** uses the next statement in the same block here. Both resolve ties by node ID. The older **impact** strategy chooses zero tests on these edits.
3. Run each changed subset twice. Require the original set of IDs and identical per-test outcomes on the two runs. Run each nonempty choice separately on the same changed commit and require its observed result to match the reference. Count an edit as detected if the chosen test fails.
4. Repeat with `if not value: return None` using the first data parameter, skipping receiver and callback parameters. The second experiment was added as a harder control after starting the first. Both use the same frozen strategy. The paired report requires identical choices on both variants and keeps both outcomes.

The data includes the generated head IDs, test selections, failure counts and a digest of the sorted failing IDs. Generated commits live in disposable local clones, with one `seed-<line>` branch per edit. Only the base commits are upstream. JMESPath discovers fixtures with `os.walk`, so file order and generated parameter numbers can vary by filesystem. Those differences may change a tie and a digest.

[Meta's test selection report](https://engineering.fb.com/2018/11/21/developer-tools/predictive-test-selection/) motivates measuring both the number of tests and failures detected. This study measures just a first batch. It provides no runtime savings, production recall or safety guarantee. These deliberately chosen modules and two related edit types favor local reasoning. The next useful check is a set of naturally occurring insertion-only regressions on fresh repositories. Keep a full independent suite before merging.

## Reproduce

Run from a Stratum checkout. Recount the recorded rows offline with Python.

```sh
python -m benchmarks.anchors.summary
```

For fresh measurements, use a disposable environment. This clones two public repositories and runs their tests. The published run used Python 3.12.16 and Git on Linux.

```sh
python3.12 -m venv /tmp/stratum-study
. /tmp/stratum-study/bin/activate
python -m pip install -e . pytest==8.4.2 pytest-cov==7.1.0 coverage==7.18.1
study=$(mktemp -d)
python -m benchmarks.anchors.replay "$study/early"
python -m benchmarks.anchors.replay "$study/guarded" --guarded
python -m benchmarks.anchors.summary --pair "$study/early/results.json" \
  "$study/guarded/results.json" --out "$study/insertions.json"
diff -u docs/try/insertions.json "$study/insertions.json"
```

To inspect the decisions first, add `--stage plan` to each replay. Review the two `decisions.json` files under each experiment root. Rerun the corresponding command with `--stage evaluate`. For offline checkout, pass `--clones DIR` where DIR contains local Git repositories named `toolz` and `jmespath.py` with the listed base commits.

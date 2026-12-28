# What changed between the first batch and a broader test run?

[Inspect a patch](https://aryansaini26.github.io/CodeAtlas/try/coverage.html) · [Download the records](../../docs/try/patches.json) · [Try the command](../../docs/cli.md#audit-which-changed-lines-ran)

The test planner suggests what to run. A reviewer still needs to know what those tests actually exercised. Compare separate executions on the same checkout. Keep statements and branch exits distinct so an untaken alternative stays visible even when every changed line ran.

## Results

These are six handpicked historical changes. Each fraction counts observed locations over measured locations. The first execution was one named pytest function, including all of its parameter cases. The reference execution covered one or two test files independently. Both used Python 3.12.

| Patch | Tests passed, first / reference | Statements, first | Statements, reference | Exits, first | Exits, reference |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Toolz empty sequence](https://github.com/pytoolz/toolz/commit/d2eba0374a452c2b18fe188b04527e22bda3548c) | 1 / 51 | 4/4 | 4/4 | None | None |
| [Toolz invalid length](https://github.com/pytoolz/toolz/commit/5a7e078c941c990dcaca53ac6920e5d5c0b1475f) | 1 / 50 | 4/4 | 4/4 | 2/2 | 2/2 |
| [Toolz annotations](https://github.com/pytoolz/toolz/commit/a1e25cbd2c398b534f0736f5838e416202b0cb28) | 1 / 39 | 31/48 | 31/48 | 9/18 | 9/18 |
| [JMESPath cache](https://github.com/jmespath/jmespath.py/commit/9d91fa0e6d64f3ca7f11c96fbe4cbe55a35202ac) | 1 / 962 | 5/9 | 9/9 | 1/2 | 2/2 |
| [JMESPath comparison](https://github.com/jmespath/jmespath.py/commit/9eb120d75cab800117c2e6649f27e3a37a9b7748) | 1 / 910 | 2/6 | 6/6 | 1/10 | 10/10 |
| [wcwidth line wrapping](https://github.com/jquast/wcwidth/commit/dfe8a44bed5c95d62be48dfc7a5e057d1b2d842a) | 22 / 415 | 1/3 | 3/3 | 1/4 | 4/4 |
| **Total** | **27 / 2,427** | **47/74** | **57/74** | **14/36** | **27/36** |

All 17 missed statements and nine missed exits were in the annotations change. The broader run gained nothing on that patch. Review interpreter-specific behavior and test inputs before deciding whether to add a case. For example, [line 10](https://github.com/pytoolz/toolz/blob/a1e25cbd2c398b534f0736f5838e416202b0cb28/toolz/functoolz.py#L10) branches on the Python version. For the JMESPath comparison patch, the broader run reached nine more branch exits.

**These measurements cannot establish defect detection, wall-clock savings or the accuracy of any test selector.** The subjects favor small pure-Python modules. Tests were chosen manually. A reference subset can miss behavior. Test totals exclude skips and count separate runs of the same test more than once. The Python source measurements exclude the C implementation in wcwidth. The first JMESPath comparison candidate, `f24f04b`, failed its compliance run on Python 3.12 because the older parser passed a dictionary view to `random.sample`. The replay uses the actual upstream merge `9eb120d` with the [compatibility fix](https://github.com/jmespath/jmespath.py/commit/325d8111a924a951d8778c9fc1dbce30be267435) and additional fixtures. Its first parent is the comparison base.

## Reproduce

From a Stratum checkout, recount the checked-in evidence offline. This verifies disjoint categories, statements, changed lines and branch sources for every measured file.

```sh
python -m benchmarks.patch_audit.summary
```

To run new measurements, use a disposable environment. The following commands clone public repositories and run their tests. The recorded environment used Linux, Git, Python 3.12.16 and the pinned dependencies below. If you already have suitable local clones, skip the three clone commands and pass their parent directory as `--clones`.

```sh
study=$(mktemp -d)
python3.12 -m venv "$study/env"
. "$study/env/bin/activate"
python -m pip install -e . pytest==8.4.2 pytest-cov==7.1.0 coverage==7.18.1
git clone https://github.com/pytoolz/toolz.git "$study/toolz"
git clone https://github.com/jmespath/jmespath.py.git "$study/jmespath.py"
git clone https://github.com/jquast/wcwidth.git "$study/wcwidth"
python -m benchmarks.patch_audit.replay "$study/run" --clones "$study"
diff -u docs/try/patches.json "$study/run/results.json"
```

Each case pins a head commit, checks out its own local copy, records its first parent and runs two separate pytest processes with distinct output files. Both exports use the full head SHA as the static context. The command reads the head side of a zero-context Git diff and counts branch exits whose source is a changed line. The browser uses the same records as the offline check. For a closer look at one case, run the following command.

```sh
stratum patch-audit --repo "$study/run/comparison/repo" --base HEAD^ \
  --early-json "$study/run/comparison/early.json" \
  --full-json "$study/run/comparison/full.json" --format markdown
```

[Codecov patch percentages](https://docs.codecov.com/docs/coverage-percentages) and [diff-cover](https://github.com/Bachmann1234/diff_cover) document the existing patch review workflow. This comparison focuses on where two executions differed. The [coverage.py branch guide](https://coverage.readthedocs.io/en/latest/branch.html) describes partial branches. Its [measurement contexts](https://coverage.readthedocs.io/en/latest/contexts.html) support recording a revision label.

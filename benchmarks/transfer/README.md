# Does the right definition make it into context?

[Reproduction job](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50660543068/job/156322096032) · [All 260 observations](observations.json) · [Ranking policy](../../src/codeatlas/search/definitions.py) · [Compare individual queries](https://aryansaini.dev/work/stratum/#results)

Each cell shows **mean symbol recall / median retrieval time**. Compare columns within each row. Query order rotates the starting policy. Timings include query processing and context assembly on a shared CPU runner and exclude indexing and model downloads.

| Queries | SQLite full text | Hybrid | Definitions first | Plus graph |
|---|---:|---:|---:|---:|
| 18 direct lookups | 100% / 25 ms | 100% / 36 ms | 100% / 44 ms | 100% / 44 ms |
| 27 harder queries | 9.9% / 23 ms | 23.8% / 39 ms | **52.2% / 53 ms** | 52.2% / 54 ms |
| 20 Flask and Jinja queries | 30% / 20 ms | 80% / 34 ms | **85% / 47 ms** | 85% / 48 ms |

Of the 27 harder queries, 15 improved over hybrid, 3 regressed and 9 tied. In the new set, 2 improved and 1 regressed. An extra graph hop changed no query's recall. Both policies remain optional. For direct lookups, full text was fastest here.

## When lexical boosts hurt

[Run and raw logs](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50680266334) · [All 44 retrievals](cookbook-results.json) · [Frozen topic and target list](cookbook.json) · [Source headings](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Doc/howto/logging-cookbook.rst)

On **22 Python Logging Cookbook headings**, hybrid search reached **40.9%** mean recall at **72.4 ms** median. Definition ranking reached **9.1%** at **89.9 ms**. One topic improved, eight regressed and thirteen tied. Both modes operated on the same sparse checkout of CPython 3.12.8, at most ten results and a 2,000-token cap, alternating which went first. Each time is for a single query pass including context assembly. No model downloads or indexing are included in these times.

On section 9, hybrid retrieved LoggerAdapter but the boost displaced it. The rotation topic in section 13 went the other way. Keep the boost optional for named-symbol questions. Use hybrid for general questions about an unfamiliar package. This small set uses upstream headings, with local selection and target labels. It is not an independent human study. Other definitions could also be useful. Headings adapted from CPython under its [license](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/LICENSE).

The same runner reproduced **23.8% → 52.2%** on the original complex queries (30.47 → 42.56 ms) and **16 → 17 of 20** Flask/Jinja hits. Keep those sets separate. The standalone self-index smoke run used a different checkout and scope from the older 481-file benchmark.

### Blind replication

Before running retrieval, ask a developer to choose new upstream topics and record resolvable symbols without seeing the rankings. Commit that manifest on a separate branch first, preserving the original. Record the selected repository SHA, budget, all misses and the same paired quantities. Use the checked-in manifest for a direct rerun.

## Should the boost be the default?

**Keep it opt-in.** A blanket switch would improve mean recall on complex queries while reducing cookbook recall by 31.8 percentage points. The gate requires every group to preserve or improve its mean recall. It deliberately rejects the global switch, even though more individual questions improve than regress.

From the repository root, replay the saved hits with Python 3.11 or later. This path uses the standard library, needs no network and never loads the indexed repositories.

```sh
python benchmarks/transfer/gate.py
python benchmarks/transfer/gate.py --json > comparison.json
```

| Frozen group | Pairs | Definitions first wins / losses / ties | Change in mean recall |
|---|---:|---:|---:|
| Direct lookups | 18 | 0 / 0 / 18 | 0.0 points |
| Complex questions | 27 | 15 / 3 / 9 | +28.4 points |
| Flask and Jinja | 20 | 2 / 1 / 17 | +5.0 points |
| Logging cookbook | 22 | 1 / 8 / 13 | −31.8 points |

The [checker](gate.py) reconstructs both scores from distinct qualified symbols and exact repository-relative paths. Imports are excluded. Every question gets equal weight within its group. The report lists displaced targets even if gains elsewhere in the same answer hide the loss. Latency is reported separately. These are paired observations from two existing experiments on six repositories, with different machines and author-supplied labels. This offline check measures neither fresh retrieval nor user adoption.

- Add `--check` for CI. Exit 0 means no group lost mean recall. Exit 1 signals a regression, as expected for the current all-group comparison. Exit 2 signals invalid data, such as a missing pair, duplicate result, semantic fallback, inconsistent score or context over budget.
- Use `--group complex` to inspect one predeclared workload. A pass on one workload gives no assurance on the others.
- After running both benchmark scripts, use `--transfer transfer.json --cookbook cookbook-results.json` to evaluate the new captures. Keep the manifests and pinned revisions unchanged. The original five-repository format records task IDs and revisions but no query text, so the checker cannot detect edited prompts that reuse an existing ID.

### Ask another developer to label the queries

```sh
python benchmarks/transfer/gate.py --group cookbook --packet > questions.json
# Give the reviewer just questions.json, the pinned sources and the instructions below.
python benchmarks/transfer/gate.py --group cookbook --labels reviewed.json --json > review.json
```

For each question, record the definitions needed to answer it without inspecting rankings. Fill only the empty `targets` object with case-sensitive qualified names and lists of acceptable source files. For example, a hypothetical class method might use `{"Widget.open": ["src/widget.py"]}`. Use forward slashes and paths from the repository root. A target can match any file in its list. Distinct names count separately.

Each return must cover the entire selected group, with no changed prompts or revisions. Check the proposed names against the pinned source before scoring. The offline tool checks the shape of the labels but cannot verify that they exist in the source tree. Store each review separately and include disagreements. New labels on existing questions test the choice of targets. New questions on fresh repositories are still needed to measure transfer.

## How to reproduce

From the checkout root, install the search extra, then run the benchmark. The [workflow](../../.github/workflows/transfer.yml) includes the CPU build and thread settings. It needs Git and network access to download the models and pinned source trees.

```sh
python -m pip install '.[search]'
python benchmarks/transfer/measure.py
```

The runner writes `transfer.json`. The first 45 prompts come from [Requests, Click and Rich](../oss-eval-suite.json). The [20 additional prompts](heldout.json) test transfer to two other projects. These are author-written prompts and a small, single-run comparison. They do not measure automated repair or an independent population of developer questions.

- Every method gets the same per-query result limit and 2,000 estimated tokens. A missing semantic index or an unexpected fallback fails the run.
- A match requires the case-sensitive qualified name in a labeled file and excludes imports. The runner verifies names against each pinned Python AST, including the inherited Click methods defined by Parameter. Gold labels are used only for scoring.
- For each query, divide matched targets by expected targets. Average the fractions equally. A returned file alone earns no credit.
- The most useful next test is to inspect the four regressions and try a routing rule on new issues without changing this suite.

## Try the policy

```sh
codeatlas index .
codeatlas context "where is a query converted to embeddings" --mode hybrid --build-semantic --require-semantic --definitions-first --json
```

Add `--expand-graph` to compare a bounded hop. Keep the token budget and query unchanged.

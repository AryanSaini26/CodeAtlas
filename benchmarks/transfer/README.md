# Does the right definition make it into context?

[Reproduction job](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50660543068/job/156322096032) · [All 260 observations](observations.json) · [Ranking policy](../../src/codeatlas/search/definitions.py) · [Compare individual queries](https://aryansaini.aryansaini2626.chatgpt.site/work/stratum/#results)

Each cell shows **mean symbol recall / median retrieval time**. Compare columns within each row. Query order rotates the starting policy. Timings include query processing and context assembly on a shared CPU runner and exclude indexing and model downloads.

| Queries | SQLite full text | Hybrid | Definitions first | Plus graph |
|---|---:|---:|---:|---:|
| 18 direct lookups | 100% / 25 ms | 100% / 36 ms | 100% / 44 ms | 100% / 44 ms |
| 27 harder queries | 9.9% / 23 ms | 23.8% / 39 ms | **52.2% / 53 ms** | 52.2% / 54 ms |
| 20 Flask and Jinja queries | 30% / 20 ms | 80% / 34 ms | **85% / 47 ms** | 85% / 48 ms |

Of the 27 harder queries, 15 improved over hybrid, 3 regressed and 9 tied. In the new set, 2 improved and 1 regressed. An extra graph hop changed no query's recall. Both policies remain optional. For direct lookups, full text was fastest here.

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

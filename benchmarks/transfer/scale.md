# Can a one-file edit leave a stale result?

On a mixed Python corpus, the runner inserts a uniquely named function into 30 sampled files at each checkpoint, queries the updated SQLite index, restores the file, then checks the symbol disappears. A stale or missing result stops the run.

| Python lines read | Public top-level functions | Exact target in top 10 | Search p95 | Edit p95 |
|---:|---:|---:|---:|---:|
|100,775|672|153/200|1.03 ms|7.99 ms|
|500,114|2,730|129/200|1.56 ms|18.53 ms|
|1,000,121|5,764|140/200|5.60 ms|23.04 ms|

These are medians of three Linux runs using CPython 3.12.16 and SQLite 3.55.0. All 270 edit/restore checks passed across three repeats of the same 90 tests. [Individual timings, peak process memory, corpus digests and excluded files](scale-results.json).

## Reproduce

From this checkout in a clean Python 3.12 environment on Linux, run

```sh
python -m pip install -e . -r benchmarks/transfer/corpus.txt
python benchmarks/transfer/scale.py
```

Input is installed package source, in the order listed in the script. No corpus module is imported. Stop at the first complete file crossing each threshold. Skip test directories and files rejected by the AST parser or ambiguity check, including duplicate function definitions. The final snapshot spans HTTPX through SciPy and stops before SymPy. Compare corpus hashes before comparing runs. Files can differ across wheel platforms.

This isolates the lexical path. Only documented public top-level functions with eligible descriptions become query targets. Public functions without descriptions remain distractors. The script withholds the first paragraph and removes the function name, samples 200 prompts with a fixed seed at each checkpoint, and times local top-ten searches. The three runs use the same targets. Latency is measured with the database open and warm, using nearest-rank percentiles. Edit time includes Python AST parsing and SQLite replacement, excluding verification and restore. Index time excludes the queries. These timings do not include full Tree-sitter graph construction, HTTP, embedding inference or real developer think time.

## Operational choice

Search now joins FTS5 hits to their content row IDs. A file index also lets SQLite locate relationship rows for cascading deletes. The lexical benchmark contains no relationships, so it cannot quantify gains on the full dependency graph. The separate 202-description comparison reproduced exactly. Keep definition promotion opt-in because the cookbook regression remains.

# Finding a function from its description

A developer may know the behavior they need without knowing the function name. A long FTS query can filter out useful matches when one word is absent. In that case, the existing store tries a prefix of the first token. The optional [prose mode](../../src/codeatlas/search/prose.py) gives SQLite a wider set of candidates. It removes common English words, quotes each remaining token, joins them with OR and lets FTS5 rank partial matches. It reads up to 4,096 characters, keeps at most 16 distinct terms of at most 64 characters each, and preserves the kind filter and result limit. It runs locally without an embedding model.

```sh
codeatlas query --prose "find dependencies for a symbol" --kind method --limit 5
```

Use the standard query mode when you know the identifier or need FTS operators. Prose mode treats operators literally. It cannot be combined with semantic or hybrid search.

## Controlled comparison

[Runner](prose.py) · [Every target and rank](prose-results.json) · [Tests](../../tests/test_prose.py)

The task is to recover the particular function that supplied a description. Each cell gives the number of queries whose exact target appears in the first ten results. The three modes use the same in-memory CodeAtlas database for each library.

| Corpus | Functions indexed | Eligible descriptions | Default lexical | Lexical + definitions first | Prose |
|---|---:|---:|---:|---:|---:|
| Toolz 1.0.0 | 69 | 62 | 17 | 26 | 35 |
| more-itertools 10.5.0 | 141 | 140 | 27 | 72 | 100 |
| Combined | 210 | 202 | 44 | 98 | 135 |
| Excluding all repeated queries within a library | 210 | 192 | 41 | 94 | 132 |

Across 202 descriptions, prose returned the target first 75 times. Definitions first returned it first 31 times and default lexical search 17 times. Relative to the definitions-first top ten, prose recovered 46 misses but displaced nine targets. For example, Toolz’s `groupby` fell from first place to outside the top ten. This is one reason the mode stays opt-in.

## Reproduce

Install the project from this checkout. The default run downloads only five Python source files from the revisions below. The runner verifies the file digests before parsing and never imports the libraries.

```sh
python -m pip install -e .
python benchmarks/transfer/prose.py > run.json
```

For offline use, supply the unmodified files under a common directory with their original relative paths and pass `--local /path/to/source-root`. The expected digests are in the runner. The captured run used Python 3.12 and SQLite 3.55.0. SQLite version and tie ordering can affect ranks.

- [Toolz](https://github.com/pytoolz/toolz/tree/07f30a9c75e07a4b7095d0ec93ba4e963504f259/toolz) covers `dicttoolz.py`, `functoolz.py` and `itertoolz.py`.
- [more-itertools](https://github.com/more-itertools/more-itertools/tree/4998a257373f36e91edef7324572ed8df10f39d1/more_itertools) covers `more.py` and `recipes.py`.

## Protocol and limits

1. Parse each file with the Python AST. Keep all public top-level functions, including functions with no usable query. Use the file path and qualified name together as the identity.
2. Remove the opening paragraph from **every** indexed docstring before ranking. The index retains names, signatures and later paragraphs. For each query, mask exact occurrences of the function name, lowercase the first paragraph and take its first 24 word tokens. Exclude queries with fewer than three tokens. This leaves 202 function-description pairs. Ten rows share a query with at least one other function in the same library.
3. Query the production GraphStore using its default lexical mode. Compare its results against the production definition reranker applied to that lexical seed and against prose search. All modes return at most ten symbols. A miss has a null rank and contributes zero to mean reciprocal rank at ten.
4. Count an answer only when the full target ID matches. The repeated-query sensitivity check excludes every ambiguous row from scoring and leaves the complete index in place.

These are upstream descriptions with automatic source labels. Later paragraphs can reuse vocabulary, and a different function may also answer the question. The benchmark isolates retrieval by using controlled AST inputs rather than the usual Tree-sitter indexing path. It omits classes, methods and other modules. It provides no estimate of real user productivity or performance against semantic retrieval. Keep these numbers separate from the [hybrid context tests](README.md).

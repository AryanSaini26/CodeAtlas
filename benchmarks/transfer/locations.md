# Finding a file from an issue title

Use this when deciding where to start investigating a bug. After running `codeatlas index .`, try the commands below with the title of a bug from your project.

```sh
codeatlas locate "Fix query string handling in TestClient"
codeatlas locate "Fix query string handling in TestClient" --prefer-identifiers --json
```

Both commands search up to 100 function, method or class definitions through the existing local FTS5 index. The default returns files in the order in which they first appear. Each suggestion has a representative symbol, a one-based line number and any matching names. JSON additionally includes a heuristic score for identifier promotion. That score is neither a probability nor the default ordering. The option only reorders the first five distinct files. A match on a complete symbol name or file stem can raise its rank. Repeated matches from a large file contribute no extra weight.

## Where should the option be on by default?

| Group | First, lexical | First, promoted | Top five, either |
|---|---:|---:|---:|
| Original six projects | 50 / 120 | 47 / 120 | 84 / 120 |
| Next six, used to refine ranking | 35 / 120 | 39 / 120 | 68 / 120 |
| Final six, frozen rule | 57 / 120 | 57 / 120 | 90 / 120 |
| All 18 | 142 / 360 | 143 / 360 | 242 / 360 |

The final six tied. Across all groups, the first suggestion changed 75 times, gaining 21 correct first hits and losing 20. Keep the lexical order by default. The original experiment used partial identifier matches and [lost two first hits in the second group](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50707035734). The narrower rule above was frozen before adding the final six project histories.

## Reproduce the experiment

Run `python benchmarks/transfer/localize.py` after installing the package on Python 3.12 with Git and network access. The runner fetches 18 pinned public repository histories into temporary folders. It parses source without running sampled projects. [Historical workflow](https://github.com/AryanSaini26/CodeAtlas/actions/runs/50707421566) · [Pinned sources and scoring](localize.py) · [Recorded ranks](location-ranks.json).

Each project contributes the first 20 qualifying non-merge commits in Git log order. The subject must mention fix, fixes, fixed or fixing and the diff must modify an existing Python file in the package. The subject, stripped of a trailing pull request number, is the query. Only the untouched parent is indexed. The runner extracts Python functions and classes with their docstrings and signatures. Python files that the AST parser rejects contribute no symbols. The benchmark measures the file ranking path independently from the full Tree-sitter pipeline. Timing excludes fetching, parsing and building the database.

A hit means at least one modified file appears in the suggestions. Commit subjects can reveal names, changed files can be incidental and a single correct suggestion may omit other necessary files. These are proxies for the task of finding relevant code. No developer task completion or time saved was measured. The recorded rows contain repository, revision, default rank, promoted rank and lookup time in microseconds. Zero means a miss in the first five. A rerun checks all 360 identities and paired ranks, allowing timings to vary.

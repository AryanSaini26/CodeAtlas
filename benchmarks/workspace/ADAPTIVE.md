# Does an excerpt reach a changed line?

[Per-issue results](adaptive.csv) · [Retrieval](../../src/codeatlas/investigation/syntax_windows.py) · [Runner](adaptive.py)

I held the 8,192-byte response cap and pre-fix file ranking constant. The original mode allocated one centered window to the first result. The adaptive mode uses Python syntax, downweights frequent words, prioritizes traceback lines, and can split the budget between distant matches or spend remaining space on later files. The response still contains complete lines and counts JSON overhead. Parse failures fall back to lexical evidence.

Across **680** SWE-bench Verified and disjoint Lite issues, **530** had a nonblank removed or replaced line that could be checked. The old window hit 180 and the new window hit **227** (34.0% → 42.8%). 165 hit both, 62 improved, 15 regressed, and 288 eligible reports missed both. The other 150 reports have no scorable old-side line. Resolving installed paths against the src/ layout recovered pytest-dev__pytest-5631 compared with the previous 226. The score is for the standalone excerpt selector. Investigation packets also budget for metadata, so the same total cap can leave less space for code. These cases informed the design. A line hit does not establish a correct repair.

In a [separate 100-issue trial](https://github.com/AryanSaini26/CodeTrials/tree/main/benchmarks/paired), the increase was only 23 to 24 hits on 74 scorable reports. Keep the adaptive flag opt-in.

## Try it

From an installed checkout with Python 3.11 or later, use a private database outside the indexed repositories.

```sh
PYTHONPATH=src python tools/workspace_search.py 'where is locate defined?' . --db /tmp/stratum-example.sqlite --context-bytes 8192 --adaptive --signal both
PYTHONPATH=src:tools python benchmarks/workspace/check_context.py
PYTHONPATH=src:tools python benchmarks/workspace/adaptive.py benchmarks/workspace/adaptive.csv
```

For a full replay use [the pinned inputs and bare mirrors](CONTEXT.md) and run
`PYTHONPATH=src:tools python benchmarks/workspace/adaptive.py queries-patches.json mirrors /tmp/windows.csv`.
Check the resulting rows with `cmp /tmp/windows.csv benchmarks/workspace/adaptive.csv`.

The workspace scans the Git snapshot and keeps unchanged SQLite FTS rows by SHA-256 content digest. It rebuilds graph edges and aliases inside the same transaction because imports can become ambiguous across roots. Use `--signal auto` to try definition reranking for explicit paths and body BM25 otherwise, or `--signal both` to include import neighbors. These flags are independent of excerpt packing.

In VS Code, select an issue or traceback in a trusted workspace and run **Stratum: Investigate Python Failure**. Install the CLI on PATH first. The command uses the same excerpt selector and returns a bounded packet with additional metadata.

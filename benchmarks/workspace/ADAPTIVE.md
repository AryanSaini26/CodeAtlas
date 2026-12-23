# Does an excerpt reach a changed line?

[Per-issue results](adaptive.csv) · [Retrieval](../../tools/syntax_windows.py) · [Runner](adaptive.py)

I held the 8,192-byte response cap and pre-fix file ranking constant. The original mode allocated one centered window to the first result. The adaptive mode uses Python syntax, downweights frequent words, prioritizes traceback lines, and can split the budget between distant matches or spend remaining space on later files. The response still contains complete lines and counts JSON overhead. Parse failures fall back to lexical evidence.

Across **680** SWE-bench Verified and disjoint Lite issues, **530** had a nonblank removed or replaced line that could be checked. The old window hit 180 and the new window hit **226** (34.0% → 42.6%). 164 hit both, 62 improved, 16 regressed, and 288 eligible reports missed both. The other 150 reports have no scorable old-side line. A second full replay produced identical rows. These cases informed the design. A line hit does not establish a correct repair.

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

In VS Code, run **Stratum: Inspect Issue Context (8 KiB)** from a trusted workspace, enter the issue and select your installed checkout’s tools/workspace_search.py. The command uses local python3 and opens a temporary JSON document. It reads committed files only.

# Can the search result show a line the fix actually changed?

I ran the four searches below on the same 680 pre-fix revisions. Ranking a file highly helps only if the part sent to the reader contains something useful. I capped each response at **8,192 UTF-8 bytes**, including paths, line numbers, JSON escaping and the final newline.

| Issue-driven search | First file | Top five | Top ten | Changed line in one excerpt | Changed line across five excerpts |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep exact words | 262 | 444 | 513 | 130 | 116 |
| Exact Python definitions | 246 | 362 | 384 | 111 | 98 |
| SQLite BM25 | 319 | 527 | 578 | 158 | 128 |
| Stratum | **367** | **550** | **602** | **180** | **139** |

File columns count issues out of 680. A file matches if the reference patch modified or deleted it. The last two columns use only the **530** reports with at least one verifiable nonblank removed or replaced line. Each counts reports with at least one such line in the printed code. An insertion alone has no removed line.

I would start with one file when the budget is tight. Dividing the same budget over five files found fewer changed lines for every method. Both settings still miss most changes. Sending the first five files in full contained at least one target line for 434 reports. The five-window version sent 5,524,177 bytes across all 680 queries, versus 114,826,745 raw source bytes for those full files. Neither file hits nor line overlap measures repair success, token billing or developer time.

## Try it

~~~sh
PYTHONPATH=src python tools/workspace_search.py 'Where is traceback_matches defined?' . \
  --context-bytes 8192 --limit 1 --db /tmp/stratum-context.db
~~~

Add --polyglot to include committed Go, Java, JavaScript, JSX, TypeScript, TSX, Rust and Python files as text. Only Python has import edges here. The original workspace mode stays the default. A revision or language-mode change invalidates the cache. Only use local database files you control. The excerpts contain source code.

## Protocol

- [All ranks, byte counts, hunk checks and timings](context.csv) · [evaluation](context_eval.py) · [context builder](../../tools/context_pack.py).
- All methods read the same Python blobs at each Git base. The ripgrep 15.2.0 control searches up to twelve issue-derived whole words in a single source stream and orders files by weighted distinct matches. The definition control ranks matching Python function and class names. These are scripted baselines. They do not simulate a developer refining a query in an IDE.
- Each method uses the same excerpt policy. Score lines by query-word overlap, prefer exact traceback locations and grow around the best line. Skip oversized lines rather than cutting a character. The one-file comparison was added after inspecting the five-file aggregate. This is exploratory.
- Gold information enters scoring only after all excerpts are built. The evaluator verifies the old side of each diff hunk against the indexed file. For 36 shifted hunks it found a unique exact match elsewhere in the same file. No applicable changed hunk was skipped. Ambiguous offsets are never guessed.
- The 680 top-ten BM25 and Stratum ranks reproduce the [previous study](EQUAL_BUDGET.md). The measured median five-window packing time was 8.0 ms, excluding Git, indexing and file retrieval. Results depend on hardware and workload.

## Reproduce

Follow the mirror instructions in [EQUAL_BUDGET.md](EQUAL_BUDGET.md) and install ripgrep. With the same Python dependencies and pyarrow, run the following from the repository root.

~~~sh
export PYTHONPATH=src:tools:benchmarks/workspace
python benchmarks/workspace/check_context.py
python benchmarks/workspace/verified.py prepare-context
python benchmarks/workspace/context_eval.py queries-patches.json mirrors /tmp/contexts.csv
python benchmarks/workspace/context_eval.py benchmarks/workspace/context.csv
~~~

The full replay requires Git history and dataset downloads. The last command checks committed rows with no network access. Timing columns vary across runs.

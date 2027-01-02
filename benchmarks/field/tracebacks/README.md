# What does a traceback actually find?

[Replay the 36 issues](#reported-source-lines) · [Rescore the 101 failures](#root-cause-retrieval) · [Share a result](https://github.com/AryanSaini26/CodeAtlas/issues/new?template=reproduction.md)

## Reported source lines

The [selection protocol](protocol.md) was written before fetching the issue pool. For each of Textual, beets and Streamlink, we searched GitHub for 50 closed issues containing “Traceback” in the body, sorted by creation date descending before 2027. We kept the first 12 matching the quoted package-frame pattern per repository. These repositories were absent from the existing benchmarks. This is a retrospective evaluation by the project author.

| Measure | [Parent](parent.csv) | [Updated](current.csv) |
| --- | ---: | ---: |
| First file, API | 11/36 | 12/36 |
| Target line in a 256-byte API excerpt from the first file | 4/36 | 11/36 |
| First file, CLI investigation | 12/36 | 12/36 |
| Target line in any excerpt in the 8,192-byte CLI packet | 13/36 | 13/36 |

The target is the last quoted frame inside the named package. Six cases were missing or out of range at the pinned checkout and count as misses. A line number can drift even when it is in range. This checks location, not the cause of a failure. The full investigation already normalized separators. The small API improvement does not carry over to that CLI result.

Use Python 3.12 and Git. Start from the repository root with Stratum's dependencies installed and both revisions available. The code reads public issue text in memory, never imports the three projects and writes no issue bodies. GitHub permits limited unauthenticated requests. Run one comparison at a time or wait for the public API quota to reset before a second run. Issue edits after the assessment can change results.

```sh
scripts="$PWD/benchmarks/field/tracebacks"
base=$(mktemp -d)
git worktree add --detach "$base/current" e198c15c1020700680174f0e420e37454fa5c145
git worktree add --detach "$base/parent" 70849a4c4610aafabeccb1655bb266fe9787aad1
(cd "$base" && PYTHONPATH="$base/current/src" python "$scripts/replay.py" current)
(cd "$base" && PYTHONPATH="$base/parent/src" python "$scripts/replay.py" parent)
```

## Root-cause retrieval

We used [Agent Retrieval Bench](https://github.com/eyuansu62/agent-retrieval-bench) by Bowen Qin and Yi Xie, [paper](https://arxiv.org/abs/2607.24882), and its independently labeled [v2_trace2code release](https://huggingface.co/datasets/eyuansu71/agent_retrieval_bench/tree/5901e1ee3aff048290db72edf9c63bc498b79ea3/releases/v2_trace2code). This is a self-run file ranking experiment on all 101 cases across 98 base snapshots. It is not an official leaderboard result or independent execution.

| Ranking | Mean recall at 5 | Mean recall at 20 | MRR truncated at 20 |
| --- | ---: | ---: | ---: |
| Stratum combined ranking | 0.2673 | 0.5908 | 0.1843 |
| Stratum body search alone | 0.1832 | 0.4488 | 0.1495 |

Recall is the mean fraction of each case's labeled root-cause files retrieved. This comparison uses Stratum's own body search, not the benchmark's BM25 reference. The [adapter](arb.py) groups every chunk for a path in corpus order, uses all files and sends the benchmark's serialized query to Stratum. It reads the internal ranking before the CLI limit, then scores paths with ARB helpers. No labels enter ranking. No corpus code or issue text is republished. [Saved top 20 paths and scores](arb.jsonl) retain repository names for attribution. Gin accounts for 56 of 101 cases. Only 27 concern Python repositories. These results should not be generalized across languages.

With the current worktree and scripts variable above, run from a fresh directory with curl, tar and zstd. For the benchmark license and source attribution, see [ARB's data notes](https://github.com/eyuansu62/agent-retrieval-bench/blob/5e79bc34cb9cf94da10f2894cd8f4e364ad8c911/DATA_LICENSE.md).

```sh
git clone https://github.com/eyuansu62/agent-retrieval-bench.git arb-source
git -C arb-source checkout 5e79bc34cb9cf94da10f2894cd8f4e364ad8c911
curl -fLsS https://huggingface.co/datasets/eyuansu71/agent_retrieval_bench/resolve/5901e1ee3aff048290db72edf9c63bc498b79ea3/releases/v2_trace2code/agent_retrieval_bench_v2_trace2code.tar.zst -o trace.tar.zst
echo "19b252e8cfff42107fedc74005dbb6972f2970af33651ce0c1571546819e41c4  trace.tar.zst" | sha256sum -c -
mkdir arb-data
tar --zstd -xf trace.tar.zst -C arb-data
PYTHONPATH="$base/current/src:$PWD/arb-source/src" python "$scripts/arb.py" arb-data replay.jsonl
cmp replay.jsonl "$scripts/arb.jsonl"
```

If you reproduce the numbers, please share your OS, Python version, revisions and any mismatch via the report link. Please omit logs and private code.

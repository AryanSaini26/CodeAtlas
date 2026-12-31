# Check a search rollout

[Inspect the example](https://aryansaini.dev/stratum/rollout/). You have two routed top-five responses and a deployment that should have disabled a title bonus. Which shards could still be running the old scorer?

## Trace rank history

A definition can vanish from first place and recover between releases. [Inspect a 28-commit loss in humanize](https://aryansaini.dev/stratum/rollout/?plan=history) or [a 42-commit loss in toolz](https://aryansaini.dev/stratum/rollout/?plan=history&example=toolz). Drag across the timeline or use the arrow keys. The edit buttons replay recorded trials at the first losing commit. The timeline always shows the original history.

Install this checkout with `python -m pip install .` and point Stratum at a trusted local Python repository. Shorten the range for shallow clones.

```sh
stratum rank-history HEAD~64 HEAD --repo /path/to/repo --out history.json
```

Use **Open local file** in the demo to inspect the JSON. It stays in the browser tab. The report contains names, paths and commit IDs, so review it before sharing. There are no source bodies or commit messages. The browser checks the shape and consistency of the report. It cannot independently verify rankings without the Git objects.

For CI, supply a declaration name from your own package. Pin both commits on the same first-parent chain and make sure the runner has the intervening history. For example, after cloning humanize, run this from its root.

```sh
stratum rank-history b3eec21282d0b6321e906e1a503ecbcbcba2dc00 \
  5455ef847853c62582bcb03092e85b042ab45ad8 \
  --query metric --out history.json --fail-on-drop
```

The example exits 1 even though the final ranking recovered. With the gate, exit 0 means continuous first place, 1 means any confirmed loss, and 2 means a gap without a confirmed loss or an input error. Without the gate, completed reports exit 0. Omit `--out` for JSON on stdout. Progress summaries go to stderr.

### When one file is not enough

If no individual restore brings the declaration back to first place and 2–8 package files changed, Stratum tries every pair in a separate SQLite savepoint. Open the report in the viewer to see which pairs worked. The optional `replay.pairs` array records zero-based indices into `replay.files` and the new leader. A missing array means the trials did not run. A null leader means the declaration could not be compared. The `skip` field still describes the individual edit pass.

These trials show which reversions are sufficient for the observed ranking. They cannot prove why a developer made the edits or whether reverting them is safe. More than two simultaneous edits may be needed.

### Read the evidence

1. Stratum reads 2–65 adjacent first-parent commits with Git archive. It searches regular Python files in package directories, skipping root-level files, documentation and test trees, and files above 2,000,000 bytes. Each commit allows 8,192 eligible files and 16 MiB, with 256 MiB across the range.
2. A line pattern finds apparent class and function declarations, including methods. It can match code in strings. Names must start with an ASCII letter and contain 5–64 ASCII letters, digits or underscores. Stratum keeps searchable names that occur once and whose file ranks first at the base. If discovery finds over 512 candidates before ranking, pass one or more `--query NAME` options. Each requested name must qualify.
3. Each snapshot uses the same SQLite FTS5 BM25 model. Weights are 3 for the path, 1 for the body and 4 for declaration labels, with path order breaking ties. For a given name and path, `+` means first, `-` means below first and `?` interrupts tracking after a move, deletion or ambiguity. Only adjacent `+-` counts as a confirmed loss. A stable label and path cannot prove semantic identity.
4. The report includes all traces and focuses on the first dropped name with continuous coverage that ends first, then any dropped name, then any eligible name. Rerun with a single query to focus on it. At its first loss, Stratum restores each changed package file separately using a SQLite savepoint. If exactly one file restores first place and exists on both sides, it also restores each individual line edit using Python’s `SequenceMatcher`. These are independent tests of sufficiency. Combinations might also work. No working-tree files change.
5. File trials stop above 16 changed files. Edit trials stop above 64 edits, 4,000 lines or 256 KiB per version. A skipped diagnosis is recorded separately from the ranking gate. Output is limited to 1 MiB.

### Reproduce the eight histories

Clone the public repositories into a common directory and run [history.py](history.py) from the Stratum checkout. The script pins both endpoints and reads local Git objects. Add `--write` to regenerate the two demo captures.

```sh
mkdir -p clones
for repo in pypa/packaging pytest-dev/pluggy python-semver/python-semver python-humanize/humanize \
  more-itertools/more-itertools jquast/wcwidth pytoolz/toolz jmespath/jmespath.py
do
  git clone --no-checkout "https://github.com/$repo.git" "clones/${repo#*/}"
done
python examples/rollout/history.py clones
```

Each window covers 65 commits inclusive. Counts are names within each project. Hidden losses ended back in first place with no tracking gaps. Gaps can overlap losses elsewhere on a trace.

| Project | Base names | Lost first | Hidden | With gaps |
|---|---:|---:|---:|---:|
| packaging | 181 | 11 | 0 | 7 |
| pluggy | 78 | 1 | 0 | 12 |
| python-semver | 12 | 0 | 0 | 2 |
| humanize | 15 | 2 | 1 | 0 |
| more-itertools | 183 | 1 | 0 | 0 |
| wcwidth | 188 | 4 | 0 | 4 |
| toolz | 55 | 1 | 1 | 2 |
| jmespath.py | 68 | 0 | 0 | 2 |
| Total | 780 | 20 | 2 | 29 |

In [humanize’s change](https://github.com/python-humanize/humanize/commit/bada0f88b4d115b96d94db1fe73b20579e84fc14), reverting lines 40–65 of `src/humanize/number.py` alone restored first place. The edit did not mention `metric`. [BM25 length normalization](https://www.sqlite.org/fts5.html#the_bm25_function) lets unrelated text affect scores. In [toolz](https://github.com/pytoolz/toolz/commit/ea3ba0d60a33b256c8b2a7be43aff926992ffcdb), one of 11 edits restored `keywords`. These are observations about Stratum’s local search on eight selected histories. They do not establish upstream bugs, user impact or the frequency of losses in other repositories.

## Use with a local service

Use the version endpoint first. This check helps when you want to compare the actual user route with an offline reference. Freeze the snapshot, routing, ranking configuration and document placement. Replay the same query IDs against each candidate state in an isolated reference environment. Use a shared mapping to nonnegative integer IDs below 2³¹ for queries and documents. Don’t include user queries, document text or credentials.

Save observations under the layout they actually came from. Each row of results follows the query list. A `null` observation means you haven’t run that query yet. Here both states fit the first response.

```json
{
  "format": "stratum.rollout.v1",
  "layout": "snapshot42",
  "shards": 2,
  "queries": [17, 23],
  "states": [
    {"stale": [], "results": [[9,8,7,6,5],[1,2,3,4,5]]},
    {"stale": [0], "results": [[5,6,7,8,9],[2,3,4,5,6]]}
  ],
  "observed": {"layout":"snapshot42", "results":[[9,5,6,7,8],null]}
}
```

Run `stratum rollout capture.json` or open the file in the browser. Run the recommended query 23 through your service. Replace `null` with the returned five IDs and reopen. The tool never calls your service. Identifiers must be unique within each result. Captures support 1–128 shards, 1–128 queries and up to 4,096 distinct states in 1 MiB. The CLI prints all matches. The browser shows the first 16.

- `probe` chooses the unused query that minimizes the number of still-indistinguishable pairs, breaking ties by input order. This is a greedy choice.
- `verify_workers` means only one supplied state fits. Confirm worker versions directly. An unmodeled state may look identical.
- `unresolved` means that none of the remaining queries separates the surviving candidates. Collect new evidence.
- `no_match` calls for checking the snapshot, scoring and assumptions. Recompute the predictions when any of these or the layout changes.

Comparisons ignore rank and scores. Personalized, cached or nondeterministic results can invalidate this method. Matching layout labels are a guard against mistakes. They cannot validate how the data was collected.

## Reproduce the recorded example

Download the [BEIR SciFact archive](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip) separately. Run `python examples/rollout/build.py /path/to/scifact.zip` from the checkout, then `pytest tests/test_rollout.py --no-cov`. The generator writes document row IDs and simulation results only.

Each of 5,183 corpus rows goes to shard `row % 16`. Plain BM25 uses k1 1.2 and b 0.75. The older configuration adds one IDF per matching title term. Ties favor the lower row ID. Since boosts are nonnegative, we can prune rows whose boosted score falls below the fifth plain score.

Queries 1141 and 0 were selected on the simulated states with zero, one or two stale shards. They separated 137 of 137 such states. With three stale shards, 97 of 560 cases matched a simpler signature. In this example five states fit, and query 739 separates them. We chose that query after inspecting this collision. This measures separability in one simulation, not deployed detection accuracy.

## Check every binary assignment

[Try all 65,536 cases](https://aryansaini.dev/stratum/rollout/?plan=full). Each button changes the simulated ranker serving one shard. Leave out query 15 and watch how many configurations still fit. Use the downloaded capture offline in the CLI or reopen it in the browser. Public example links preserve the choices. Local captures never enter the URL.

Two distinct plans explain different questions.

- In the guided example, shards 0, 1, 2 and shards 0, 1, 2, 13 have identical top-five membership for queries 1141, 0 and 739. [Try the wider search](https://aryansaini.dev/stratum/rollout/?probe=guard). Query 203 returns 2689 and 3696 for the first case versus 845 and 1549 for the second. Three other document IDs agree. This four-query plan identifies 26,670 of the 65,536 assignments individually.
- The separate full-index plan uses queries 1096, 15, 509 and 422. All 65,536 assignments have different signatures. We selected queries on the same simulated index, first separating cases with at most three stale shards, then minimizing unresolved pairs over the full space. With one missing query the counts below are all that remain individually identifiable.

| Missing query | Assignments with a unique match |
| --- | ---: |
| 1096 | 4,584 |
| 15 | 644 |
| 509 | 24,256 |
| 422 | 41,488 |

These are exhaustive counts for this layout, scorer pair and tie order. They do not establish performance on unseen deployments. Another scorer or stale cache can mimic familiar output. Confirm actual versions directly and never automatically roll back on this check alone.

### Generate a v2 capture

From a checkout with the local package installed, supply the [BEIR SciFact archive](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip). The output path must be new.

```sh
python examples/rollout/calibrate.py scifact.zip --output replay.json --simulate 8199
stratum rollout replay.json --require-complete
python examples/rollout/reference.py scifact.zip
pytest tests/test_rollout.py tests/test_probe_plan.py --no-cov
```

The mask 8199 sets bits 0, 1, 2 and 13. Omit `--simulate` to produce an empty observation template instead. The reference generator rebuilds the small rank tables in `docs/rollout/reference.js`, checks counts offline and includes no source text. The browser computes matches locally by merging only the candidates selected by each assignment.

### Calibrate a different index

Use a trusted directory with `corpus.jsonl` (one object per line with `title` and `text`) and `queries.jsonl` (one object per line with an integer `_id` and `text`). Document IDs are zero-based row positions. Provide the actual placement as a JSON array of shard numbers in row order. Without a file the simulation assigns row number modulo shard count.

```sh
python examples/rollout/calibrate.py ./snapshot --placement shards.json --shards 8 \
  --queries 21 24 29 31 60 70 --select --route staging --cache revision-52 \
  --output plan.json
```

The example models a specific BM25 scorer and title bonus. Each candidate query needs at least five matching documents. `--select` considers up to 32 supplied queries and greedily chooses at most eight to minimize remaining equal-signature pairs, breaking ties by input order. Read the actual coverage printed by the command. Selection can end with unresolved states. Recalibrate after placement changes.

### Compare a real route

1. Freeze the index and routing. Use a trusted offline environment to produce reference rankings for your own scorer pair. Only use the bundled BM25 generator if it matches the actual retrieval algorithm.
2. For each planned query, collect five document IDs from the route under test. Fill `observed.results` in query order, with `null` for a missing observation. Derive `observed.layout` independently from the serving system. Replace the generated fields, including `observed.rankers` with the nonempty list of scorer versions actually observed. Do not blindly reuse the reference labels.
3. Open the JSON file in the browser or run `stratum rollout plan.json`. The report includes the match count, up to sixteen examples and a useful next query if available. Zero matches or unverified metadata call for independent inspection. A single partial match still needs its missing responses.
4. `--require-complete` exits 0 only for a v2 capture with complete observations and one matching assignment. It exits 2 for an inconclusive check, including v1 captures without that metadata. Invalid inputs exit 1. The gate checks consistency with a model. It does not prove the worker identities or the correctness of the rollout.

The `stratum.rollout.v2` file includes `plan` and `observed`. The plan stores `shards` (1–16), `queries` (1–8 distinct numeric IDs), `layout` and `ranks`. Each rank table is a globally sorted merge of the two candidate lists, using descending score and a deterministic tie break. Entries are `[document ID, shard ID, version]`, where 0 is current and 1 is old. Include each retained document once for each scorer on the same shard. Retain at least the union of each shard's top five for both versions, unless you can prove a tighter bound. The per-query limit is 256 entries. A plan assumes scores merge comparably and each document belongs to one shard.

Both layouts identify `snapshot`, `placement`, `current`, `old`, `route`, `tie_break` and `cache`. Each label is 1–80 ASCII letters, digits, underscores, dots or hyphens. The generator computes snapshot and placement fingerprints from the source bytes and assignment. It cannot certify mislabeled observations. Mismatched metadata or unknown rankers yield `layout_unverified`, with no inferred version. A third unreported scorer can produce an apparently valid answer. Omit user data, credentials and sensitive identifiers.

## Check two Git revisions

[Replay a conflicting result](https://aryansaini.dev/stratum/rollout/?plan=release). A release changes both the indexed files and the ranking weights. If a query unexpectedly returns a different file, would you hold the release? Repeat the query, then [try an intermediate build](https://aryansaini.dev/stratum/rollout/?plan=release&fault=build).

Use the full Stratum package in a trusted checkout with both revisions present. The following runs are local. They create new files and leave the Git working tree alone apart from those outputs.

```sh
stratum fingerprint 924fae8 65b2df2 --out plan.json
stratum observe-search plan.json --ref 65b2df2 --scorer weighted --out run.json
stratum rollout run.json --expect both

stratum observe-search plan.json --ref 0ed8c6a --scorer weighted --out earlier.json
stratum rollout earlier.json --expect both
```

The first check should pass. The second intentionally exits 2. On the recorded engine, the same three queries returned identical rankings even though the index came from an earlier revision. Open either JSON capture in the browser to inspect the paths. The local run records the commit it actually indexed. When testing a deployed service, collect the worker identity and results on the same serving route.

For your repository, substitute the two revisions and pass `--repo /path/to/repo` to the first two commands. By default, the planner takes up to 512 distinct public declaration names containing an underscore, 7–64 ASCII characters, from the base revision in sorted order. These queries exercise code search. For a representative workload, use `--queries terms.txt`, one term per line. The matcher uses Stratum’s literal prose and identifier queries. Each Git archive supplies package Python files up to 2 MB each and 64 MiB in total. SQLite FTS5 ranks paths, source and declarations with BM25 weights (1, 1, 1) or (3, 1, 4). Ties break by path. SQLite versions and repository attributes can affect the result.

Use `--depth 1` through `--depth 5` to control the number of ordered paths in each response. Compare `--errors 0` for exact matching with the default `--errors 1` for diagnosis with a conflicting reply. When the pool cannot separate two alternatives, the planner reports the limiting pair. Collect different queries or increase the depth.

### Use a different search engine

```sh
stratum select-probes examples/rollout/export.json --out selected.json
stratum rollout selected.json
```

The [synthetic pool](export.json) has four probes. The planner retains the first three. Each row contains four ordered result lists for the same query. The four columns must follow this order.

| Case | Indexed revision | Scorer label |
| --- | --- | --- |
| base | First | plain |
| scorer | First | weighted |
| index | Second | plain |
| both | Second | weighted |

Use real commit IDs for both snapshots and map the two scorer versions consistently to these labels. Freeze routing, data, permissions and tie breaking. Use the same stable, redacted document IDs across columns. The pool takes 1–512 unique query labels and up to five distinct IDs per result. Labels and IDs are printable ASCII of 1–240 characters. Keep the input below 4 MiB. Use private files in a trusted workspace. Exports may contain query terms, code paths and commit IDs.

1. Run the selected queries on the route under test. Keep the reference rankings unchanged. Fill `observed` in query order. An empty list means zero hits. A null entry means a missing response.
2. Record the build independently in `build`, for example `{"commit":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","scorer":"weighted"}` for the synthetic candidate. Never copy the expected revision into this field. If workers disagree or identities are unknown, leave it null.
3. Save as `observed.json`. Run `stratum rollout observed.json --expect both`. Use a different case name for a rollback or a staged release. The command exits 0 only for a complete, conflict-free match with agreeing build labels. Invalid input exits 1. Inconclusive or unexpected results exit 2. Omit `--expect` to examine a valid capture without gating. `--require-complete` is reserved for the separate v2 shard model.

The browser and CLI accept captures up to 1 MiB. The reference export and worker labels are trusted inputs. The tool cannot authenticate worker identity, detect a mislabeled deployment or prove that a result is relevant. An unmodeled build can look identical over the chosen probes.

### How many probes?

Two snapshots and two scorers yield six pairs of configurations. A query separates a pair if its ordered result lists differ. With one arbitrary incorrect reply, every pair must differ on at least three queries. Otherwise the same observation can be one edit away from both alternatives. Three differences suffice because one error leaves the other configuration at least two edits away.

A dynamic program tracks each pair’s separation count, capped at 1 or 3. It keeps the shortest query subset reaching each vector and breaks ties by input order. There are at most 4⁶ states. Repeated separation patterns need at most three copies. All claims of minimality apply only to the supplied query pool and matching rule.

| Rank depth | Fewest queries if clean | Fewest with one incorrect reply |
| --- | ---: | ---: |
| 1 | 2 | 6 |
| 2 | 2 | 4 |
| 3 | 1 | 3 |

Rebuild the example with `python examples/rollout/release.py` in a full checkout. The two pinned indexes included 144 and 195 files and 312 base queries. The experiment checked all 12 clean combinations of depth, scorer and revision. It then substituted one different answer from another profile at a time. All 122 substitutions retained the expected diagnosis but blocked a clean result. Some profiles share individual replies, so these cases are not independent.

A second control used 14 intervening first-parent commits, both scorers and three depths. In 36 of 84 comparisons the results were identical to a planned case. Another 40 conflicted on one reply and eight had no match within the error budget. Requiring the build label blocked all 84. These results concern one repository and these two weightings. They do not estimate real rollout failure rates.

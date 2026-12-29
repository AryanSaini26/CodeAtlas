# Check a search rollout

[Inspect the example](https://aryansaini.dev/stratum/rollout/). You have two routed top-five responses and a deployment that should have disabled a title bonus. Which shards could still be running the old scorer?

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

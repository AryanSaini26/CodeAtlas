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

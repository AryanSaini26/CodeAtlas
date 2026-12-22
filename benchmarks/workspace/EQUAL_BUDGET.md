# Which ten files should a developer open?

I rebuilt the pre-fix Python index for each issue and ran three rankings in one SQLite read transaction. Each gets **at most ten distinct files**. The score is the number of reports with at least one file from the reference change. All reports count, including those without an eligible target. This measures file retrieval, not completed repairs or developer time saved.

| Ranking | Verified (500) | Disjoint Lite (180) | Total (680) |
|---|---:|---:|---:|
| Weighted BM25 on the report | 427 | 151 | 578 |
| Five combined results, then text matches, then combined if needed | 441 | 152 | 593 |
| Combine title, body, identifiers and Python paths at all ranks | **445** | **157** | **602** |

The combined ranking gained 34 and lost 10 against BM25. On 475 reports without Python paths it found 411 matches vs 399. At rank one it still lost two net on the 340 Verified reports without a Python path. The extra depth helps developers willing to inspect a longer list. The mixed method differs from the earlier variable-length second look.

## Use it

Run from an installed checkout. The default still returns five results in explain mode. The limit flag includes per-file evidence. Compare mode shows all three rankings without requiring any gold labels.

```sh
export PYTHONPATH=src:tools
python tools/workspace_search.py --db /tmp/stratum-rank.db --limit 10 "unexpected retry in sync_state" .
python tools/workspace_search.py --db /tmp/stratum-rank.db --compare-ten "unexpected retry in sync_state" .
python benchmarks/workspace/equal_budget.py benchmarks/workspace/equal_budget.csv
```

## Rebuild

Install pyarrow and use Git with network access. The prepare step retrieves pinned SWE-bench Verified and Lite metadata, excluding overlapping Lite IDs. Use a new directory for mirrors. No source from the benchmark repositories is executed.

```sh
python benchmarks/workspace/verified.py prepare
python - <<'PY'
import json, subprocess
from pathlib import Path
queries = json.load(open("queries.json"))
for repo in sorted({row["repo"] for row in queries}):
    path = Path("mirrors") / repo.split("/")[-1]
    subprocess.run(["git", "init", "--bare", str(path)], check=True)
    refs = sorted({row["sha"] for row in queries if row["repo"] == repo})
    subprocess.run(["git", "-C", str(path), "fetch", "--depth=1", "--no-tags",
                    "https://github.com/"+repo+".git", *refs], check=True)
PY
python benchmarks/workspace/equal_budget.py queries.json mirrors 4 replay.csv
python benchmarks/workspace/equal_budget.py replay.csv
```

The verifier checks all IDs, revisions, groups, list sizes and first-five ranks against the previous run. Zero is a miss within the cap. MRR@10 averages reciprocal first-hit ranks, counting misses as zero. These datasets were previously inspected. Validate transfer on a fresh task set before claiming generalization.

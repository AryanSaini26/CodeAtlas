# What fits in the first response?

[50 pinned cases](later.csv) · [Per-method results](later-results.csv) · [Replay](later.py) · [Offline checks](check_later.py)

This pilot uses short public issue titles. A changed file is a proxy for where a person could look. A changed line in the response is a stronger proxy. Neither tells us how long a person would spend debugging.

## Paired observations

**Weighted BM25 placed a changed file first on 18 of 50 titles. Full and lean each did so on 17.** BM25 and full showed a changed line on the same 10 cases. Lean showed 9. A shorter response gave up one line hit and seven file hits across all returned leads. Keep the full profile as the default.

| Method | First file, all 50 | Any returned file | Changed line, 39 eligible | First visible ordinal, median among hits |
|---|---:|---:|---:|---:|
| Literal ripgrep | 12 | 22 | 7 | 41 |
| Last matching path | 0 | 0 | 0 | — |
| Weighted BM25 | 18 | 33 | 10 | 36 |
| CLI / full MCP | 17 | 32 | 10 | 36 |
| Lean MCP | 17 | 25 | 9 | 36 |

Only 42 titles had an eligible parent file. The eight remaining cases stay in the 50-title first-file denominator as zero hits for every method. Restricting to the 42 gives 18/42 for BM25 and 17/42 for full. No title resolved to a last local path. This set tells us nothing about that shortcut on a real traceback. See [the earlier disagreement cases](PATHS.md) for that comparison.

For first-file hits, full won 9 and lost 4 against literal search. It won zero and lost one against BM25. Among eligible line comparisons it won 6 and lost 3 against literal search, tied BM25 on all 39 and won one against lean. The individual 95% Wilson intervals for first-file hits are broad, 22.4–47.8% for full and 24.1–49.9% for BM25. They describe a binomial approximation, do not estimate the paired difference and ignore repository clustering.

| Method | Bytes p50 / p95 | Initial ms p50 / p95 | Repeat ms p50 / p95 |
|---|---:|---:|---:|
| Literal ripgrep | 8,157 / 8,190 | 94 / 397 | 88 / 374 |
| Last matching path | 27 / 27 | 71 / 230 | 71 / 256 |
| Weighted BM25 | 8,166 / 8,190 | 84 / 278 | 87 / 290 |
| CLI / full MCP | 8,156 / 8,188 | 390 / 1,113 | 332 / 1,193 |
| Lean MCP | 5,126 / 7,802 | 378 / 1,214 | 376 / 1,201 |

These are nearest-rank quantiles on a shared machine. The two diagnosis paths rebuild an index that also includes test files, search for possible references and assemble metadata. Lean then projects a smaller response. The timings include that work and exclude network or model latency. A separate replay ran concurrently during part of this measurement. The measured times do not establish a service-level guarantee or a speed advantage.

## What was frozen

The manifest identifies each issue, its linked merged PR, the first parent, the merge commit and a SHA-256 digest of the exact title. The issues were opened between March 2025 and December 2026. Each issue predates the corresponding PR. Titles can be edited after filing. The digest freezes the version observed for this run.

This is a convenience sample. We started from recent merged PRs with “fix” in their title and an explicit issue reference in the description. We located their commits in the first-parent history, kept unique issue links and alternated across projects with available history. The resulting cases include pydantic-settings (16), Poetry (12), Pydantic (11), tox (9) and Click (2). Pydantic and pydantic-settings account for more than half the sample.

During a pilot pass we found 13 issue or revision overlaps with earlier fixtures. We replaced those cases using the same candidate pool before the final replay. We also fixed a split-window bug that could show the second excerpt instead of the one containing the primary line. The baseline packets now preserve the ranked paths even if the first excerpt fills the available space. No ranking weights or thresholds were fitted on these titles. This is a new, disjoint fixture relative to the checked archives. Some titles were seen while debugging the harness. Treat the numbers as exploratory.

## Method

1. For each method, read only the first parent’s Python package sources with the same eligibility rules. The only query is the issue title. Read no issue body, PR title, patch, future file or label during retrieval. The code in each target repository stays unexecuted.
2. Cap the entire result at 8,192 UTF-8 bytes including metadata. Literal search uses the existing [one-term ripgrep control](PATHS.md). Last path takes local matches in reverse mention order. Weighted BM25 uses the existing SQLite FTS5 ranker. Each returns up to five paths and uses the same syntax-aware excerpt selector. One literal query is a weak approximation to a single editor search. It cannot represent iterative human navigation.
3. Full runs the same packet builder used by the CLI and default MCP diagnosis, once per attempt. Lean runs that builder and the five-tool server’s two-lead projection. It may drop secondary windows and caller hints. These are code paths with pinned revisions, excluding client startup, MCP transport, schema downloads and model calls.
4. Require byte-identical first and repeat packets for every method. Rotate the starting method across cases. Both calls build a new in-memory index. The repeat can benefit from the operating system’s file cache. No filesystem caches were purged. This is neither a true cold boot nor a persistent warm-index benchmark.
5. After all five methods finish, compare with the PR diff. Score modified or deleted paths present in the package index. New files cannot be retrieved before they exist. A line hit requires an exact excerpt from the parent containing a nonblank removed or replaced line. The first such line’s position across displayed source lines is `first_line`. Zero means no hit. This excludes JSON, metadata and any test selector. `rank` is one-based with zero for a miss.

## Reproduce

Run the offline checks from a checkout with Python 3.11 or later.

```sh
python benchmarks/workspace/check_later.py
```

For a full replay, install the checkout with the MCP extra. Have Git, ripgrep and an authenticated GitHub CLI available for public issue metadata. The following preparation step reads the current public titles and creates source mirrors without checking out or importing their code. It stops if a title has changed. Keep those mirrors and titles outside this repository.

```sh
python -m pip install '.[mcp]'
python - <<'PY'
import csv, hashlib, json, subprocess
from pathlib import Path

root = Path("../stratum-mirrors")
root.mkdir(exist_ok=True)
titles = {}
with Path("benchmarks/workspace/later.csv").open() as stream:
    for row in csv.DictReader(stream):
        repo, issue = row["repo"], row["issue"]
        mirror = root / repo.split("/")[1]
        if not mirror.exists():
            subprocess.run(["git", "clone", "--no-checkout", "--no-tags",
                            f"https://github.com/{repo}.git", mirror], check=True)
        response = subprocess.check_output(["gh", "api", f"repos/{repo}/issues/{issue}"])
        title = json.loads(response)["title"]
        assert hashlib.sha256(title.encode()).hexdigest() == row["title_sha256"], (repo, issue)
        titles[repo + "#" + issue] = title
(root / "titles.json").write_text(json.dumps(titles))
PY
PYTHONPATH=src:tools python benchmarks/workspace/later.py ../stratum-mirrors/titles.json ../stratum-mirrors ../replay.csv
cut -d, -f1-9 benchmarks/workspace/later-results.csv > ../expected.csv
cut -d, -f1-9 ../replay.csv | diff -u ../expected.csv -
```

The recorded run used Python 3.12.16, SQLite 3.55.0, Git 2.56.1 and ripgrep 15.2.0. Compare timings separately. Versions, machine load and cache state affect them. A full trial would record the first *human-confirmed* useful line, repeated searches, client-specific token records and successful repairs. See the [field protocol](../../docs/field-trial.md) and [schema measurements](../../docs/mcp-tools.md).

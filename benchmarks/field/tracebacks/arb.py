"""Run on ARB v2_trace2code. Only query JSON and corpus text reach retrieval."""

import argparse
import json
import sqlite3
import statistics
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from agent_retrieval_bench import baseline as arb

from codeatlas.investigation.issue_search import _ranks
from codeatlas.investigation.workspace_search import build


def read(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def evaluate(root, *, file_only=False):
    manifest = read(root / "corpus/v2_trace2code/corpus_manifest.jsonl")
    samples = read(root / "benchmark/v2_trace2code/samples.jsonl")
    if len(samples) != 101 or len(manifest) != 98:
        raise ValueError("Expected the complete ARB v2_trace2code release")
    outputs = []
    for record in manifest:
        sha = record["base_commit"]
        repo = record["repo"]
        path = root / Path(record["chunks_path"]).relative_to("data")
        corpus = defaultdict(list)
        for chunk in read(path):
            if not file_only or chunk["kind"] == "file":
                corpus[chunk["path"]].append(chunk["text"])
        if len(corpus) != record["file_count"]:
            raise ValueError(f"Missing files in {repo} at {sha}")
        with closing(sqlite3.connect(":memory:")) as db:
            build(db, sha, ((p, "\n".join(parts).encode()) for p, parts in corpus.items()))
            for s in samples:
                if (repo, sha) != (s["repo"], s["base_commit"]):
                    continue
                query = arb.query_text_for_eval(s)
                if arb.query_has_leakage(s, query):
                    raise ValueError("Rejected query")
                fused, body, _ = _ranks(db, sha, query)
                # Score after retrieval. No gold-dependent filtering or tuning.
                gold = set(arb.target_gold_files(s))
                assert gold and gold.issubset(corpus)
                for method, paths in [("stratum", fused), ("body", body)]:
                    outputs.append(
                        dict(
                            id=s["id"],
                            repo=repo,
                            method=method,
                            paths=paths[:20],
                            recall5=arb.recall_at(gold, paths, 5),
                            recall20=arb.recall_at(gold, paths, 20),
                            mrr20=arb.reciprocal_rank(gold, paths[:20]),
                        )
                    )
    assert len(outputs) == 202 and len({r["id"] for r in outputs}) == 101
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--file-only", action="store_true", help="Index only kind=file chunks")
    args = parser.parse_args()
    results = evaluate(args.root, file_only=args.file_only)
    args.output.write_text(
        "".join(
            json.dumps(r, sort_keys=True) + "\n"
            for r in sorted(results, key=lambda row: (row["id"], row["method"]))
        )
    )
    for method in ("stratum", "body"):
        for label, allowed in [("all", None), ("Python", {"pallets/click", "pytest-dev/pytest"})]:
            subset = [
                r
                for r in results
                if r["method"] == method and (allowed is None or r["repo"] in allowed)
            ]
            print(
                method,
                label,
                len(subset),
                {
                    key: round(statistics.mean(r[key] for r in subset), 4)
                    for key in ("recall5", "recall20", "mrr20")
                },
            )

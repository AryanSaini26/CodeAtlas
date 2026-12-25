"""Frozen cookbook challenge. Never import or execute the target checkout."""

import hashlib
import json
import statistics
import subprocess
import tempfile
from pathlib import Path

from measure import HERE, bind_gold, measure

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer
from codeatlas.search.embeddings import SemanticIndex


def main():
    manifest = (HERE / "cookbook.json").read_bytes()
    spec = json.loads(manifest)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cpython"
        path.mkdir()
        for args in (["init", "-q"], ["sparse-checkout", "set", "Lib/logging"],
                     ["fetch", "-q", "--depth=1", "--filter=blob:none",
                      "https://github.com/python/cpython.git", spec["commit"]],
                     ["checkout", "--quiet", "--detach", spec["commit"]]):
            subprocess.run(["git", *args], cwd=path, check=True, timeout=180)
        assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path,
                                       text=True).strip() == spec["commit"]
        store = GraphStore()
        try:
            RepoIndexer(CodeAtlasConfig.find_and_load(path), store).index_full(resolve=False)
            idx = SemanticIndex()
            assert idx.build_from_store(store) and idx.search("source", store, limit=1)
            for i, case in enumerate(spec["queries"]):
                gold = {}
                for t in case["targets"]:
                    module, _, name = t.partition(".")
                    if module not in ("config", "handlers"):
                        module, name = "__init__", t
                    gold.update(bind_gold(path, dict(id=str(i), expected_symbols=[name],
                                                     expected_files=[f"Lib/logging/{module}.py"])))
                task = dict(id=f"cookbook-{case['section']}", repo="cpython",
                            query=case["query"], k=10)
                variants = ["hybrid", "definitions"]
                for method in (variants[::-1] if i % 2 else variants):
                    rows.append(measure(store, idx, task, method, "cookbook", gold))
        finally:
            store.close()
    scores = {}
    for method in variants:
        part = [r for r in rows if r["variant"] == method]
        scores[method] = {r["id"]: r["recall"] for r in part}
        assert len(scores[method]) == len(spec["queries"])
        print("COOKBOOK", method, len(part), "recall", statistics.mean(scores[method].values()),
              "median_ms", statistics.median(r["ms"] for r in part))
    for key, base in scores["hybrid"].items():
        new = scores["definitions"][key]
        print("PAIRED", key, base, new, "win" if new > base else "loss" if new < base else "tie")
    output = dict(manifest_sha256=hashlib.sha256(manifest).hexdigest(), results=rows)
    Path("cookbook-results.json").write_text(json.dumps(output, indent=2))
    for row in rows:
        print("AUDITROW", json.dumps(row))


if __name__ == "__main__":
    main()

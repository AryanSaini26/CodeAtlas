"""Evaluate pinned trees without importing or executing the third-party packages."""
import ast
import base64
import hashlib
import json
import math
import statistics
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

from codeatlas.agent_context import build_context_pack
from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer
from codeatlas.search.embeddings import SemanticIndex

HERE = Path(__file__).resolve().parent
EXTRA = {
    "flask": ("flask", "49943b5a94413a530761350f04e896f76e8d620e"),
    "jinja": ("jinja2", "b09c8735acaa4c2672efd24a254c417c161c0ded"),
}


def checkout(root, spec):
    dest = root / spec["name"]
    subprocess.run(["git", "init", "-q", str(dest)], check=True)
    for args in (["fetch", "-q", "--depth=1", spec["url"], spec["commit"]],
                 ["checkout", "--quiet", "--detach", spec["commit"]]):
        subprocess.run(["git", *args], cwd=dest, check=True, timeout=150)
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip() == spec["commit"]
    return dest


def sources():
    tasks = json.loads((HERE.parent / "oss-eval-suite.json").read_text())["tasks"]
    specs = json.loads((HERE.parent / "repos.lock.yml").read_text())["repos"]
    for repo, pairs in json.loads((HERE / "heldout.json").read_text()).items():
        package, commit = EXTRA[repo]
        specs.append(dict(name=repo, url=f"https://github.com/pallets/{repo}.git", commit=commit))
        for i, (query, module, symbol) in enumerate(pairs):
            tasks.append(dict(id=f"{repo}-{i:02}", repo=repo, query=query, k=10,
                              expected_symbols=[symbol], expected_files=[f"src/{package}/{module}.py"],
                              task_type="transfer"))
    return specs, tasks


def declared_names(tree, prefix=""):
    for child in ast.iter_child_nodes(tree):
        if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            key = prefix + child.name
            yield key
            yield from declared_names(child, key + ".")
        else:
            yield from declared_names(child, prefix)


def bind_gold(root, task):
    # Check the labels against the pinned tree. The Click methods are inherited.
    expected = task["expected_symbols"]
    if task["id"] == "click-deps-013":
        expected = ["Parameter.handle_parse_result", "Parameter.shell_complete"]
    files = {p: set(declared_names(ast.parse((root / p).read_text())))
             for p in task["expected_files"]}
    pairs = {name: [p for p in files if name in files[p]] for name in expected}
    if not all(pairs.values()):
        raise ValueError(f"Unresolved labels in {task['id']}: {pairs}")
    return pairs


def measure(store, index, task, variant, world, gold):
    mode = "fts" if variant == "fts" else "hybrid"
    start = time.perf_counter()
    pack = build_context_pack(store, task["query"], budget_tokens=2000, limit=task["k"],
                              mode=mode, semantic_index=index, definitions_first=variant in
                              ("definitions", "graph"), expand_graph=variant == "graph")
    ms = (time.perf_counter() - start) * 1000
    if pack["mode_effective"] != mode:
        raise RuntimeError(f"Expected {mode}, received {pack['mode_effective']}")
    hits = [h["symbol"] for h in pack["results"]]
    if pack["estimated_tokens"] > 2000:
        raise RuntimeError("Context exceeded the comparison budget")
    matches = [
        any(h["qualified_name"] == name and h["kind"] != "import"
            and any(h["file"].endswith("/" + p) for p in paths) for h in hits)
        for name, paths in gold.items()
    ]
    return dict(id=task["id"], group=world, variant=variant, effective=mode, gold=gold,
                recall=round(sum(matches)/len(matches), 6), ms=round(ms, 3),
                tokens=pack["estimated_tokens"],
                hits=[[h["qualified_name"],h["file"].split("/"+task["repo"]+"/",1)[-1],h["kind"]]
                      for h in hits])


def main():
    specs, tasks = sources()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for spec in specs:
            name = spec["name"]
            path = checkout(Path(tmp), spec)
            store = GraphStore()
            try:
                config = CodeAtlasConfig.find_and_load(path)
                RepoIndexer(config, store).index_full(resolve=False)
                idx = SemanticIndex()
                if not idx.build_from_store(store) or not idx.search("source",store,limit=1):
                    raise RuntimeError("A working semantic index is required")
                print("INDEX",name,store.get_stats(),flush=True)
                for i,task in enumerate(t for t in tasks if t["repo"] == name):
                    group = ("unseen" if name in EXTRA else
                             "lookup" if task["task_type"]=="symbol_lookup" else "complex")
                    gold = bind_gold(path, task)
                    variants = ["fts","hybrid","definitions","graph"]
                    for m in variants[i%4:]+variants[:i%4]:
                        rows.append(measure(store,idx,task,m,group,gold))
            finally:
                store.close()
    assert len(rows) == 260
    for group in ("lookup", "complex", "unseen"):
        for m in variants:
            obs=[r for r in rows if r["variant"]==m and r["group"]==group]
            times=sorted(r["ms"] for r in obs)
            print("TRANSFER",group,m,len(obs),
                  "recall",round(statistics.mean(r["recall"] for r in obs),5),
                  "median_ms",round(statistics.median(times),2),
                  "p95_ms",times[math.ceil(.95*len(times))-1],
                  "mean_tokens",round(statistics.mean(r["tokens"] for r in obs),1))
    data=json.dumps({"specs":specs,"results":rows},separators=(",",":")).encode()
    Path("transfer.json").write_bytes(data)
    print("RESULT_DIGEST",hashlib.sha256(data).hexdigest())
    payload=base64.b64encode(zlib.compress(data)).decode()
    for offset in range(0,len(payload),3000):
        print("RESULT_PART",payload[offset:offset+3000])


if __name__ == "__main__":
    main()

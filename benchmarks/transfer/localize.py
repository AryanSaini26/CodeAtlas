"""Replay fix subjects against each unmodified parent. Never import the sampled packages."""
import ast
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from codeatlas.graph.store import GraphStore
from codeatlas.models import FileInfo, ParseResult, Symbol
from codeatlas.search.localize import rank_files
from codeatlas.search.prose import search_prose

SOURCES = [
  [
    "pallets/click",
    "656c391b60c93f2cb052967f7e9c66a8d678900d",
    "src/click"
  ],
  [
    "psf/requests",
    "76dfda3dbbe33933fa68700320ad889a3b97aa6a",
    "src/requests requests"
  ],
  [
    "encode/httpx",
    "e347fb5e93b91f7cf63a575f595f33db8d90fe20",
    "httpx"
  ],
  [
    "Textualize/rich",
    "7d1483398facc2a90e7dd247cf5a355980fb2d97",
    "rich"
  ],
  [
    "pytest-dev/pytest",
    "d97ba6e2ada75abc22858565c50382edb20fd792",
    "src/_pytest"
  ],
  [
    "pydantic/pydantic",
    "779f9c03144d2732b0d7ec792b6a6507525ae098",
    "pydantic"
  ]
]
VALIDATION = [["pallets/werkzeug","0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f","src/werkzeug werkzeug"],["Kludex/starlette","a82d6354056b4a4e6454d95868677077b7fbb60d","starlette"],["python-pillow/Pillow","595c04d26dc883d718acfa282b715fae276132c7","src/PIL PIL"],["pallets/jinja","b09c8735acaa4c2672efd24a254c417c161c0ded","src/jinja2 jinja2"],["pallets/flask","49943b5a94413a530761350f04e896f76e8d620e","src/flask flask"],["sphinx-doc/sphinx","456bf308c6fdf530a7f3e03098462470381bca93","sphinx"]]
FINAL = [["urllib3/urllib3","2cb4be9effbdb919d95b20b7142d71826f5d103b","src/urllib3 urllib3"],["psf/black","c518f0f3ee40638905451910a193891d7d969e77","src/black"],["python-attrs/attrs","89350d09c3756e115917cf5c472cdb1313a239fd","src/attr attr"],["tox-dev/tox","2e7c94380e759dd8f5fddf96890d1e46eea3ac38","src/tox tox"],["tqdm/tqdm","58cfdc637a73d96aa9b0869438727e6eb1e47585","tqdm"],["pypa/pip","4a58567566995695d5b3ca5c7699316cc92a30c0","src/pip/_internal"]]
N = 20


def git(folder, *args):
    return subprocess.check_output(["git", *args], cwd=folder, timeout=240)


def subjects(root, directory):
    history = git(root, "log", "--no-merges", "--format=%H %P %s", "FETCH_HEAD",
                  "--", *directory.split()).decode(errors="replace")
    for entry in history.splitlines():
        fields = entry.split(" ", 2)
        if len(fields) != 3 or len(fields[1]) != 40:
            continue
        commit, parent, subject = fields
        if not re.search(r"\bfix(?:es|ed|ing)?\b", subject.lower()):
            continue
        query = re.sub(r"\s*\(#\d+\)$", "", subject).strip()
        changed = git(root, "diff", "--no-renames", "--diff-filter=M", "--name-only",
                      parent, commit, "--", *directory.split()).decode().splitlines()
        target = sorted(p for p in changed if p.endswith(".py"))
        if target:
            yield commit, parent, query, target


def parse(path, raw):
    text = raw.decode(errors="replace")
    info = FileInfo(path=path, language="python", content_hash=hashlib.sha256(raw).hexdigest())
    symbols = []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return ParseResult(file_info=info, symbols=[])
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            cls = isinstance(node, ast.ClassDef)
            span = {"start": {"line": node.lineno-1, "column": node.col_offset},
                    "end": {"line": node.end_lineno-1, "column": node.end_col_offset}}
            symbols.append(Symbol(
                id=f"{path}::{node.name}@{node.lineno}", name=node.name,
                qualified_name=node.name, file_path=path, language="python", span=span,
                kind="class" if cls else "function",
                docstring=ast.get_docstring(node) or "",
                signature=node.name if cls else f"{node.name}({ast.unparse(node.args)})",
            ))
    info.symbol_count = len(symbols)
    return ParseResult(file_info=info, symbols=symbols)


def measure(root, repo, directory):
    cache = {}
    for commit, parent, query, target in subjects(root, directory):
        listing = git(root, "ls-tree", "-r", parent, "--", *directory.split()).decode().splitlines()
        files = []
        for line in listing:
            if not line.endswith(".py"):
                continue
            meta, path = line.split("\t", 1)
            blob = meta.split()[2]
            if (path, blob) not in cache:
                cache[path, blob] = parse(path, git(root, "cat-file", "blob", blob))
            files.append(cache[path, blob])
        store = GraphStore()
        try:
            store.upsert_batch(files)
            start = perf_counter_ns()
            hits = search_prose(store, query, limit=100, kind_filter=["function", "method", "class"])
            ranked = [m.file for m in rank_files(query, hits, 5)]
            micros = (perf_counter_ns() - start) // 1000
            baseline = list(dict.fromkeys(m.file_path for m in hits))[:5]
            assert set(ranked) == set(baseline)
            assert set(target) <= {f.file_info.path for f in files}
            yield dict(repo=repo, commit=commit, parent=parent, query=query, changed=target,
                       files=len(files), baseline=baseline, ranked=ranked, us=micros)
        finally:
            store.close()


def summarize(rows):
    stats = {"n": len(rows), "median_files": median(r["files"] for r in rows)}
    for key in ["baseline", "ranked"]:
        for k in (1, 5):
            stats[key + str(k)] = sum(
                bool(set(r["changed"]) & set(r[key][:k])) for r in rows
            )
    stats["p95_us"] = sorted(r["us"] for r in rows)[math.ceil(len(rows)*.95)-1]
    return stats


def main():
    all_rows = []
    for repo, revision, package in SOURCES + VALIDATION + FINAL:
        with tempfile.TemporaryDirectory() as tmp:
            git(tmp, "init", "-q")
            git(tmp, "fetch", "-q", "--no-tags", "https://github.com/" + repo + ".git", revision)
            rows = []
            for r in measure(tmp, repo, package):
                rows.append(r)
                print("TRACE", json.dumps(r), flush=True)
                if len(rows) == N:
                    break
            assert len(rows) == N
            print("FILES", repo, json.dumps(summarize(rows)), flush=True)
            all_rows.extend(rows)
    print("FILES", "development", json.dumps(summarize(all_rows[:N*len(SOURCES)])))
    print("FILES", "validation", json.dumps(summarize(all_rows[N*len(SOURCES):N*(len(SOURCES)+len(VALIDATION))])))
    print("FILES", "final", json.dumps(summarize(all_rows[-N*len(FINAL):])))
    print("FILES", "all", json.dumps(summarize(all_rows)))
    expected = json.loads(Path(__file__).with_name("location-ranks.json").read_text())
    assert len(expected) == len(all_rows) == 360
    for row, (repo, sha, before, after, _) in zip(all_rows, expected, strict=True):
        assert (repo, sha) == (row["repo"], row["commit"])
        for key, expected_rank in (("baseline", before), ("ranked", after)):
            rank = next((i for i, p in enumerate(row[key], 1) if p in row["changed"]), 0)
            assert rank == expected_rank, (repo, sha, key, rank, expected_rank)
    Path("localization.json").write_text(json.dumps(all_rows, indent=2) + "\n")


if __name__ == "__main__":
    main()

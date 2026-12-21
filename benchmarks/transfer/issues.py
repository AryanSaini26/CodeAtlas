"""Frozen issue-only evaluation. Read pre-fix source as data, never execute it."""
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import pyarrow.parquet as pq
from localize import GraphStore, parse

from codeatlas.search.localize import locate_files
from codeatlas.search.prose import prose_query

# Excludes every repository in the old 18-repository localization study.
HOLDOUT = ("astropy/astropy", "django/django", "mwaskom/seaborn",
           "pylint-dev/pylint", "pydata/xarray", "scikit-learn/scikit-learn")
BASE = "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite/"
N = 10


def download(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "100", url])


def source_paths(row):
    return {p for p in re.findall(r"^--- a/(.+\.py)$", row["patch"], re.M) if valid(p)}


def valid(path):
    parts = path.split("/")
    return (path.endswith(".py") and not {"tests", "test", "testing", "docs"} & set(parts)
            and not parts[-1].startswith("test_") and len(parts) > 1)


def evaluate(row):
    repo, rev = row["repo"], row["base_commit"]
    assert repo in HOLDOUT and re.fullmatch("[a-f0-9]{40}", rev)
    query = row["problem_statement"].strip().splitlines()[0].strip()[:4096]
    raw = download(f"https://codeload.github.com/{repo}/tar.gz/{rev}")
    docs = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for entry in archive:
            rel = entry.name.partition("/")[2]
            if entry.isfile() and valid(rel):
                docs[rel] = archive.extractfile(entry).read()
    store = GraphStore()
    lex = sqlite3.connect(":memory:")
    try:
        lex.execute("CREATE VIRTUAL TABLE src USING fts5(path, body)")
        lex.executemany("INSERT INTO src VALUES (?,?)",
                        ((k, v.decode(errors="replace")) for k, v in sorted(docs.items())))
        baseline = [p for p, in lex.execute(
            "SELECT path FROM src WHERE src MATCH ? ORDER BY rank, path LIMIT 5",
            (prose_query(query),))] if prose_query(query) else []
        store.upsert_batch([parse(p, v) for p, v in sorted(docs.items())])
        ranked = [x.file for x in locate_files(store, query)]
        # Derive labels only after both lists are frozen.
        changed = source_paths(row)
        return dict(instance=row["instance_id"], revision=rev, files=len(docs),
                    issue_sha256=hashlib.sha256(query.encode()).hexdigest(),
                    targets=sorted(changed), lexical=baseline, symbols=ranked)
    finally:
        store.close()
        lex.close()


def main():
    meta = json.loads(download("https://huggingface.co/api/datasets/princeton-nlp/SWE-bench_Lite"))
    pin = Path(__file__).with_name("issue-run.json")
    rev = json.loads(pin.read_text())["dataset"] if pin.exists() else meta["sha"]
    shards = sorted(f["rfilename"] for f in meta["siblings"]
                    if "test" in f["rfilename"] and f["rfilename"].endswith(".parquet"))
    assert shards, meta["siblings"]
    rows = []
    for shard in shards:
        data = download(BASE + f"resolve/{rev}/{shard}")
        rows.extend(pq.read_table(io.BytesIO(data)).to_pylist())
    assert len(rows) == 300
    print("DATASET", rev, flush=True)
    for repo in HOLDOUT:
        # No outcome filters. A non-source change counts as a miss.
        group = sorted((r for r in rows if r["repo"] == repo), key=lambda r:r["instance_id"])[:N]
        assert group, repo
        for r in group:
            print("ISSUE", json.dumps(evaluate(r)), flush=True)


if __name__ == "__main__":
    main()

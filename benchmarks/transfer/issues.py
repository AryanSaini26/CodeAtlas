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
from codeatlas.search.source import rank_source

# Excludes every repository in the old 18-repository localization study.
HOLDOUT = (
    "astropy/astropy",
    "django/django",
    "mwaskom/seaborn",
    "pylint-dev/pylint",
    "pydata/xarray",
    "scikit-learn/scikit-learn",
)
BASE = "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite/"
N = 10


def download(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "100", url])


def source_paths(row):
    return {p for p in re.findall(r"^--- a/(.+\.py)$", row["patch"], re.M) if valid(p)}


def valid(path):
    parts = path.split("/")
    return (
        path.endswith(".py")
        and not {"tests", "test", "testing", "docs"} & set(parts)
        and not parts[-1].startswith("test_")
        and len(parts) > 1
    )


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
        lex.executemany(
            "INSERT INTO src VALUES (?,?)",
            ((k, v.decode(errors="replace")) for k, v in sorted(docs.items())),
        )
        baseline = (
            [
                p
                for (p,) in lex.execute(
                    "SELECT path FROM src WHERE src MATCH ? ORDER BY rank, path LIMIT 5",
                    (prose_query(query),),
                )
            ]
            if prose_query(query)
            else []
        )
        store.upsert_batch([parse(p, v) for p, v in sorted(docs.items())])
        ranked = [x.file for x in locate_files(store, query)]
        enhanced = rank_source(sorted(docs.items()), query)
        # Derive labels only after both lists are frozen.
        changed = source_paths(row)
        return dict(
            instance=row["instance_id"],
            revision=rev,
            files=len(docs),
            issue_sha256=hashlib.sha256(query.encode()).hexdigest(),
            targets=sorted(changed),
            lexical=baseline,
            symbols=ranked,
            enhanced=enhanced,
        )
    finally:
        store.close()
        lex.close()


def main():
    import sys

    verified = "--verified" in sys.argv
    label = "SWE-bench_Verified" if verified else "SWE-bench_Lite"
    exclude = set()
    if verified:
        lite = json.loads(
            download("https://huggingface.co/api/datasets/princeton-nlp/SWE-bench_Lite")
        )
        for item in lite["siblings"]:
            path = item["rfilename"]
            if "test" in path and path.endswith(".parquet"):
                blob = download(BASE + "resolve/6ec7bb89b9342f664a54a6e0a6ea6501d3437cc2/" + path)
                exclude.update(
                    pq.read_table(io.BytesIO(blob), columns=["instance_id"])[
                        "instance_id"
                    ].to_pylist()
                )
        assert len(exclude) == 300
    meta = json.loads(download("https://huggingface.co/api/datasets/princeton-nlp/" + label))
    pin = Path(__file__).with_name("verified-run.json" if verified else "issue-run.json")
    rev = json.loads(pin.read_text())["dataset"] if pin.exists() else meta["sha"]
    shards = sorted(
        f["rfilename"]
        for f in meta["siblings"]
        if "test" in f["rfilename"] and f["rfilename"].endswith(".parquet")
    )
    assert shards, meta["siblings"]
    rows = []
    for shard in shards:
        data = download(BASE.replace("SWE-bench_Lite", label) + f"resolve/{rev}/{shard}")
        rows.extend(pq.read_table(io.BytesIO(data)).to_pylist())
    assert len(rows) == (500 if verified else 300)
    print("DATASET", rev, flush=True)
    for repo in HOLDOUT:
        # No outcome filters. A non-source change counts as a miss.
        group = sorted(
            (r for r in rows if r["repo"] == repo and r["instance_id"] not in exclude),
            key=lambda r: r["instance_id"],
        )[:N]
        if not group:
            print("NO_NEW_ISSUES", repo, flush=True)
        for r in group:
            print("ISSUE", json.dumps(evaluate(r)), flush=True)


if __name__ == "__main__":
    main()

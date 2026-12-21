"""One query per Verified issue at its actual base SHA. No imports of target code."""

import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

import pyarrow.parquet as pq
from workspace_search import build, package_source, search, snapshot

DATA = "c104f840cc67f8b6eec6f759ebc8b2693d585d4a"
URL = "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/"
REPOS = ["astropy/astropy","django/django","matplotlib/matplotlib","mwaskom/seaborn",
         "pallets/flask","psf/requests","pydata/xarray","pylint-dev/pylint","pytest-dev/pytest",
         "scikit-learn/scikit-learn","sphinx-doc/sphinx","sympy/sympy"]
METRICS = ["lexical", "source", "graph"]


def download(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "6", "--max-time", "120", url])


def prepare():
    info = json.loads(download(URL.replace("/datasets/","/api/datasets/")+"revision/"+DATA))
    assert info["sha"] == DATA
    rows = []
    for item in info["siblings"]:
        path = item["rfilename"]
        if "test" in path and path.endswith(".parquet"):
            raw = download(URL+"resolve/"+DATA+"/"+path)
            for r in pq.read_table(io.BytesIO(raw)).to_pylist():
                repo, sha = r["repo"], r["base_commit"]
                assert repo in REPOS and re.fullmatch("[0-9a-f]{40}", sha)
                gold = sorted({p for p in re.findall(r"^--- a/(.+\.py)$", r["patch"], re.M)
                               if package_source(p)})
                title = r["problem_statement"].strip().splitlines()[0][:4096]
                rows.append(dict(repo=repo,sha=sha,issue=r["instance_id"],title=title,gold=gold))
    assert len(rows) == len({r["issue"] for r in rows}) == 500
    Path("queries.json").write_text(json.dumps(sorted(rows,key=lambda r:r["issue"])))


def shard(lane):
    records = json.loads(Path("queries.json").read_text())
    results = []
    # Django spans four lanes. Other projects have one clone each.
    for repo in REPOS:
        cases = [r for r in records if r["repo"]==repo]
        if repo=="django/django":
            cases = cases[lane::4] if lane<4 else []
        elif lane != 4 + REPOS.index(repo) % 6:
            continue
        if not cases:
            continue
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/"base.git"
            subprocess.run(["git","clone","-q","--bare","--no-tags","--single-branch",
                            "https://github.com/"+repo+".git", root],check=True,timeout=600)
            for row in cases:
                sha = row["sha"]
                if subprocess.call(["git","cat-file","-e",sha],cwd=root):
                    subprocess.run(["git","fetch","-q","--no-tags","--depth=1","origin",sha],
                                   cwd=root,check=True)
                with closing(sqlite3.connect(":memory:")) as db:
                    build(db,sha,snapshot(root,sha))
                    predictions = search(db,sha,row["title"])
                del row["title"]
                row.update(predictions)
                results.append(row)
                if len(results)%20==0:
                    print("processed",len(results),flush=True)
    Path(f"ranking-{lane}.json").write_text(json.dumps(results))


def score():
    rows = sum([json.loads(Path(f"ranking-{i}.json").read_text()) for i in range(10)], [])
    assert len(rows)==len({r["issue"] for r in rows})==500
    old=set()
    for file in ("verified-run", "issue-run"):
        old.update(r["instance"] for r in json.loads(
            Path(f"benchmarks/transfer/{file}.json").read_text())["rows"])
    for name, group in [("all",rows),("disjoint",[r for r in rows if r["issue"] not in old])]:
        totals=Counter()
        for r in group:
            truth=set(r["gold"])
            hits={k:bool(truth.intersection(r[k])) for k in METRICS}
            for k in METRICS:
                totals[k+"_5"]+=int(hits[k])
                totals[k+"_1"]+=int(bool(truth.intersection(r[k][:1])))
            totals["no_package_target"]+=int(not truth)
            totals["wins"]+=int(hits["graph"] and not hits["source"])
            totals["losses"]+=int(hits["source"] and not hits["graph"])
        print("RANK",name,len(group),dict(totals))
    Path("rankings.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="prepare":
        prepare()
    elif mode=="score":
        score()
    else:
        shard(int(mode))

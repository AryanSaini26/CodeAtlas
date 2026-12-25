"""One query per Verified issue at its actual base SHA. No imports of target code."""

import csv
import io
import json
import random
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

import pyarrow.parquet as pq
from issue_search import PATH, locate
from workspace_search import build, package_source, search, snapshot

DATA = "c104f840cc67f8b6eec6f759ebc8b2693d585d4a"
URL = "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/"
REPOS = ["astropy/astropy","django/django","matplotlib/matplotlib","mwaskom/seaborn",
         "pallets/flask","psf/requests","pydata/xarray","pylint-dev/pylint","pytest-dev/pytest",
         "scikit-learn/scikit-learn","sphinx-doc/sphinx","sympy/sympy"]
METRICS = ["lexical", "source", "graph"]


def download(url):
    return subprocess.check_output(["curl", "-fsSL", "--retry", "6", "--max-time", "120", url])


def load_cases(lite, *, include_patch=False):
    if lite:
        base = "https://huggingface.co/datasets/SWE-bench/SWE-bench_Lite/"
        revision = "b0dde1093fe417d83b7184254edf8199c1f0dff5"
    else:
        base, revision = URL, DATA
    info = json.loads(download(base.replace("/datasets/","/api/datasets/")+"revision/"+revision))
    assert info["sha"] == revision
    rows = []
    for item in info["siblings"]:
        path = item["rfilename"]
        if "test" in path and path.endswith(".parquet"):
            raw = download(base+"resolve/"+revision+"/"+path)
            for r in pq.read_table(io.BytesIO(raw)).to_pylist():
                repo, sha = r["repo"], r["base_commit"]
                assert repo in REPOS and re.fullmatch("[0-9a-f]{40}", sha)
                gold = sorted({p for p in re.findall(r"^--- a/(.+\.py)$", r["patch"], re.M)
                               if package_source(p)})
                title = r["problem_statement"].strip().splitlines()[0][:4096]
                rows.append(dict(repo=repo,sha=sha,issue=r["instance_id"],title=title,gold=gold,body=r["problem_statement"][:16384]))
                if include_patch:
                    rows[-1]["patch"] = r["patch"]
    assert len(rows) == len({r["issue"] for r in rows}) == (300 if lite else 500)
    return rows


def prepare(*, include_patch=False):
    rows = load_cases(False, include_patch=include_patch)
    known = {r["issue"] for r in rows}
    for name in ("issue-run", "verified-run", "cli-replay"):
        known.update(r["instance"] for r in json.loads(
            Path(f"benchmarks/transfer/{name}.json").read_text())["rows"])
    for r in rows:
        r["group"] = "verified"
    for r in load_cases(True, include_patch=include_patch):
        if r["issue"] not in known:
            r["group"] = "transfer"
            rows.append(r)
    print("TRANSFER cases",len(rows)-500)
    Path("queries-patches.json" if include_patch else "queries.json").write_text(json.dumps(sorted(rows,key=lambda r:r["issue"])))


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
                    body = row.pop("body")
                    row["explicit_path"] = bool(PATH.search(body.strip()[:16384]))
                    predictions["fused"] = [x["path"] for x in locate(db,sha,body)]
                    predictions["body"] = search(db,sha,body)["source"]
                    predictions["declarations"] = [x["path"] for x in locate(db,sha,body,signal="definitions")]
                    predictions["weighted"] = [x["path"] for x in locate(db,sha,body,signal="bm25")]
                del row["title"]
                row.update(predictions)
                results.append(row)
                if len(results)%20==0:
                    print("processed",len(results),flush=True)
    Path(f"ranking-{lane}.json").write_text(json.dumps(results))


def score():
    rows = sum([json.loads(Path(f"ranking-{i}.json").read_text()) for i in range(10)], [])
    assert len(rows)==len({r["issue"] for r in rows})==680
    from paired_rank import report
    report(rows)
    fields = [*METRICS, "body", "fused", "weighted", "declarations"]
    with Path("comparison.csv").open("w") as f:
        out = csv.writer(f)
        out.writerow(["group","issue","revision",*fields])
        for row in sorted(rows,key=lambda r:r["issue"]):
            out.writerow([row["group"],row["issue"],row["sha"],*[
                next((i for i,p in enumerate(row[k],1) if p in row["gold"]),0)
                for k in fields]])
    for group in ("verified", "transfer"):
        cases = [r for r in rows if r["group"]==group]
        assert len(cases)==500 if group=="verified" else len(cases)>0
        for explicit in (True, False):
            subset = [r for r in cases if r["explicit_path"] == explicit]
            for method in ("body", "fused"):
                print("PATH", group, explicit, method, len(subset),
                      *[sum(bool(set(r["gold"]).intersection(r[method][:cut]))
                            for r in subset) for cut in (1, 5)])
        for k in fields:
            hits = [int(bool(set(r["gold"]).intersection(r[k]))) for r in cases]
            top = sum(bool(set(r["gold"]).intersection(r[k][:1])) for r in cases)
            print("METHOD",group,k,len(cases),top,sum(hits))
        for k in ("source","body"):
            diff = [int(bool(set(r["gold"]).intersection(r["fused"]))) -
                    int(bool(set(r["gold"]).intersection(r[k]))) for r in cases]
            rng = random.Random(20261221)
            boot = sorted(sum(rng.choices(diff,k=len(diff))) for _ in range(5000))
            print("PAIRED",group,k,"wins",diff.count(1),"losses",diff.count(-1),
                  "delta",sum(diff),"95% bootstrap interval in hits",boot[125],boot[4874])
    Path("rankings.json").write_text(json.dumps(rows,indent=2))
    rows = [r for r in rows if r["group"]=="verified"]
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


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="prepare":
        prepare()
    elif mode=="prepare-context":
        prepare(include_patch=True)
    elif mode=="score":
        score()
    else:
        shard(int(mode))

"""Profile a persistent multi-project search index over five million real lines."""

import hashlib
import json
import resource
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from workspace_search import build, search, snapshot

PINS = {
    "django/django": "75c356457b9c742933124e6dc2eb7422135c5c30",
    "pytorch/pytorch": "786c1396815fe1d3521c7876c9e5e85f707d1e3e",
    "huggingface/transformers": "efa01b6f742084e262ffa1ddd5452e4a767a03ca",
    "pandas-dev/pandas": "4df45fc08a4dc25364f0c97fdf080666e8060836",
    "sympy/sympy": "25840cae62b70c4f3cd5ed6f534f0d377718a561",
    "Azure/azure-sdk-for-python": "e89daffef46805b93087e8b0ebf5d8406da83304"
}
lines = files = 0


def stream():
    global lines, files
    for repo, sha in PINS.items():
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["git","init","--bare","-q",temp],check=True)
            subprocess.run(["git","fetch","-q","--depth=1","--no-tags",
                            "https://github.com/"+repo+".git",sha],cwd=temp,check=True,timeout=600)
            for path, raw in snapshot(temp,sha):
                if lines < 5_000_000:
                    lines+=len(raw.splitlines())
                    files+=1
                    yield f"{repo}:{path}",raw
            if lines>=5_000_000:
                return


key=hashlib.sha256(json.dumps(PINS).encode()).hexdigest()
queries=[r["query"] for r in json.loads(Path("benchmarks/transfer/cookbook.json").read_text())["queries"]]
start=time.monotonic()
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/"index.db"
    with closing(sqlite3.connect(path)) as db:
        assert build(db,key,stream()) and lines>=5_000_000
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        elapsed=time.monotonic()-start
        edges=db.execute("SELECT count(*) FROM edges").fetchone()[0]
        report=dict(lines=lines,files=files,edges=edges,seconds=round(elapsed,2),
                    cpu_seconds=round(time.process_time(),2),bytes=path.stat().st_size)
    gold=[]
    for label in ["uncached","cached"]:
        timings=[]
        with closing(sqlite3.connect(path)) as db:
            assert not build(db,key,[])
            for i,title in enumerate(queries):
                start=time.monotonic()
                hit=search(db,key,title)
                timings.append(1000*(time.monotonic()-start))
                if label=="uncached":
                    gold.append(hit)
                else:
                    assert hit==gold[i]
        report[label+"_p95_ms"]=round(sorted(timings)[-2],4)
    report["rss_kib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print("SCALE",report)
    Path("scale.json").write_text(json.dumps(dict(report=report,pins=PINS,results=gold),indent=2))

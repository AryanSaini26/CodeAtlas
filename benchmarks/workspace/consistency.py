"""Replay historical Python edits without running the source. Compare with fresh indexes."""

import json
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from workspace_search import build, search

from codeatlas.config import CodeAtlasConfig
from codeatlas.graph.store import GraphStore
from codeatlas.indexer import RepoIndexer, console

POETRY = "2ff8206a5117bd6cc945eb024426497224580d87"


def inventory(store):
    db = store._conn
    return [
        sorted(tuple(row) for row in db.execute(query)) for query in (
            "select path,content_hash from files", "select * from symbols",
            "select source_id,target_id,kind,file_path,confidence,start_line,start_col from relationships",
            "select id from symbols_fts where symbols_fts match 'install OR version OR poetry'"
        )
    ]


def controls():
    with closing(sqlite3.connect(":memory:")) as db:
        files=[("0:cli/app.py", b"from pkg.core import invoice"),
               ("1:src/pkg/core.py", b"def invoice(): pass")]
        build(db,"first",files)
        assert db.execute("select * from edges").fetchall()==[(files[0][0],files[1][0])]
        first=search(db,"first","invoice")
        assert first["source"] and first==search(db,"first","invoice")
        build(db,"next",[("1:pkg/billing.py",b"def refund(): pass")])
        assert not search(db,"next","invoice")["source"]
        assert not db.execute("select * from edges").fetchall()
        try:
            search(db,"first","invoice")
        except RuntimeError:
            pass
        else:
            raise AssertionError("stale revision returned")


def run(folder):
    root=folder/"work"
    root.mkdir()
    cfg=CodeAtlasConfig.find_and_load(root)
    db_path=folder/"graph.db"
    fast=full=0
    total=steps=deletes=0
    bare=folder/"history"
    subprocess.run(["git","init","--bare","-q",bare],check=True)
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=bare,timeout=240)
    git("fetch","--quiet","--no-tags","https://github.com/python-poetry/poetry.git",POETRY)
    log=git("log","--no-merges","--format=%H","-3500",POETRY,"--","*.py").decode().splitlines()
    console.quiet=True
    with GraphStore(db_path) as store, closing(sqlite3.connect(db_path)) as reader:
        indexer=RepoIndexer(cfg,store)
        a,b=root/"billing.py",root/"checkout.py"
        a.write_text("def invoice(): pass\n")
        b.write_text("from billing import invoice\ndef pay(): return invoice()\n")
        indexer.index_full()
        for name in ("receipt.py", None):
            if name:
                a.rename(root/name)
            else:
                (root/"receipt.py").unlink()
            indexer.index_incremental()
            with GraphStore() as fresh:
                RepoIndexer(cfg,fresh).index_full()
                assert inventory(store)==inventory(fresh)
        b.unlink()
        indexer.index_incremental()
        batch={}
        for commit in log:
            paths=git("diff-tree","--no-commit-id","--name-only","--no-renames","-r",commit,"--","*.py")
            for path in paths.decode().splitlines():
                if not path.startswith("src/poetry/") or ".." in path.split("/"):
                    continue
                blob=git("ls-tree",commit,"--",path)
                if blob and not blob.startswith(b"100"):
                    continue
                batch[path]=git("show",commit+":"+path) if blob else None
                if len(batch)<10:
                    continue
                for rel,data in batch.items():
                    dest=root/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    if data is None:
                        dest.unlink(missing_ok=True)
                        deletes+=1
                    else:
                        dest.write_bytes(data)
                reader.execute("BEGIN")
                before=reader.execute("SELECT path,content_hash FROM files ORDER BY path").fetchall()
                start=time.perf_counter()
                stats=indexer.index_incremental()
                fast+=time.perf_counter()-start
                assert stats["errors"]==0
                assert before==reader.execute("SELECT path,content_hash FROM files ORDER BY path").fetchall()
                reader.commit()
                with GraphStore() as fresh:
                    start=time.perf_counter()
                    RepoIndexer(cfg,fresh).index_full()
                    full+=time.perf_counter()-start
                    for n,(left,right) in enumerate(zip(inventory(store),inventory(fresh),strict=True)):
                        if left!=right:
                            raise AssertionError((steps,n,len(left),len(right),list(set(left)^set(right))[:1]))
                total+=len(batch)
                steps+=1
                batch.clear()
                if steps%10==0:
                    print("CHECKPOINT",steps,total,flush=True)
                if steps==100:
                    return dict(operations=total,batches=steps,delete_requests=deletes,
                                incremental_s=round(fast,3),rebuild_s=round(full,3),mismatches=0)
    raise RuntimeError("Insufficient changes")


if __name__=="__main__":
    controls()
    with tempfile.TemporaryDirectory() as temp:
        report=run(Path(temp))
    print("CONSISTENCY",report)
    Path("consistency.json").write_text(json.dumps(report))

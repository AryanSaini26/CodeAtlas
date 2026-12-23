"""Search committed Python sources in one or more repositories. No project imports."""

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from codeatlas.search.source import _query, package_source

VERSION = "source-imports-v3"
IMPORT = re.compile(r"(?m)^[ \t]*(?:from|import)[ \t]+([a-zA-Z_]\w*(?:\.\w+)*)")
IDENT = re.compile(r"(?m)^\s*(?:async\s+)?(?:def|class)\s+(\w+)")


def snapshot(repo, sha, *, polyglot=False):
    import tarfile
    from context_pack import EXTENSIONS

    patterns = ["*" + ext for ext in EXTENSIONS] if polyglot else ["*.py"]

    with subprocess.Popen(["git", "archive", "--format=tar", sha, "--", *patterns],
                          cwd=repo, stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as stream:
            for entry in stream:
                if entry.isfile() and entry.size <= 2_000_000 and (package_source(entry.name) or (polyglot and entry.name.endswith(EXTENSIONS))):
                    yield entry.name, stream.extractfile(entry).read()
        proc.stdout.read()
        if proc.wait():
            raise RuntimeError("Cannot read revision " + sha)


def build(db, key, sources):
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS revision(id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS cache(q TEXT PRIMARY KEY, result TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS edges(src TEXT, dst TEXT, PRIMARY KEY(src,dst))")
    db.execute("CREATE INDEX IF NOT EXISTS incoming ON edges(dst)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(path,body,identifiers)")
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Migrate pre-index workspaces atomically, even for an unchanged revision.
        indexed = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'").fetchone()
        db.execute("CREATE TABLE IF NOT EXISTS aliases(rel TEXT, path TEXT, PRIMARY KEY(rel,path)) WITHOUT ROWID")
        if indexed and db.execute("SELECT 1 FROM revision WHERE id=?", (key,)).fetchone():
            return False
        # Retain unchanged FTS rows. Refresh graph resolution even when only a
        # different package changed (e.g. a once-unique import is now ambiguous).
        prior = {path:(rowid, digest) for rowid,path,digest in db.execute(
            "SELECT rowid,path,digest FROM fingerprints"
        )} if db.execute("SELECT 1 FROM sqlite_master WHERE name='fingerprints'").fetchone() else {}
        if not prior:
            db.execute("DELETE FROM docs")
        db.execute("CREATE TABLE IF NOT EXISTS fingerprints(path TEXT UNIQUE, digest BLOB)")
        for table in ("cache", "edges", "revision", "aliases"):
            db.execute("DELETE FROM " + table)
        modules, imports = defaultdict(set), {}
        for path, raw in sources:
            text = raw.decode(errors="replace")
            digest = hashlib.sha256(raw).digest()
            old = prior.pop(path, None)
            if not old or old[1] != digest:
                if old:
                    db.execute("DELETE FROM docs WHERE rowid=?", (old[0],))
                    db.execute("DELETE FROM fingerprints WHERE path=?", (path,))
                result = db.execute("INSERT INTO docs VALUES (?,?,?)", (path, text, " ".join(IDENT.findall(text))))
                db.execute("INSERT INTO fingerprints(rowid,path,digest) VALUES (?,?,?)", (result.lastrowid,path,digest))
            name = path.split(":", 1)[-1].removeprefix("src/").removesuffix(".py")
            db.execute("INSERT INTO aliases VALUES (?,?)", (name + ".py", path))
            modules[name.removesuffix("/__init__").replace("/", ".")].add(path)
            imports[path] = set(IMPORT.findall(text)) if path.endswith(".py") else set()
        for path,(rowid,_) in prior.items():
            db.execute("DELETE FROM docs WHERE rowid=?", (rowid,))
            db.execute("DELETE FROM fingerprints WHERE path=?", (path,))
        db.executemany("INSERT OR IGNORE INTO edges VALUES (?,?)", (
            (path, dest) for path, names in imports.items() for name in names
            if len(modules.get(name, ())) == 1 for dest in modules[name] if dest != path
        ))
        db.execute("INSERT INTO revision VALUES (?)", (key,))
    return True


def search(db, key, title):
    # A single reader snapshot covers the ranking and the edge lookup.
    query = _query(title)
    if not query:
        return {"source": [], "graph": [], "lexical": []}
    cache_key = hashlib.sha256((VERSION + key + title).encode()).hexdigest()
    with db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM revision WHERE id=?", (key,)).fetchone():
            raise RuntimeError("Workspace changed. Reopen the desired revision.")
        hit = db.execute("SELECT result FROM cache WHERE q=?", (cache_key,)).fetchone()
        if hit:
            return json.loads(hit[0])
        ranked = list(db.execute(
            "SELECT path,-bm25(docs,3,1,4) score FROM docs WHERE docs MATCH ? "
            "ORDER BY score DESC,path LIMIT 50", (query,)))
        plain = [r[0] for r in db.execute(
            "SELECT path FROM docs WHERE docs MATCH ? ORDER BY bm25(docs,1,1,0),path LIMIT 5",
            (query,))]
        support = defaultdict(float)
        for rank, (path, _) in enumerate(ranked[:5], 1):
            neighbors = list(db.execute("SELECT dst FROM edges WHERE src=? UNION "
                                        "SELECT src FROM edges WHERE dst=?", (path, path)))
            for (neighbor,) in neighbors:
                support[neighbor] += 1 / (rank * len(neighbors)**0.5)
        scores = {p: score * (1 + 0.35 * support[p]) for p, score in ranked}
        result = {"source": [p for p, _ in ranked[:5]], "lexical": plain,
                  "graph": sorted(scores, key=lambda p: (-scores[p], p))[:5]}
    # Never hold a read transaction while upgrading the cache writer.
    with db:
        db.execute("INSERT OR REPLACE INTO cache SELECT ?,? WHERE EXISTS "
                   "(SELECT 1 FROM revision WHERE id=?)", (cache_key, json.dumps(result), key))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("title")
    parser.add_argument("--adaptive", action="store_true", help="AST-guided variable context with --context-bytes")
    parser.add_argument("--signal", choices=("symbols", "imports", "both", "auto", "bm25"),
                        help="Experimental reranking of issue candidates")
    parser.add_argument("--limit", type=int, choices=range(1,11), help="Fused issue results (default 5)")
    parser.add_argument("--compare-ten", action="store_true",
                        help="Show BM25, fused and mixed ranks under the same ten-file cap")
    parser.add_argument("--explain", action="store_true", help="Rank issue text with evidence")
    parser.add_argument("--second-look", action="store_true",
                        help="Keep the five issue results and append unique full-text alternatives")
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--db", type=Path, required=True, help="Private SQLite file outside repos")
    parser.add_argument("--context-bytes", type=int, help="Return complete lines as UTF-8 JSON within this byte cap")
    parser.add_argument("--polyglot", action="store_true", help="Also search Go, JS/TS, Java and Rust source as text")
    args = parser.parse_args()
    if args.adaptive and not args.context_bytes:
        parser.error("--adaptive requires --context-bytes")
    if args.context_bytes is not None and (args.compare_ten or not 256 <= args.context_bytes <= 1048576):
        parser.error("Use --context-bytes 256..1048576 without --compare-ten")
    if sum([args.limit is not None, args.second_look, args.compare_ten]) > 1:
        parser.error("Choose one of --limit, --compare-ten or --second-look")
    if args.signal and args.compare_ten:
        parser.error("--compare-ten uses frozen signals")
    refs = []
    for root in args.roots:
        sha = subprocess.check_output(["git","rev-parse","HEAD"], cwd=root, text=True).strip()
        refs.append((root.resolve(), sha))
    key = hashlib.sha256((VERSION + repr(refs)).encode()).hexdigest()
    if args.polyglot:
        key = "polyglot-v1:" + key
    if not args.db.exists():
        args.db.touch(mode=0o600, exist_ok=False)
    sources = ((f"{i}:{p}", raw) for i, (root, sha) in enumerate(refs)
               for p, raw in snapshot(root, sha, polyglot=args.polyglot))
    with closing(sqlite3.connect(args.db, timeout=60)) as db:
        updated = build(db, key, sources)
        if args.compare_ten:
            from issue_search import rankings

            print(json.dumps(dict(indexed=updated, rankings=rankings(db, key, args.title))))
            return
        if args.context_bytes or args.signal or args.explain or args.second_look or args.limit:
            from issue_search import locate

            hits = locate(db, key, args.title, second_look=args.second_look, limit=args.limit or 5, signal=args.signal)
            if args.context_bytes:
                import sys
                from context_pack import encode, retrieve

                sys.stdout.buffer.write(encode(retrieve(db, key, args.title, hits, args.context_bytes, adaptive_mode=args.adaptive)))
                return
            print(json.dumps(dict(indexed=updated, suggestions=hits)))
            return
        with db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM revision WHERE id=?", (key,)).fetchone():
                raise RuntimeError("Workspace changed before edge lookup")
            edges = db.execute("""SELECT src,dst FROM edges
           WHERE substr(src,1,instr(src,':'))<>substr(dst,1,instr(dst,':'))
           ORDER BY src,dst LIMIT 100""").fetchall()
        print(json.dumps(dict(indexed=updated, cross_repo=edges, hits=search(db,key,args.title))))


if __name__ == "__main__":
    main()

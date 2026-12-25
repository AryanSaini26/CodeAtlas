"""Search committed Python sources in one or more repositories. No project imports."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from codeatlas.investigation.workspace_search import IDENT as IDENT
from codeatlas.investigation.workspace_search import IMPORT as IMPORT
from codeatlas.investigation.workspace_search import VERSION as VERSION
from codeatlas.investigation.workspace_search import build as build
from codeatlas.investigation.workspace_search import snapshot as snapshot
from codeatlas.search.source import _query
from codeatlas.search.source import package_source as package_source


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
        ranked = list(
            db.execute(
                "SELECT path,-bm25(docs,3,1,4) score FROM docs WHERE docs MATCH ? "
                "ORDER BY score DESC,path LIMIT 50",
                (query,),
            )
        )
        plain = [
            r[0]
            for r in db.execute(
                "SELECT path FROM docs WHERE docs MATCH ? ORDER BY bm25(docs,1,1,0),path LIMIT 5",
                (query,),
            )
        ]
        support = defaultdict(float)
        for rank, (path, _) in enumerate(ranked[:5], 1):
            neighbors = list(
                db.execute(
                    "SELECT dst FROM edges WHERE src=? UNION SELECT src FROM edges WHERE dst=?",
                    (path, path),
                )
            )
            for (neighbor,) in neighbors:
                support[neighbor] += 1 / (rank * len(neighbors) ** 0.5)
        scores = {p: score * (1 + 0.35 * support[p]) for p, score in ranked}
        result = {
            "source": [p for p, _ in ranked[:5]],
            "lexical": plain,
            "graph": sorted(scores, key=lambda p: (-scores[p], p))[:5],
        }
    # Never hold a read transaction while upgrading the cache writer.
    with db:
        db.execute(
            "INSERT OR REPLACE INTO cache SELECT ?,? WHERE EXISTS "
            "(SELECT 1 FROM revision WHERE id=?)",
            (cache_key, json.dumps(result), key),
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("title")
    parser.add_argument(
        "--adaptive", action="store_true", help="AST-guided variable context with --context-bytes"
    )
    parser.add_argument(
        "--signal",
        choices=("symbols", "imports", "both", "auto", "bm25", "definitions"),
        help="Experimental reranking of issue candidates",
    )
    parser.add_argument(
        "--limit", type=int, choices=range(1, 11), help="Fused issue results (default 5)"
    )
    parser.add_argument(
        "--compare-ten",
        action="store_true",
        help="Show BM25, fused and mixed ranks under the same ten-file cap",
    )
    parser.add_argument("--explain", action="store_true", help="Rank issue text with evidence")
    parser.add_argument(
        "--second-look",
        action="store_true",
        help="Keep the five issue results and append unique full-text alternatives",
    )
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--db", type=Path, required=True, help="Private SQLite file outside repos")
    parser.add_argument(
        "--context-bytes", type=int, help="Return complete lines as UTF-8 JSON within this byte cap"
    )
    parser.add_argument(
        "--polyglot",
        action="store_true",
        help="Also search Go, JS/TS, Java and Rust source as text",
    )
    args = parser.parse_args()
    if args.adaptive and not args.context_bytes:
        parser.error("--adaptive requires --context-bytes")
    if args.context_bytes is not None and (
        args.compare_ten or not 256 <= args.context_bytes <= 1048576
    ):
        parser.error("Use --context-bytes 256..1048576 without --compare-ten")
    if sum([args.limit is not None, args.second_look, args.compare_ten]) > 1:
        parser.error("Choose one of --limit, --compare-ten or --second-look")
    if args.signal and args.compare_ten:
        parser.error("--compare-ten uses frozen signals")
    refs = []
    for root in args.roots:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        refs.append((root.resolve(), sha))
    key = hashlib.sha256((VERSION + repr(refs)).encode()).hexdigest()
    if args.polyglot:
        key = "polyglot-v1:" + key
    if not args.db.exists():
        args.db.touch(mode=0o600, exist_ok=False)
    sources = (
        (f"{i}:{p}", raw)
        for i, (root, sha) in enumerate(refs)
        for p, raw in snapshot(root, sha, polyglot=args.polyglot)
    )
    with closing(sqlite3.connect(args.db, timeout=60)) as db:
        updated = build(db, key, sources)
        if args.compare_ten:
            from issue_search import rankings

            print(json.dumps(dict(indexed=updated, rankings=rankings(db, key, args.title))))
            return
        if args.context_bytes or args.signal or args.explain or args.second_look or args.limit:
            from issue_search import locate

            hits = locate(
                db,
                key,
                args.title,
                second_look=args.second_look,
                limit=args.limit or 5,
                signal=args.signal,
            )
            if args.context_bytes:
                import sys

                from context_pack import encode, retrieve

                sys.stdout.buffer.write(
                    encode(
                        retrieve(
                            db,
                            key,
                            args.title,
                            hits,
                            args.context_bytes,
                            adaptive_mode=args.adaptive,
                        )
                    )
                )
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
        print(json.dumps(dict(indexed=updated, cross_repo=edges, hits=search(db, key, args.title))))


if __name__ == "__main__":
    main()

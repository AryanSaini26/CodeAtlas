"""Compare lexical search on two pinned libraries without importing either library."""

import argparse
import ast
import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from statistics import mean
from urllib.request import urlopen

from codeatlas.graph.store import GraphStore
from codeatlas.models import FileInfo, ParseResult, Symbol
from codeatlas.search.definitions import definitions
from codeatlas.search.prose import search_prose

LIBRARIES = {
    "pytoolz/toolz": ("07f30a9c75e07a4b7095d0ec93ba4e963504f259", {
        "toolz/dicttoolz.py": "b04f3094634b7b385d9a446a07681073149bc1b3baf9cfb84956d8fb2163ba81",
        "toolz/functoolz.py": "79c820560c1d9dd22a5dd1c3776f268260709080ec19433a61847a64c2fcc336",
        "toolz/itertoolz.py": "c67632e16d243e9d2020fe1b2db25176f7f164cade484b70352c54d28ac18e66",
    }),
    "more-itertools/more-itertools": ("4998a257373f36e91edef7324572ed8df10f39d1", {
        "more_itertools/more.py": "4933aa2a6d31d4b05739c45388546ac791d39feb5e4b278f4ff128234d03072c",
        "more_itertools/recipes.py": "dc33e9349626dda80a2c4b8a7bee422a7fb016be13ee2353cba0b9a74ce3bb28",
    }),
}
MODES = ("literal", "definitions", "prose")


def load_source(directory, repo, revision, path, expected):
    if directory:
        data = (directory / path).read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{repo}/{revision}/{path}"
        with urlopen(url, timeout=30) as response:
            data = response.read(1_000_000)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"source mismatch for {path}")
    return data.decode("utf-8")


def parse(path, source):
    """Index only public top-level functions. Reserve their opening paragraphs."""
    symbols, questions, seen = [], {}, set()
    for node in ast.parse(source).body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.name.startswith("_"):
            continue
        doc = ast.get_docstring(node) or ""
        first, _, rest = doc.partition("\n\n")
        key = f"{path}::{node.name}"
        if key in seen:
            raise ValueError(f"ambiguous definition: {key}")
        seen.add(key)
        span = {"start": {"line": node.lineno - 1, "column": node.col_offset},
                "end": {"line": node.end_lineno - 1, "column": node.end_col_offset}}
        symbols.append(Symbol(id=key, name=node.name, qualified_name=node.name, kind="function",
                              file_path=path, span=span, docstring=rest, language="python",
                              signature=f"def {node.name}({ast.unparse(node.args)})"))
        masked = re.sub(r"\b" + re.escape(node.name) + r"\b", " ", first, flags=re.I)
        words = re.findall(r"\w+", masked.lower())[:24]
        if len(words) >= 3:
            questions[key] = " ".join(words)
    info = FileInfo(path=path, language="python", symbol_count=len(symbols),
                    content_hash=hashlib.sha256(source.encode()).hexdigest())
    return ParseResult(file_info=info, symbols=symbols), questions


def evaluate(sources):
    store = GraphStore()
    try:
        questions = {}
        for path, content in sources.items():
            parsed, prompts = parse(path, content)
            store.upsert_parse_result(parsed)
            questions.update(prompts)
        if not questions:
            raise ValueError("no eligible questions")
        frequencies = Counter(questions.values())
        rows = []
        for key, query in questions.items():
            literal = store.search(query, limit=10)
            results = {
                "literal": literal,
                "definitions": definitions(store, query, literal, expand=False)[:10],
                "prose": search_prose(store, query, limit=10),
            }
            ranks = {m: next((i for i, item in enumerate(hits, 1) if item.id == key), None)
                     for m, hits in results.items()}
            rows.append({"target": key, "ambiguous": frequencies[query] > 1, **ranks})
        summary = {}
        for mode in MODES:
            ranks = [r[mode] for r in rows]
            summary[mode] = dict(top1=ranks.count(1), top10=sum(bool(r) for r in ranks),
                                 mrr10=round(mean(1 / r if r else 0 for r in ranks), 5))
        unique = [row for row in rows if not row["ambiguous"]]
        filtered = {m: sum(bool(row[m]) for row in unique) for m in MODES}
        return dict(indexed=store.get_stats()["symbols"], questions=len(rows),
                    scores=summary, unique_only=dict(questions=len(unique), top10=filtered),
                    ranks=rows)
    finally:
        store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, help="Read pinned package trees from disk instead of GitHub")
    args = parser.parse_args()
    report = {"sqlite": sqlite3.sqlite_version, "libraries": {}}
    for repo, (revision, hashes) in LIBRARIES.items():
        sources = {p: load_source(args.local, repo, revision, p, digest)
                   for p, digest in hashes.items()}
        report["libraries"][repo] = dict(commit=revision, **evaluate(sources))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Turn a report into a revision-pinned reading list without loading project code."""

import ast
import re
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

from ..search.source import package_source
from .context_pack import encode
from .issue_search import issue_paths, locate, traceback_matches
from .syntax_windows import adaptive, anchors
from .workspace_search import build, snapshot

MAX_REPORT = 16384
Definition = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


def _parse(body: str) -> ast.Module | None:
    try:
        return ast.parse(body)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None


def _scope(tree: ast.Module, line: int) -> list[str]:
    return [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, Definition) and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]


def _references(db: sqlite3.Connection, symbol: str, source: str) -> Iterator[tuple[str, str]]:
    """Exact call spelling is a hint only. No inference about dispatch or aliases."""
    if not symbol or len(symbol) > 100:
        return
    # FTS narrows the parse budget. Parameter binding keeps filenames out of SQL.
    query = 'body:"' + symbol + '"'
    for path, body, test in db.execute(
        """SELECT * FROM (
               SELECT path,body,1 FROM test_files WHERE test_files MATCH ?
               ORDER BY bm25(test_files),path LIMIT 24
           ) UNION ALL SELECT * FROM (
               SELECT path,body,0 FROM docs WHERE docs MATCH ? AND path != ?
               ORDER BY bm25(docs),path LIMIT 24
           )""",
        (query, query, source),
    ):
        tree = _parse(body)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func
            if not (
                (isinstance(name, ast.Name) and name.id == symbol)
                or (isinstance(name, ast.Attribute) and name.attr == symbol)
            ):
                continue
            scope = _scope(tree, node.lineno)
            if test:
                if (
                    scope
                    and scope[-1].startswith("test_")
                    and all(s.startswith("Test") for s in scope[:-1])
                ):
                    yield "tests", "::".join([path, *scope])
                    break
            else:
                yield "possible_callers", f"{path}:{node.lineno}"
                break


def _sources(db: sqlite3.Connection, root: Path, revision: str) -> Iterator[tuple[str, bytes]]:
    for path, data in snapshot(root, revision, tests=True):
        filename = Path(path)
        test = filename.name.startswith("test_") or filename.name.endswith("_test.py")
        if test:
            db.execute("INSERT INTO test_files VALUES (?,?)", (path, data.decode(errors="replace")))
        if package_source(path):
            yield path, data


def _pytest_calls(db: sqlite3.Connection, selector: str) -> list[str]:
    """Use calls from a single committed pytest function. Never collect or run tests."""
    match = re.fullmatch(r"([^:\n]+\.py)((?:::[A-Za-z_]\w*)+)(?:\[.*\])?", selector)
    if not match:
        return []
    path = match[1].removeprefix("./")
    row = db.execute("SELECT body FROM test_files WHERE path=?", (path,)).fetchone()
    if not row:
        return []
    tree = _parse(row[0])
    if tree is None:
        return []
    block = tree.body
    calls: list[str] = []
    names = match[2].split("::")[1:]
    for index, name in enumerate(names):
        node = next((v for v in block if isinstance(v, Definition) and v.name == name), None)
        if node is None:
            return []
        block = node.body
        if index + 1 == len(names) and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for item in ast.walk(node):
                if isinstance(item, ast.Call):
                    if isinstance(item.func, ast.Name):
                        calls.append(item.func.id)
                    elif isinstance(item.func, ast.Attribute):
                        calls.append(item.func.attr)
    return list(dict.fromkeys(word for word in calls if 2 < len(word) <= 64))[:10]


def investigate(
    root: Path,
    issue: str,
    *,
    ref: str = "HEAD",
    limit: int = 5,
    budget: int = 8192,
    definitions: bool = False,
    use_test_calls: bool = True,
    keep_test_lead: bool = False,
) -> bytes:
    """Budget covers the entire compact UTF-8 JSON packet, including its newline."""
    issue = issue.strip().replace("\\", "/")
    if not issue or len(issue) > MAX_REPORT or "\x00" in issue:
        raise ValueError("Provide 1–16384 characters of issue text or a short traceback.")
    if not 1024 <= budget <= 1048576:
        raise ValueError("Choose a byte budget between 1024 and 1048576.")
    rev = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if rev.returncode or not re.fullmatch(r"[0-9a-f]{40,64}", rev.stdout.strip()):
        raise ValueError("Choose an existing Git repository and committed revision.")
    sha = rev.stdout.strip()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE test_files USING fts5(path UNINDEXED,body)")
        build(db, sha, _sources(db, root, sha))
        if keep_test_lead and not use_test_calls:
            raise ValueError("Choose either --keep-test-lead or --no-test-calls.")
        selector = issue
        calls = _pytest_calls(db, issue) if use_test_calls else []
        if calls:
            issue = (" ".join(calls) + "\n" + issue)[:MAX_REPORT]
        hits = locate(db, sha, issue, limit=limit, signal="definitions" if definitions else None)
        # Keep the primary unchanged. An unrelated helper can otherwise push
        # the best selector-only result out of the entire shortlist.
        if keep_test_lead and calls and limit >= 2:
            fallback = locate(
                db, sha, selector, limit=1, signal="definitions" if definitions else None
            )
            if fallback and hits and fallback[0]["path"] != hits[0]["path"]:
                alternative = fallback[0]
                alternative["evidence"]["selector"] = 1
                hits = [h for h in hits if h["path"] != alternative["path"]]
                hits.insert(1, alternative)
                hits = hits[:limit]
        last = next(
            (p for part in reversed(issue_paths(issue)) for p in traceback_matches(db, [part])),
            None,
        )
        rows: list[dict[str, Any]] = []
        packet: dict[str, Any] = {
            "schema": 1,
            "commit": sha,
            "last_local_path": last,
            "disagrees": bool(last and hits and last != hits[0]["path"]),
            "leads": rows,
            "excerpts": [],
            "shortened": False,
        }
        if calls:
            packet["test_calls"] = calls
        if len(encode(packet)) > budget:
            packet.pop("test_calls", None)
            packet["shortened"] = True
        if len(encode(packet)) > budget:
            packet.update(last_local_path=None, shortened=True)
        sources = []
        for hit in hits:
            path = hit["path"]
            body = db.execute("SELECT body FROM docs WHERE path=?", (path,)).fetchone()[0]
            _, pivot, _ = anchors(issue, path, body)
            tree = _parse(body)
            scope = _scope(tree, pivot + 1) if tree else []
            row: dict[str, Any] = dict(hit, line=pivot + 1, symbol=".".join(scope) or None)
            rows.append(row)
            if len(encode(packet)) > budget:
                rows.pop()
                packet["shortened"] = True
                break
            sources.append((path, body))
            if len(rows) == 1:
                for field, query in [
                    ("imports", "SELECT dst FROM edges WHERE src=? ORDER BY dst LIMIT 3"),
                    ("imported_by", "SELECT src FROM edges WHERE dst=? ORDER BY src LIMIT 3"),
                ]:
                    for (neighbor,) in db.execute(query, (path,)):
                        row.setdefault(field, []).append(neighbor)
                if scope:
                    for field, value in _references(db, scope[-1], path):
                        if len(row.setdefault(field, [])) < 3:
                            row[field].append(value)
                        if len(row.get("tests", [])) == len(row.get("possible_callers", [])) == 3:
                            break
                for field in ("imported_by", "imports", "possible_callers", "tests"):
                    if len(encode(packet)) > budget:
                        row.pop(field, None)
                        packet["shortened"] = True
        available = budget - len(encode(packet)) + len(encode([]))
        if available >= 256 and sources:
            packet["excerpts"] = adaptive(issue, sources, available)
        result = encode(packet)
        if len(result) > budget:
            raise RuntimeError("Packet exceeds byte budget")
        return result


def readable(raw: bytes) -> str:
    import json

    info = json.loads(raw)
    lines = [f"Committed source · {info['commit']}"]
    if info.get("test_calls"):
        lines.append("Calls in test · " + ", ".join(info["test_calls"]))
    if info["last_local_path"]:
        label = "Different lead" if info["disagrees"] else "Last local path"
        lines.append(f"{label} · {info['last_local_path']}")
    if not info["leads"]:
        lines.append(
            "Increase --bytes to see results."
            if info["shortened"]
            else "No matching package files. Include a Python path or function name."
        )
    for index, row in enumerate(info["leads"], 1):
        reasons = ", ".join(
            "path match" if k == "path" else (f"defines {v}" if k == "definition" else f"{k} #{v}")
            for k, v in row["evidence"].items()
        )
        lines.append(f"{index}. {row['path']}:{row['line']}  {row['symbol'] or ''}  ({reasons})")
        for key in ("tests", "possible_callers", "imports", "imported_by"):
            for item in row.get(key, []):
                lines.append(f"   {key.replace('_', ' ')} · {item}")
    for window in info["excerpts"][:1]:
        pivot = next(r["line"] for r in info["leads"] if r["path"] == window["path"])
        lines.extend(
            f"{n:5}  {line}"
            for n, line in enumerate(window["lines"], window["start"])
            if abs(n - pivot) <= 3
        )
    return "\n".join(
        "".join(c if c.isprintable() else repr(c)[1:-1] for c in line) for line in lines
    )

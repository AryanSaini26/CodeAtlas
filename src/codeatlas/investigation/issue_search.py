"""Fuse title, code references and traceback paths within one SQLite snapshot."""

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

from ..search.source import _query

PATH = re.compile(
    r"""(?<=["'])[^"'\r\n]*/[^"'\r\n/]+\.py(?=["'])|(?<![\w.-])(?:[\w.-]+/)+[\w-]+\.py\b"""
)
SINGLE_FRAME = re.compile(
    r"""File (["'])[^"'\r\n]+\.py\1, line [1-9][0-9]{0,8}(?:, in [^\r\n]+)?"""
)
NAME = re.compile(r"\b([a-zA-Z_]\w{2,63})(?=\(|\b)")
SQL = """SELECT path FROM docs WHERE docs MATCH ?
         ORDER BY bm25(docs,3,1,4),path LIMIT 30"""


def issue_paths(issue: str) -> list[str]:
    """Interpret separators from the reporting machine, independent of the host OS."""
    return PATH.findall(issue.replace("\\", "/"))


def traceback_matches(db: sqlite3.Connection, paths: list[str]) -> Iterator[str]:
    # One probe per distinct suffix. Bound expansion for long generated paths.
    if (
        any(p.count("/") > 64 for p in paths)
        or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'"
        ).fetchone()
    ):
        for (path,) in db.execute("SELECT path FROM docs"):
            rel = path.split(":", 1)[-1].removeprefix("src/")
            if any(p == rel or p.endswith("/" + rel) for p in paths):
                yield path
        return
    suffixes: set[str] = set()
    for p in paths:
        parts = p.split("/")
        suffixes.update("/".join(parts[i:]) for i in range(len(parts)))
    for suffix in sorted(suffixes):
        for (path,) in db.execute("SELECT path FROM aliases WHERE rel=?", (suffix,)):
            yield path


def _definitions(
    db: sqlite3.Connection,
    text: str,
    ranking: dict[str, float],
    reasons: dict[str, dict[str, Any]],
) -> None:
    """Add precise declaration evidence for reports without a Python path.

    FTS tokenizes snake_case. Check the original spelling before assigning
    credit and abstain on ambiguous or very common definitions.
    """
    names: dict[str, None] = {}
    for match in NAME.finditer(text):
        word = match.group()
        if not word.strip("_") or word.startswith("__") or len(word) < 4:
            continue
        if word.isidentifier() and (
            "_" in word
            or any(c.isupper() for c in word[1:])
            or text[match.end() : match.end() + 1] == "("
            or (match.start() > 0 and text[match.start() - 1] == chr(96))
        ):
            names[word] = None
        if len(names) == 8:
            break
    for name in names:
        hits = db.execute(
            "SELECT path, identifiers FROM docs WHERE docs MATCH ? LIMIT 17",
            (f'identifiers : "{name}"',),
        ).fetchall()
        if len(hits) > 16:
            continue
        exact = [path for path, definitions in hits if name in definitions.split()]
        if len(exact) != 1:
            continue
        path = exact[0]
        # Bound the effect of verbose reports with many identifiers in a single file.
        if "definition" not in reasons.get(path, {}):
            ranking[path] += 0.14
            reasons.setdefault(path, {})["definition"] = name


def _ranks(
    db: sqlite3.Connection, revision: str, issue: str, signal: str | None = None
) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
    """Collect fused and body rankings from a single read transaction."""
    text = issue.strip()[:16384]
    title = text.split("\n", 1)[0]
    tokens = Counter(
        word for word in NAME.findall(text) if "_" in word or any(c.isupper() for c in word[1:])
    )
    symbols = " OR ".join(f'"{word}"' for word, _ in tokens.most_common(20))
    body = []
    ranking: dict[str, float] = defaultdict(float)
    reasons: dict[str, dict[str, Any]] = {}
    with db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM revision WHERE id=?", (revision,)).fetchone():
            raise RuntimeError("Workspace changed during issue search")
        for name, query, weight in [
            ("title", _query(title), 1.0),
            ("body", _query(text), 0.65),
            ("identifiers", symbols, 0.85),
        ]:
            if query:
                for rank, (path,) in enumerate(db.execute(SQL, (query,)), 1):
                    if name == "body":
                        body.append(path)
                    ranking[path] += weight / (5 + rank)
                    reasons.setdefault(path, {})[name] = rank
        paths = issue_paths(text)[:30]
        if paths:
            matched = list(traceback_matches(db, paths))
            for path in matched:
                ranking[path] += 0.27
                reasons.setdefault(path, {})["path"] = True
            # For a lone frame there is no independent title or body. A text
            # hit on the runner directory should not outrank the named file.
            if len(matched) == 1 and SINGLE_FRAME.fullmatch(text):
                ranking[matched[0]] = max(ranking.values()) + 1.0
        if signal == "definitions":
            if not paths:
                _definitions(db, text, ranking, reasons)
        elif signal and ranking:
            from .rank_signals import boost

            boost(db, ranking, reasons, [w for w, _ in tokens.most_common(20)], signal)
    return sorted(ranking, key=lambda p: (-ranking[p], p)), body, reasons


def rankings(db: sqlite3.Connection, revision: str, issue: str) -> dict[str, list[str]]:
    """Rank three alternatives against one snapshot and the same ten-file cap."""
    fused, body, _ = _ranks(db, revision, issue)
    # Preserve all original primary results, then spend remaining slots on
    # unseen body matches. If body runs out, continue the primary ranking.
    mixed = list(dict.fromkeys(fused[:5] + body + fused[5:]))
    return {"bm25": body[:10], "fused": fused[:10], "mixed": mixed[:10]}


def locate(
    db: sqlite3.Connection,
    revision: str,
    issue: str,
    *,
    second_look: bool = False,
    limit: int = 5,
    signal: str | None = None,
) -> list[dict[str, Any]]:
    if type(limit) is not int or not 1 <= limit <= 10 or (second_look and limit != 5):
        raise ValueError("Set a limit from 1 to 10, or use second-look at the default limit")
    if signal == "auto":
        signal = "symbols" if issue_paths(issue[:16384]) else "bm25"
    ranked, body, reasons = _ranks(db, revision, issue, None if signal == "bm25" else signal)
    if signal == "bm25":
        ranked = body
    ordered = ranked[:limit]
    primary = [{"path": p, "evidence": reasons[p]} for p in ordered]
    if not second_look:
        return primary
    return primary + [
        {"path": p, "evidence": reasons[p], "fallback": True} for p in body[:5] if p not in ordered
    ]

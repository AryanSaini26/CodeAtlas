"""Fuse title, code references and traceback paths within one SQLite snapshot."""

import re
from collections import Counter

from codeatlas.search.source import _query

PATH = re.compile(r"(?:[\w.-]+/)+[\w-]+\.py\b")
NAME = re.compile(r"\b([a-zA-Z_]\w{2,63})(?=\(|\b)")
SQL = """SELECT path FROM docs WHERE docs MATCH ?
         ORDER BY bm25(docs,3,1,4),path LIMIT 30"""


def traceback_matches(db, paths):
    # One probe per distinct suffix. Bound expansion for long generated paths.
    if any(p.count("/") > 64 for p in paths) or not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'"
    ).fetchone():
        for (path,) in db.execute("SELECT path FROM docs"):
            rel = path.split(":", 1)[-1].removeprefix("src/")
            if any(p == rel or p.endswith("/" + rel) for p in paths):
                yield path
        return
    suffixes = set()
    for p in paths:
        parts = p.split("/")
        suffixes.update("/".join(parts[i:]) for i in range(len(parts)))
    for suffix in sorted(suffixes):
        for (path,) in db.execute("SELECT path FROM aliases WHERE rel=?", (suffix,)):
            yield path


def locate(db, revision, issue, *, second_look=False):
    """Append previously unseen body hits without another FTS query or snapshot."""
    text = issue.strip()[:16384]
    title = text.split("\n", 1)[0]
    tokens = Counter(word for word in NAME.findall(text)
                     if "_" in word or any(c.isupper() for c in word[1:]))
    symbols = " OR ".join(f'"{word}"' for word, _ in tokens.most_common(20))
    body = []
    ranking = Counter()
    reasons = {}
    with db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM revision WHERE id=?", (revision,)).fetchone():
            raise RuntimeError("Workspace changed during issue search")
        for name, query, weight in [
            ("title", _query(title), 1.0), ("body", _query(text), 0.65),
            ("identifiers", symbols, 0.85),
        ]:
            if query:
                for rank, (path,) in enumerate(db.execute(SQL, (query,)), 1):
                    if name == "body" and rank <= 5:
                        body.append(path)
                    ranking[path] += weight / (5 + rank)
                    reasons.setdefault(path, {})[name] = rank
        paths = PATH.findall(text)[:30]
        if paths:
            for path in traceback_matches(db, paths):
                ranking[path] += 0.27
                reasons.setdefault(path, {})["path"] = True
    ordered = sorted(ranking, key=lambda p: (-ranking[p], p))[:5]
    primary = [{"path": p, "evidence": reasons[p]} for p in ordered]
    if not second_look:
        return primary
    return primary + [
        {"path": p, "evidence": reasons[p], "fallback": True}
        for p in body if p not in ordered
    ]

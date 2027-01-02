"""Pack line-numbered source windows into a byte-limited JSON document."""

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

WORD = re.compile(r"[A-Za-z_]\w{2,63}")
STOP = set(
    "the for with and from not have this that would when you all but get error file line python are into has can how will was does return self none true false class def".split()
)
# Keep quoted paths intact, including spaces. Do not match across log lines.
TRACE = re.compile(
    r"""((?<=["'])[^"'\r\n]+\.\w+|(?<![\w./-])[\w./-]+\.\w+)(?::|["'], line )(\d+)"""
)


def trace_locations(issue: str) -> list[tuple[str, str]]:
    return TRACE.findall(issue[:16384].replace("\\", "/"))


EXTENSIONS = (".py", ".go", ".ts", ".tsx", ".js", ".jsx", ".java", ".rs")


def terms(text: str) -> dict[str, int]:
    """Select at most twelve tokens without inspecting a reference patch."""
    weights: Counter[str] = Counter()
    for i, line in enumerate(text[:16384].splitlines()):
        for token in WORD.findall(line):
            if token.lower() in STOP:
                continue
            code = "_" in token or any(c.isupper() for c in token[1:])
            weights[token] += 1 + 3 * code + 2 * (i == 0)
    return dict(weights.most_common(12))


def encode(rows: object) -> bytes:
    return json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"


def pack(issue: str, candidates: list[tuple[str, str]], budget: int) -> list[dict[str, Any]]:
    """Use complete source lines and include JSON overhead in the limit."""
    if not 256 <= budget <= 1_048_576:
        raise ValueError("context budget must be 256..1048576 bytes")
    tokens = terms(issue)
    refs = trace_locations(issue)
    windows = []
    for path, body in candidates:
        lines = body.split("\n")
        rel = path.split(":", 1)[-1].removeprefix("src/")
        if not Path(rel).suffix or not body:
            continue
        scores = [sum(tokens.get(w, 0) for w in set(WORD.findall(line))) for line in lines]
        for name, number in refs:
            if len(number) < 10 and (name == rel or name.endswith("/" + rel)):
                if 1 <= int(number) <= len(lines):
                    scores[int(number) - 1] += 10000
        pivot = max(range(len(scores)), key=scores.__getitem__)
        windows.append((path, lines, pivot))
    rows: list[dict[str, Any]] = []
    for i, (path, lines, pivot) in enumerate(windows):
        share = (budget - len(encode(rows))) // (len(windows) - i)
        record = {"path": path, "start": pivot + 1, "lines": [lines[pivot]]}
        if len(encode(record)) > share:
            continue
        remaining = share - len(encode(record))
        lo = hi = pivot
        left = right = True
        while left or right:
            before = left and (not right or pivot - lo <= hi - pivot)
            pos = lo - 1 if before else hi + 1
            if 0 <= pos < len(lines):
                # JSON string plus its comma occupy exactly this many bytes.
                size = len(encode(lines[pos]))
                if size <= remaining:
                    remaining -= size
                    if before:
                        lo -= 1
                    else:
                        hi += 1
                    continue
            if before:
                left = False
            else:
                right = False
        record.update(start=lo + 1, lines=lines[lo : hi + 1])
        rows.append(record)
    if len(encode(rows)) > budget:
        raise RuntimeError("oversized context")
    return rows


def retrieve(
    db: sqlite3.Connection,
    revision: str,
    issue: str,
    hits: list[dict[str, Any]],
    budget: int,
    *,
    adaptive_mode: bool = False,
) -> list[dict[str, Any]]:
    """Refuse to mix cached paths and a different workspace revision."""
    with db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM revision WHERE id=?", (revision,)).fetchone():
            raise RuntimeError("workspace changed before context retrieval")
        sources = []
        for hit in hits:
            row = db.execute("SELECT body FROM docs WHERE path=?", (hit["path"],)).fetchone()
            if row is None:
                raise RuntimeError("missing source")
            sources.append((hit["path"], row[0]))
    if adaptive_mode:
        from .syntax_windows import adaptive

        return adaptive(issue, sources, budget)
    return pack(issue, sources, budget)

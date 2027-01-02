"""Issue-only, line-preserving Python context. No target imports or patch input."""

import ast
import re
from collections import Counter
from typing import Any

from .context_pack import WORD, encode, pack, terms, trace_locations


def anchors(issue: str, path: str, body: str) -> tuple[list[str], int, int | None]:
    lines = body.split("\n")
    weights = terms(issue)
    counts = Counter(w for line in lines for w in set(WORD.findall(line)) if w in weights)
    values = {w: weights[w] / (1 + n**0.35) for w, n in counts.items() if n}
    scores = [sum(values.get(w, 0) for w in sorted(set(WORD.findall(line)))) for line in lines]
    try:
        tree = ast.parse(body) if path.endswith(".py") else None
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        tree = None
    if tree:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = node.lineno - 1
                if start < len(scores):
                    scores[start] += 3 * weights.get(node.name, 0)
                    if node.name in weights and node.body:
                        # Reserve context near the implementation after a long docstring.
                        first = node.body[0]
                        if isinstance(first, ast.Expr) and len(node.body) > 1:
                            pos = node.body[1].lineno - 1
                            if pos < len(scores):
                                scores[pos] += 2 * weights[node.name]
    rel = path.split(":", 1)[-1].removeprefix("src/")
    for name, n in trace_locations(issue):
        if (name == rel or name.endswith("/" + rel)) and len(n) < 10 and 0 < int(n) <= len(lines):
            scores[int(n) - 1] += 10000
    for i, line in enumerate(lines):
        if re.match(r"^\s*(#|from |import )", line):
            scores[i] *= 0.35
    best = sorted(range(len(lines)), key=lambda i: -scores[i])
    primary = best[0]
    second = next((i for i in best if abs(i - primary) > 85 and scores[i] > 0), None)
    return lines, primary, second


def adaptive(issue: str, candidates: list[tuple[str, str]], budget: int) -> list[dict[str, Any]]:
    if not 256 <= budget <= 1048576:
        raise ValueError("invalid byte budget")
    if not candidates:
        return []
    if not candidates[0][0].endswith(".py"):
        return pack(issue, candidates, budget)
    windows: list[dict[str, Any]] = []

    def add(path: str, lines: list[str], pivot: int, cap: int) -> None:
        available = cap - len(encode(windows)) - 1
        row = {"path": path, "start": pivot + 1, "lines": [lines[pivot]]}
        available -= len(encode(row))
        if available < 0:
            return
        lo = hi = pivot
        for _ in range(len(lines)):
            before = pivot - lo <= (hi - pivot) * 0.5 and lo > 0 or hi == len(lines) - 1
            pos = lo - 1 if before else hi + 1
            if pos < 0 or pos >= len(lines):
                break
            available -= len(encode(lines[pos]))
            if available < 0:
                break
            lo, hi = min(lo, pos), max(hi, pos)
        windows.append(dict(path=path, start=lo + 1, lines=lines[lo : hi + 1]))

    path, source = candidates[0]
    lines, pivot, second = anchors(issue, path, source)
    split = second is not None and budget >= 2048 and len(source.encode()) > budget
    add(path, lines, pivot, int(budget * 0.64) if split else budget)
    if (
        split
        and second is not None
        and not any(r["start"] <= second + 1 < r["start"] + len(r["lines"]) for r in windows)
    ):
        add(path, lines, second, budget)
    for path, source in candidates[1:]:
        if budget - len(encode(windows)) < 256:
            break
        lines, pivot, _ = anchors(issue, path, source)
        add(path, lines, pivot, budget)
    if not windows:
        return pack(issue, candidates[:1], budget)
    assert len(encode(windows)) <= budget
    return windows

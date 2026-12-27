"""Find old run labels for statements next to a purely additive Git hunk.

An anchor is a hint that a test reached the insertion boundary. It is never
a direct observation of a new line, even if the new code always runs there.
"""

from __future__ import annotations

import ast
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Insertion:
    after: int  # zero-context diff's old-side position
    start: int  # inclusive head-side coordinates
    end: int


@dataclass
class Block:
    # A concrete statement list, e.g. one arm of an if or try.
    scope: tuple[str, ...]
    statements: list[ast.stmt]
    index: int


def _blocks(source: bytes) -> dict[int, Block]:
    """Index only statements in function bodies. A class body resets eligibility."""
    result: dict[int, Block] = {}

    def visit(node: ast.AST, scope: tuple[str, ...], active: bool) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = (*scope, node.name)
            active = not isinstance(node, ast.ClassDef)
        for _, field in ast.iter_fields(node):
            if isinstance(field, list) and field and isinstance(field[0], ast.stmt) and active:
                for index, stmt in enumerate(field):
                    if stmt.lineno not in result:
                        result[stmt.lineno] = Block(scope, field, index)
        for child in ast.iter_child_nodes(node):
            visit(child, scope, active)

    visit(ast.parse(source), (), False)
    return result


def _anchor(
    old: dict[int, Block], new: dict[int, Block], starts: list[int], patch: Insertion
) -> tuple[int, str] | None:
    i = bisect_left(starts, patch.start)
    if i == len(starts) or starts[i] > patch.end:
        return None
    group = new[starts[i]]
    suite = group.statements
    left = group.index
    previous = suite[left - 1] if left else None
    if isinstance(previous, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
        return None
    # Don't cross a branch, enter a new definition, or infer an execution
    # path from a standalone docstring or part of a multiline expression.
    right = left
    while right < len(suite) and suite[right].lineno <= patch.end:
        stmt = suite[right]
        if (
            (stmt.end_lineno or stmt.lineno) > patch.end
            or isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            or isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
        ):
            return None
        right += 1
    if right < len(suite):
        neighbor = suite[right]
        line = patch.after + neighbor.lineno - patch.end
        side = "next"
    elif isinstance(previous, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr)):
        neighbor = previous
        line = patch.after + 1 - (patch.start - neighbor.lineno)
        side = "previous"
    else:
        return None
    prior = old.get(line)
    if prior is None or group.scope != prior.scope:
        return None
    match = prior.statements[prior.index]
    if type(neighbor) is not type(match) or neighbor.col_offset != match.col_offset:
        return None
    if ast.dump(neighbor) != ast.dump(match):
        return None
    return line, side


class Anchors:
    def __init__(self) -> None:
        self.sites: list[dict[str, Any]] = []
        self.candidates: dict[str, set[int]] = defaultdict(set)

    def add(
        self,
        path: str,
        patches: list[Insertion],
        sources: tuple[bytes, bytes] | None,
        by_line: dict[int, set[str]],
    ) -> None:
        try:
            indexes = (_blocks(sources[0]), _blocks(sources[1])) if sources else None
        except (ValueError, SyntaxError, RecursionError, UnicodeError):
            indexes = None
        starts = sorted(indexes[1]) if indexes else []
        for patch in patches:
            site: dict[str, Any] = dict(
                path=path, start=patch.start, end=patch.end, status="unavailable", candidates=0
            )
            self.sites.append(site)
            if indexes is None:
                continue
            try:
                hit = _anchor(*indexes, starts, patch)
            except RecursionError:
                continue
            if hit is None:
                site["status"] = "unsupported"
                continue
            line, side = hit
            nodes = by_line.get(line, set())
            site.update(
                base_line=line,
                side=side,
                candidates=len(nodes),
                status="observed" if nodes else "unobserved",
            )
            for node in nodes:
                self.candidates[node].add(len(self.sites) - 1)

    def extend(self, picks: list[dict[str, Any]], limit: int) -> dict[str, Any]:
        """Spend spare slots only. One selector can reach several boundaries."""
        covered: set[int] = set()

        def include(node: str) -> None:
            for index in self.candidates.get(node, set()) - covered:
                self.sites[index]["selector"] = node
                covered.add(index)

        for pick in picks:
            include(pick["nodeid"])
        while len(picks) < limit and self.candidates:
            node = min(self.candidates, key=lambda n: (-len(self.candidates[n] - covered), n))
            if not self.candidates[node] - covered:
                break
            include(node)
            picks.append(dict(nodeid=node, new_hits=[]))
        return dict(
            observed=sum(s["status"] == "observed" for s in self.sites),
            selected=len(covered),
            insertions=self.sites,
        )

"""Conservative, source-only pytest eligibility for explicit backend policies.

A status of eligible means no exclusion in the model. Test collection and
execution are separate, opt-in observations on the owner's infrastructure.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class Case:
    line: int
    marks: tuple[str, ...]
    unknown: bool = False

    def state(self, excludes: frozenset[str]) -> str:
        if "skip" in self.marks or not excludes.isdisjoint(self.marks):
            return "skipped"
        return "unknown" if self.unknown else "eligible"


def _expr(node: ast.expr) -> str:
    if isinstance(node, ast.Call):
        return _expr(node.func)
    if isinstance(node, ast.Attribute):
        return _expr(node.value) + "." + node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _items(expr: ast.expr) -> list[ast.expr]:
    return expr.elts if isinstance(expr, (ast.Tuple, ast.List)) else [expr]


def _kw(node: ast.Call, name: str) -> ast.expr | None:
    return next((kw.value for kw in node.keywords if kw.arg == name), None)


def _params(node: ast.Call) -> list[tuple[str, list[ast.expr]]] | None:
    """Only explicit IDs. Never guess how a hook or pytest will stringify a value."""
    values = node.args[1] if len(node.args) >= 2 else _kw(node, "argvalues")
    if not isinstance(values, (ast.List, ast.Tuple)) or not values.elts:
        return None
    ids = _kw(node, "ids")
    if ids and (not isinstance(ids, (ast.List, ast.Tuple)) or len(ids.elts) != len(values.elts)):
        return None
    result: list[tuple[str, list[ast.expr]]] = []
    unique: set[str] = set()
    for i, value in enumerate(values.elts):
        ident = ids.elts[i] if isinstance(ids, (ast.List, ast.Tuple)) else None
        marks: list[ast.expr] = []
        if isinstance(value, ast.Call) and _expr(value) == "pytest.param":
            if mark := _kw(value, "marks"):
                marks = _items(mark)
            ident = _kw(value, "id") or ident
        elif not isinstance(value, (ast.Constant, ast.Tuple, ast.List, ast.Dict)):
            return None
        if not isinstance(ident, ast.Constant) or not isinstance(ident.value, str):
            return None
        if ident.value in unique or not re.fullmatch(r"[A-Za-z0-9_./+-]{1,120}", ident.value):
            return None
        unique.add(ident.value)
        result.append(("[" + ident.value + "]", marks))
    return result


def _case(node: Function, decorators: list[ast.expr], known: set[str], uncertain: bool) -> Case:
    marks: set[str] = set()
    for decorator in decorators:
        name = _expr(decorator)
        if not name.startswith("pytest.mark."):
            uncertain = True
            continue
        mark = name.removeprefix("pytest.mark.")
        if mark == "skipif" and isinstance(decorator, ast.Call):
            # Only a literal, single boolean condition can be settled statically.
            if len(decorator.args) == 1 and isinstance(decorator.args[0], ast.Constant):
                if decorator.args[0].value is True:
                    marks.add("skip")
                    continue
                if decorator.args[0].value is False:
                    continue
        if mark in known or mark == "skip":
            marks.add(mark)
        elif mark not in {"asyncio", "anyio", "usefixtures", "filterwarnings"}:
            uncertain = True
    return Case(node.lineno, tuple(sorted(marks)), uncertain)


def _scope(body: list[ast.stmt]) -> list[ast.expr]:
    return [
        value
        for stmt in body
        if isinstance(stmt, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in stmt.targets)
        for value in _items(stmt.value)
    ]


def cases(path: str, tree: ast.Module, known: set[str]) -> dict[str, Case]:
    out: dict[str, Case] = {}
    module = _scope(tree.body)
    dynamic = any(
        (isinstance(n, Function) and n.name == "pytest_generate_tests")
        or (
            isinstance(n, ast.Expr)
            and isinstance(n.value, ast.Call)
            and _expr(n.value) in ("pytest.skip", "pytest.importorskip")
        )
        for n in tree.body
    )

    def add(node: Function, prefix: str, extra: list[ast.expr]) -> None:
        if not node.name.startswith("test") or any(
            _expr(d) in {"pytest.fixture", "pytest_asyncio.fixture"} for d in node.decorator_list
        ):
            return
        decorators = module + extra + node.decorator_list
        params = [d for d in decorators if _expr(d) == "pytest.mark.parametrize"]
        choices = (
            _params(params[0]) if len(params) == 1 and isinstance(params[0], ast.Call) else None
        )
        uncertain = (
            dynamic
            or bool(params and not choices)
            or any(
                isinstance(n, ast.Call)
                and _expr(n) in {"pytest.skip", "pytest.importorskip", "pytest.xfail"}
                for n in ast.walk(node)
            )
        )
        rest = [d for d in decorators if d not in params]
        for suffix, marks in choices or [("", [])]:
            key = prefix + node.name + suffix
            if key in out:
                raise ValueError("Duplicate pytest node. Narrow the input to unambiguous files.")
            out[key] = _case(node, rest + marks, known, uncertain)

    for node in tree.body:
        if isinstance(node, Function):
            add(node, path + "::", [])
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            extra = node.decorator_list + _scope(node.body)
            for child in node.body:
                if isinstance(child, Function):
                    add(child, f"{path}::{node.name}::", extra)
    return out

"""Infer users of changed Python import bindings without importing the project.

Keep executed patch lines, possible users of an import, and other lines in a
candidate's source file separate. Only the first is direct patch coverage.
"""

from __future__ import annotations

import ast
import doctest
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Any

Location = tuple[str, int]
Owner = ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
MAX_SOURCE = 1024 * 1024


@dataclass(frozen=True, order=True)
class Use:
    path: str
    line: int
    name: str
    kind: str


def _bindings(tree: ast.Module) -> dict[str, tuple[str, str]]:
    """Only explicit imports directly in module scope have a known origin."""
    result = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom):
            source = "." * stmt.level + (stmt.module or "")
            for item in stmt.names:
                if item.name != "*":
                    result[item.asname or item.name] = (source, item.name)
        elif isinstance(stmt, ast.Import):
            for item in stmt.names:
                result[item.asname or item.name.split(".")[0]] = ("", item.name)
    return result


def _locals(tree: ast.AST) -> set[str]:
    # Conservative for nested scopes. A nested assignment can suppress an
    # outer use, but we avoid claiming that a shadowed name is a module import.
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def _loads(tree: ast.AST, names: set[str]) -> list[ast.Name]:
    return [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in names
    ]


def _docs(owner: Owner, key: str = "") -> dict[str, tuple[int, str]]:
    docs = {}
    doc = ast.get_docstring(owner)
    if doc and ">>>" in doc:
        docs[key] = (owner.body[0].lineno, doc)
    for node in owner.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            docs.update(_docs(node, f"{key}.{node.name}"))
    return docs


def _uses_in_prompt(doc: str, names: set[str]) -> set[str]:
    found: set[str] = set()
    try:
        for example in doctest.DocTestParser().get_examples(doc):
            prompts = ast.parse(example.source)
            names = names - _locals(prompts)
            found.update(n.id for n in _loads(prompts, names))
    except (SyntaxError, ValueError):
        return set()
    return found


def _owner(path: str, test: str) -> str | None:
    # A prior pytest doctest ID is path::dotted.module.qualified.owner.
    # Match a real module suffix rather than guessing the packaging root.
    parts = PurePosixPath(path).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    for start in range(len(parts)):
        module = ".".join(parts[start:])
        if test == module or test.startswith(module + "."):
            return test[len(module) :]
    return None


def _consumers(
    path: str,
    before: bytes,
    after: bytes,
    changed: set[int],
    by_line: dict[int, set[str]],
    same_file: set[str],
) -> dict[str, set[Use]]:
    old, new = ast.parse(before), ast.parse(after)
    current = _bindings(new)
    names = {name for name, origin in _bindings(old).items() if current.get(name) != origin}
    result: dict[str, set[Use]] = defaultdict(set)
    if not names:
        return result
    for stmt in old.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            continue
        for load in _loads(stmt, names - _locals(stmt)):
            if load.lineno not in changed:
                for node in by_line.get(load.lineno, ()):
                    result[node].add(Use(path, load.lineno, load.id, "python"))
    # Docstrings execute with a copy of module globals. Only reuse identical
    # examples belonging to the same owner and a previously observed run ID.
    prior_docs, next_docs = _docs(old), _docs(new)
    for selector in same_file:
        key = _owner(path, selector.partition("::")[2])
        if key is None or key not in prior_docs or key not in next_docs:
            continue
        line, doc = prior_docs[key]
        if doc == next_docs[key][1] and line not in changed:
            for name in _uses_in_prompt(doc, names):
                result[selector].add(Use(path, line, name, "doctest"))
    return result


class Evidence:
    def __init__(self) -> None:
        self.uses: dict[str, set[Use]] = defaultdict(set)
        self.context: dict[str, set[Location]] = defaultdict(set)
        self.skipped: list[str] = []

    def add(
        self,
        path: str,
        sources: tuple[bytes, bytes] | None,
        changed: set[int],
        by_line: dict[int, set[str]],
        same_file: set[str],
        direct: set[str],
    ) -> None:
        users: dict[str, set[Use]] = {}
        if sources is None:
            self.skipped.append(path)
        else:
            try:
                users = _consumers(path, *sources, changed, by_line, same_file)
            except (SyntaxError, ValueError, RecursionError, UnicodeError):
                self.skipped.append(path)
        for node, uses in users.items():
            self.uses[node].update(uses)
        # Other source lines only distinguish tests already tied to this file.
        excluded = changed | {site.line for uses in users.values() for site in uses}
        eligible = direct | users.keys()
        for line, nodes in by_line.items():
            if line not in excluded:
                for node in nodes & eligible:
                    self.context[node].add((path, line))

    def extend(self, picks: list[dict[str, Any]], direct: set[str], limit: int) -> None:
        """Keep the greedy prefix intact. Fill only unused slots with fresh evidence."""
        explained: set[Use] = set()
        seen: set[Location] = set()
        remaining = direct | self.uses.keys()

        def include(pick: dict[str, Any]) -> None:
            node = pick["nodeid"]
            uses = self.uses.get(node, set()) - explained
            extra = self.context.get(node, set()) - seen
            pick.update(new_uses=[asdict(site) for site in sorted(uses)], other_lines=len(extra))
            explained.update(uses)
            seen.update(extra)
            remaining.remove(node)

        def score(node: str) -> tuple[int, int, str]:
            return (
                -len(self.uses.get(node, set()) - explained),
                -len(self.context.get(node, set()) - seen),
                node,
            )

        for direct_pick in picks:
            include(direct_pick)
        while remaining and len(picks) < limit:
            node = min(remaining, key=score)
            if score(node)[:2] == (0, 0):
                break
            pick: dict[str, Any] = dict(nodeid=node, new_hits=[])
            include(pick)
            picks.append(pick)

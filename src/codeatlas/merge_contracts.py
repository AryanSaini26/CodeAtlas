"""Advisory cross-file merge check for consumers unpacking a changed tuple API."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from codeatlas.backend_diff import python_paths, python_trees
from codeatlas.revision_impact import pin


@dataclass
class Snapshot:
    # Qualify the exported name by module, and the consumer by path and
    # binding. Match across line shifts without matching unrelated modules.
    returns: dict[str, tuple[str, int, ast.expr]] = field(default_factory=dict)
    uses: dict[tuple[str, str, bool, int], int] = field(default_factory=dict)


def _snapshot(repo: Path, ref: str, paths: list[str]) -> Snapshot:
    snap = Snapshot()
    ambiguous = set()
    for path, _, tree in python_trees(repo, ref, paths):
        module = (
            path.removeprefix("src/")
            .removesuffix(".py")
            .replace("/", ".")
            .removesuffix(".__init__")
        )
        aliases = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.returns is not None:
                key = module + "." + node.name
                if key in snap.returns:
                    ambiguous.add(key)
                snap.returns[key] = (path, node.lineno, node.returns)
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                for item in node.names:
                    aliases[item.asname or item.name] = node.module + "." + item.name
        for use in ast.walk(tree):
            if isinstance(use, ast.Assign) and len(use.targets) == 1:
                target, value, each = use.targets[0], use.value, False
            elif isinstance(use, (ast.For, ast.comprehension)):
                target, value, each = use.target, use.iter, True
            else:
                continue
            if not isinstance(target, (ast.Tuple, ast.List)) or any(
                isinstance(e, ast.Starred) for e in target.elts
            ):
                continue
            if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
                continue
            if func := aliases.get(value.func.id):
                snap.uses[(path, func, each, len(target.elts))] = value.lineno
    for key in ambiguous:
        snap.returns.pop(key)
    return snap


def _arity(node: ast.expr, each: bool) -> int | None:
    if each:
        if not isinstance(node, ast.Subscript):
            return None
        node = node.slice
    if not isinstance(node, ast.Subscript):
        return None
    kind = node.value
    name = (
        kind.id
        if isinstance(kind, ast.Name)
        else kind.attr
        if isinstance(kind, ast.Attribute)
        else ""
    )
    if name not in {"Tuple", "tuple"}:
        return None
    if not isinstance(node.slice, ast.Tuple):
        return 1
    if any(isinstance(arg, ast.Constant) and arg.value is Ellipsis for arg in node.slice.elts):
        return None
    return len(node.slice.elts)


def inspect_merge(
    repo: Path, base: str, peer: str, head: str, files: tuple[str, ...]
) -> dict[str, Any]:
    """Require the caller and definition to cross from opposite source revisions."""
    refs = {"base": pin(repo, base), "peer": pin(repo, peer), "head": pin(repo, head)}
    selected = python_paths(repo, refs, files, tests_only=False)
    snapshots = {key: _snapshot(repo, rev, selected) for key, rev in refs.items()}
    current = snapshots["head"]
    warnings = []
    for key, line in sorted(current.uses.items()):
        path, name, each, width = key
        for side, other in (("base", "peer"), ("peer", "base")):
            old, other_parent = snapshots[side], snapshots[other]
            if key not in old.uses or key in other_parent.uses:
                continue
            if not all(name in snap.returns for snap in (old, other_parent, current)):
                continue
            origin = old.returns[name][2]
            producer, defined, now = current.returns[name]
            if producer == path or _arity(origin, each) != width or _arity(now, each) == width:
                continue
            try:
                if ast.dump(now) != ast.dump(other_parent.returns[name][2]):
                    continue
                before, after = ast.unparse(origin), ast.unparse(now)
            except RecursionError as exc:
                raise ValueError("Annotation exceeds the nesting limit.") from exc
            warnings.append(
                dict(
                    caller=path,
                    line=line,
                    consumer_parent=side,
                    producer=producer,
                    definition=defined,
                    api=name,
                    producer_parent=other,
                    before=before,
                    after=after,
                    unpack="items" if each else "value",
                    width=width,
                )
            )
    return {
        "schema": "stratum.merge-contracts.v1",
        "refs": refs,
        "files": selected,
        "warnings": warnings,
    }


def render(report: dict[str, Any]) -> str:
    lines = ["Review tuple contracts in the proposed merge. Keep required CI."]
    for item in report["warnings"]:
        lines.append(
            f"{item['caller']}:{item['line']} ({item['consumer_parent']}) unpacks "
            f"{item['width']} fields from {item['api']} · {item['before']} → {item['after']} "
            f"at {item['producer']}:{item['definition']} ({item['producer_parent']})"
        )
    if not report["warnings"]:
        lines.append("No matching cross-parent tuple changes found in scope.")
    return "\n".join(lines)

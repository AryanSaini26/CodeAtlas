"""Advisory, revision-specific Python import paths. Never import or run target code."""

import ast
import subprocess
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from codeatlas.investigation.report import Definition, _parse
from codeatlas.investigation.workspace_search import snapshot


def pin(repo: Path, ref: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        cwd=repo,
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise ValueError("Could not resolve a PR revision.")
    return result.stdout.strip()


def _module(path: str) -> str:
    return path.removeprefix("src/").removesuffix(".py").removesuffix("/__init__").replace("/", ".")


@dataclass
class _Graph:
    modules: dict[str, str] = field(default_factory=dict)
    definitions: dict[str, int] = field(default_factory=dict)
    edges: set[tuple[str, str]] = field(default_factory=set)
    calls: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    skipped: set[str] = field(default_factory=set)


def _imports(
    tree: ast.Module, path: str, modules: dict[str, str]
) -> tuple[dict[str, str], set[str]]:
    names: dict[str, str] = {}
    imports = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                names[alias.asname or root] = alias.name if alias.asname else root
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = node.module or ""
            if node.level:
                package = _module(path).split(".")
                if not path.endswith("/__init__.py"):
                    package.pop()
                if node.level > len(package):
                    continue
                prefix = ".".join(
                    package[: len(package) + 1 - node.level] + ([prefix] if prefix else [])
                )
            for alias in node.names:
                target = f"{prefix}.{alias.name}"
                names[alias.asname or alias.name] = target
                imports.add(target if target in modules else prefix)
    return names, {modules[m] for m in imports if m in modules and modules[m] != path}


def _graph(repo: Path, rev: str, callers: bool) -> _Graph:
    graph = _Graph()
    paths = (
        subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "-z", rev], cwd=repo)
        .decode(errors="replace")
        .split("\0")
    )
    candidates: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        if path.endswith(".py"):
            candidates[_module(path)].append(path)
    if not candidates:
        return graph
    graph.modules = {m: files[0] for m, files in candidates.items() if len(files) == 1}
    graph.skipped.update(path for paths in candidates.values() for path in paths)
    for path, raw in snapshot(repo, rev, tests=True):
        module = _module(path)
        if module not in graph.modules:
            continue
        tree = _parse(raw.decode(errors="replace"))
        if not tree:
            continue
        graph.skipped.discard(path)
        for node in tree.body:
            if isinstance(node, Definition):
                graph.definitions[module + "." + node.name] = node.lineno
        bindings, imports = _imports(tree, path, graph.modules)
        graph.edges.update((path, target) for target in imports)
        if callers:
            for call in ast.walk(tree):
                if not isinstance(call, ast.Call):
                    continue
                fn = call.func
                attrs = []
                while isinstance(fn, ast.Attribute):
                    attrs.append(fn.attr)
                    fn = fn.value
                if isinstance(fn, ast.Name) and fn.id in bindings:
                    name = ".".join([bindings[fn.id], *reversed(attrs)])
                    graph.calls[name].append(f"{path}:{call.lineno}")
    return graph


def _cycles(before: _Graph, after: _Graph) -> list[list[str]]:
    """One shortest closing path per added edge, deduplicating rotations."""
    outgoing: dict[str, list[str]] = defaultdict(list)
    for src, dst in sorted(after.edges):
        outgoing[src].append(dst)
    found: set[tuple[str, ...]] = set()
    for src, dst in sorted(after.edges - before.edges):
        if src in before.skipped or dst in before.skipped:
            continue
        queue = deque([[dst]])
        seen = {dst}
        while queue:
            route = queue.popleft()
            if route[-1] == src:
                pivot = route.index(min(route))
                found.add(tuple(route[pivot:] + route[:pivot]))
                break
            for target in outgoing[route[-1]]:
                if target not in seen:
                    seen.add(target)
                    queue.append([*route, target])
    return [[*cycle, cycle[0]] for cycle in sorted(found)]


def compare(repo: Path, base: str, head: str, changed: list[str]) -> dict[str, Any]:
    """Read two committed snapshots, including definitions deleted from the head graph."""
    before, after = _graph(repo, base, False), _graph(repo, head, True)
    removed = []
    unavailable = {_module(path) for path in after.skipped}
    for symbol in sorted(before.definitions.keys() - after.definitions.keys()):
        module = symbol.rsplit(".", 1)[0]
        path = before.modules[module]
        if module in unavailable:
            continue
        if symbol in after.calls:
            removed.append(
                dict(
                    symbol=symbol,
                    source=f"{path}:{before.definitions[symbol]}",
                    references=sorted(after.calls[symbol])[:5],
                )
            )
    incoming: dict[str, list[str]] = defaultdict(list)
    for src, dst in sorted(after.edges):
        incoming[dst].append(src)
    paths: list[list[str]] = []
    tests: list[list[str]] = []
    for target in sorted(set(changed) & set(incoming)):
        queue = deque([[target]])
        seen = {target}
        while queue:
            route = queue.popleft()
            for src in incoming[route[0]]:
                if src in seen:
                    continue
                seen.add(src)
                chain = [src, *route]
                name = Path(src).name
                group = tests if name.startswith("test_") or name.endswith("_test.py") else paths
                group.append(chain)
                if len(chain) < 3:
                    queue.append(chain)
    return dict(
        base=base,
        head=head,
        cycles=_cycles(before, after),
        removed=removed,
        paths=paths,
        tests=tests,
        skipped=sorted(before.skipped | after.skipped),
    )


def markdown(data: dict[str, Any]) -> list[str]:
    def code(value: str) -> str:
        return "`" + " ".join(value.replace("`", "'").splitlines()) + "`"

    lines = [
        "",
        "**Python import evidence**",
        "",
        f"`{data['base'][:12]}` → `{data['head'][:12]}` · "
        f"{len(data['skipped'])} files skipped. Static matches are advisory.",
    ]
    for row in data["removed"][:5]:
        lines.append(
            f"- Removed {code(row['symbol'])} at {code(row['source'])}. "
            "Possible calls at head " + ", ".join(map(code, row["references"]))
        )
    for key, label in (("cycles", "Added cycle"), ("tests", "Test import"), ("paths", "Importer")):
        for chain in data[key][:5]:
            lines.append("- " + label + " · " + " → ".join(map(code, chain)))
    return lines

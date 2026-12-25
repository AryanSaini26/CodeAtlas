"""MCP server exposing CodeAtlas knowledge graph tools."""

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.fastmcp import FastMCP

from codeatlas.graph.export import ExportOptions, export_dot, export_json, export_mermaid
from codeatlas.graph.store import GraphStore

if TYPE_CHECKING:
    from codeatlas.search.embeddings import SemanticIndex

mcp = FastMCP("codeatlas")

_store: GraphStore | None = None
_semantic: "SemanticIndex | None" = None


def get_store() -> GraphStore:
    global _store
    if _store is None:
        db_path = Path(".codeatlas/graph.db")
        if not db_path.exists():
            raise RuntimeError("No graph database found. Run 'codeatlas index' first.")
        _store = GraphStore(db_path, read_only=True)
    return _store


def set_store(store: GraphStore | None) -> None:
    """Inject a store instance (used by CLI and tests)."""
    global _store, _semantic
    _store = store
    _semantic = None


_VALID_SYMBOL_KINDS = frozenset(
    {
        "function",
        "method",
        "class",
        "interface",
        "constant",
        "variable",
        "import",
        "module",
        "type_alias",
        "enum",
        "namespace",
        "struct",
        "trait",
    }
)
_MAX_LIMIT = 500


def _validation_error(field: str, message: str, value: Any = None) -> str:
    """Build a structured JSON error response for a bad MCP tool input."""
    payload: dict[str, Any] = {"error": message, "field": field}
    if value is not None:
        payload["value"] = value
    return json.dumps(payload)


def _validate_limit(limit: int, field: str = "limit") -> int | str:
    """Clamp a limit to [1, 500]. Returns the int, or a JSON error string."""
    if type(limit) is not int or limit < 1:
        return _validation_error(field, f"{field} must be a positive integer", limit)
    return min(limit, _MAX_LIMIT)


def _validate_kind(kind: str, field: str = "kind") -> str:
    """Lowercase + check against the known symbol kinds. Returns the kind or a JSON error."""
    if not isinstance(kind, str) or not kind.strip():
        return _validation_error(field, f"{field} must be a non-empty string", kind)
    normalized = kind.strip().lower()
    if normalized not in _VALID_SYMBOL_KINDS:
        return _validation_error(
            field,
            f"{field} must be one of {sorted(_VALID_SYMBOL_KINDS)}",
            kind,
        )
    return normalized


def get_semantic_index() -> "SemanticIndex":
    global _semantic
    if _semantic is None:
        try:
            from codeatlas.search.embeddings import SemanticIndex
        except ImportError as e:
            raise RuntimeError(
                "Semantic search requires extra dependencies. "
                "Install with: pip install '.[search]' from the Stratum checkout"
            ) from e
        _semantic = SemanticIndex()
        store = get_store()
        db_path = Path(".codeatlas")
        if not _semantic.load(db_path):
            _semantic.build_from_store(store)
            db_path.mkdir(parents=True, exist_ok=True)
            _semantic.save(db_path)
    return _semantic


@mcp.tool()
def get_file_overview(path: str) -> str:
    """Get a structural summary of a source file: all symbols, their kinds, and line numbers."""
    store = get_store()
    symbols = store.get_symbols_in_file(path)
    if not symbols:
        return json.dumps({"error": f"No symbols found for {path}"})

    result = {
        "file": path,
        "symbol_count": len(symbols),
        "symbols": [
            {
                "name": s.qualified_name,
                "kind": s.kind.value,
                "line": s.span.start.line + 1,
                "signature": s.signature,
                "docstring": s.docstring,
            }
            for s in symbols
        ],
    }
    return json.dumps(result, indent=2)


@mcp.tool()
def get_dependencies(symbol_name: str) -> str:
    """Find what a symbol depends on and what depends on it.

    Accepts a symbol name (e.g. 'UserService') and returns incoming/outgoing relationships.
    """
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    results = []
    for sym in matches:
        outgoing = store.get_dependencies(sym.id)
        incoming = store.get_dependents(sym.id)
        results.append(
            {
                "symbol": sym.qualified_name,
                "file": sym.file_path,
                "depends_on": [{"target": r.target_id, "kind": r.kind.value} for r in outgoing],
                "depended_by": [{"source": r.source_id, "kind": r.kind.value} for r in incoming],
            }
        )
    return json.dumps(results, indent=2)


@mcp.tool()
def trace_call_chain(symbol_name: str, max_depth: int = 5) -> str:
    """Trace the full call graph starting from a symbol.

    Shows what functions/methods are called transitively.
    """
    if type(max_depth) is not int or max_depth < 1:
        return _validation_error("max_depth", "Invalid max_depth", max_depth)
    max_depth = min(max_depth, 32)
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    sym = matches[0]
    chain = store.trace_call_chain(sym.id, max_depth=max_depth)
    return json.dumps(
        {
            "symbol": sym.qualified_name,
            "file": sym.file_path,
            "call_chain": chain,
        },
        indent=2,
    )


@mcp.tool()
def get_impact_analysis(symbol_name: str, max_depth: int = 5) -> str:
    """Analyze what would be affected if a symbol changes.

    Traces reverse dependencies to find all callers/importers.
    """
    if type(max_depth) is not int or max_depth < 1:
        return _validation_error("max_depth", "Invalid max_depth", max_depth)
    max_depth = min(max_depth, 32)
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    sym = matches[0]
    impact = store.get_impact_analysis(sym.id, max_depth=max_depth)
    return json.dumps(
        {
            "symbol": sym.qualified_name,
            "file": sym.file_path,
            "affected": impact,
        },
        indent=2,
    )


@mcp.tool()
def search_symbols(
    query: str,
    limit: int = 20,
    file_filter: str | None = None,
    kind_filter: str | None = None,
) -> str:
    """Search for symbols by name, docstring, or signature using full-text search.

    Args:
        query: Search terms (supports camelCase and underscore expansion automatically)
        limit: Maximum results to return
        file_filter: Restrict to files whose path contains this substring (e.g. 'src/auth/')
        kind_filter: Restrict to one or more symbol kinds — comma-separated to match multiple
                     (e.g. 'function' or 'class,interface'). Valid values: function, method,
                     class, interface, constant, variable, import, module, type_alias, enum,
                     namespace
    """
    if not isinstance(query, str) or not query.strip():
        return _validation_error("query", "query must be a non-empty string", query)
    clamped = _validate_limit(limit)
    if isinstance(clamped, str):
        return clamped
    store = get_store()
    # Parse comma-separated kind list (e.g. "class,interface" → ["class", "interface"])
    parsed_kind: str | list[str] | None = None
    if kind_filter:
        parts = [k.strip().lower() for k in kind_filter.split(",") if k.strip()]
        for p in parts:
            if p not in _VALID_SYMBOL_KINDS:
                return _validation_error(
                    "kind_filter",
                    f"kind_filter contains unknown kind '{p}'; "
                    f"valid: {sorted(_VALID_SYMBOL_KINDS)}",
                    kind_filter,
                )
        parsed_kind = parts[0] if len(parts) == 1 else parts
    results = store.search(query, limit=clamped, file_filter=file_filter, kind_filter=parsed_kind)
    return json.dumps(
        {
            "query": query,
            "count": len(results),
            "results": [
                {
                    "name": s.qualified_name,
                    "kind": s.kind.value,
                    "file": s.file_path,
                    "line": s.span.start.line + 1,
                    "signature": s.signature,
                    "docstring": s.docstring,
                }
                for s in results
            ],
        },
        indent=2,
    )


@mcp.tool()
def get_agent_context(
    query: str,
    budget_tokens: int = 2000,
    limit: int = 10,
    mode: str = "pagerank",
) -> str:
    """Return a ranked, token-budgeted context pack for an AI coding agent.

    The pack includes matching symbols, incoming/outgoing relationships with
    confidence labels, and compact file summaries.
    """
    if type(budget_tokens) is not int or budget_tokens < 1:
        return _validation_error("budget_tokens", "Invalid budget_tokens", budget_tokens)
    budget_tokens = min(budget_tokens, 32768)
    if not isinstance(query, str) or not query.strip():
        return _validation_error("query", "query must be a non-empty string", query)
    if budget_tokens < 128:
        return _validation_error("budget_tokens", "budget_tokens must be >= 128", budget_tokens)
    validated_limit = _validate_limit(limit)
    if isinstance(validated_limit, str):
        return validated_limit
    from codeatlas.agent_context import VALID_CONTEXT_MODES, build_context_pack

    if mode not in VALID_CONTEXT_MODES:
        return _validation_error(
            "mode", f"mode must be one of: {', '.join(VALID_CONTEXT_MODES)}", mode
        )

    pack = build_context_pack(
        get_store(),
        query,
        budget_tokens=budget_tokens,
        limit=validated_limit,
        mode=mode,
    )
    return json.dumps(pack, indent=2)


@mcp.tool()
def get_symbol_details(symbol_name: str) -> str:
    """Get full metadata and relationship summary for a named symbol in one call.

    Returns signature, docstring, decorators, location, and all incoming/outgoing
    relationships — eliminating the need to chain get_file_overview + get_dependencies.

    Args:
        symbol_name: Exact or partial symbol name (e.g. 'UserService', 'parse_file')
    """
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    results = []
    for sym in matches:
        deps = store.get_dependencies(sym.id)
        dependents = store.get_dependents(sym.id)
        results.append(
            {
                "id": sym.id,
                "name": sym.name,
                "qualified_name": sym.qualified_name,
                "kind": sym.kind.value,
                "file": sym.file_path,
                "line": sym.span.start.line + 1,
                "language": sym.language,
                "signature": sym.signature,
                "docstring": sym.docstring,
                "decorators": sym.decorators,
                "relationships": {
                    "outgoing_count": len(deps),
                    "incoming_count": len(dependents),
                    "depends_on": [{"target_id": r.target_id, "kind": r.kind.value} for r in deps],
                    "depended_by": [
                        {"source_id": r.source_id, "kind": r.kind.value} for r in dependents
                    ],
                },
            }
        )
    return json.dumps({"query": symbol_name, "count": len(results), "symbols": results}, indent=2)


@mcp.tool()
def list_symbols_by_kind(
    kind: str,
    file_filter: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> str:
    """List all symbols of a specific kind across the codebase.

    Useful for getting a complete inventory: 'show me all classes',
    'show me all interfaces', 'show me all functions in src/api/'.

    Args:
        kind: One of: function, method, class, interface, constant, variable,
              import, module, type_alias, enum, namespace
        file_filter: Optional path substring to restrict results (e.g. 'src/api/')
        limit: Maximum number of results per page (default 100, max 500)
        offset: Number of results to skip for pagination (default 0)
    """
    if type(offset) is not int or offset < 0:
        return _validation_error("offset", "Invalid offset", offset)
    validated = _validate_kind(kind)
    if validated.startswith("{"):
        return validated
    clamped = _validate_limit(limit)
    if isinstance(clamped, str):
        return clamped
    if not isinstance(offset, int) or offset < 0:
        return _validation_error("offset", "offset must be a non-negative integer", offset)
    store = get_store()
    # Fetch one extra row to detect whether another page exists.
    probe = store.get_symbols_by_kind(
        validated, file_filter=file_filter, limit=clamped + 1, offset=offset
    )
    has_more = len(probe) > clamped
    results = probe[:clamped]
    return json.dumps(
        {
            "kind": validated,
            "file_filter": file_filter,
            "count": len(results),
            "offset": offset,
            "has_more": has_more,
            "next_offset": offset + len(results) if has_more else None,
            "symbols": [
                {
                    "name": s.qualified_name,
                    "file": s.file_path,
                    "line": s.span.start.line + 1,
                    "signature": s.signature,
                    "docstring": s.docstring,
                }
                for s in results
            ],
        },
        indent=2,
    )


@mcp.tool()
def get_module_overview(directory: str) -> str:
    """Get a summary of all symbols in a directory/module.

    Shows file structure and public API at a glance.
    """
    store = get_store()
    overview = store.get_module_overview(directory)
    return json.dumps(overview, indent=2)


@mcp.tool()
def get_file_dependencies(path: str) -> str:
    """Show what files a given file depends on and what files depend on it."""
    store = get_store()
    deps = store.get_file_dependencies(path)
    return json.dumps({"file": path, **deps}, indent=2)


@mcp.tool()
def get_graph_stats() -> str:
    """Get summary statistics of the indexed knowledge graph.

    Returns file/symbol/relationship counts plus breakdowns by language and symbol kind.
    """
    store = get_store()
    with store.read_snapshot():
        stats: dict[str, Any] = dict(store.get_stats())
        stats["languages"] = store.get_language_breakdown()
        stats["kinds"] = store.get_kind_breakdown()
    return json.dumps(stats, indent=2)


@mcp.tool()
def export_graph(format: str = "json", file_filter: str | None = None) -> str:
    """Export the knowledge graph in DOT (Graphviz), JSON (D3.js), or Mermaid format.

    Args:
        format: 'dot', 'json', or 'mermaid'
        file_filter: Only include symbols from files matching this prefix
    """
    store = get_store()
    opts = ExportOptions(file_filter=file_filter)
    if format == "dot":
        return export_dot(store, opts)
    if format == "mermaid":
        return export_mermaid(store, opts)
    return export_json(store, opts)


@mcp.tool()
def detect_circular_dependencies() -> str:
    """Detect circular dependencies (import/call cycles) in the codebase.

    Returns cycles where A depends on B depends on C depends on A.
    Useful for identifying architectural issues.
    """
    store = get_store()
    cycles = store.detect_cycles()
    return json.dumps(
        {
            "cycle_count": len(cycles),
            "cycles": [{"symbols": cycle, "length": len(cycle)} for cycle in cycles],
        },
        indent=2,
    )


@mcp.tool()
def find_dead_code() -> str:
    """Find symbols that are never referenced by anything else (potential dead code).

    Returns functions, classes, and methods with zero incoming relationships.
    Excludes entry points like main, __init__, and module-level imports.
    """
    store = get_store()
    unused = store.find_unused_symbols()
    return json.dumps(
        {
            "count": len(unused),
            "unused_symbols": [
                {
                    "name": s.qualified_name,
                    "kind": s.kind.value,
                    "file": s.file_path,
                    "line": s.span.start.line + 1,
                }
                for s in unused
            ],
        },
        indent=2,
    )


@mcp.tool()
def analyze_complexity(limit: int = 20) -> str:
    """Analyze symbol coupling by computing degree centrality.

    Returns the most connected symbols (highest in-degree + out-degree),
    which are the most critical and potentially most complex parts of the codebase.
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    centrality = store.get_symbol_centrality(limit=limit)
    return json.dumps(
        {
            "count": len(centrality),
            "symbols": centrality,
        },
        indent=2,
    )


@mcp.tool()
def find_path_between_symbols(source: str, target: str, max_depth: int = 10) -> str:
    """Find the shortest dependency path between two symbols.

    Args:
        source: Name of the starting symbol
        target: Name of the destination symbol
        max_depth: Maximum path length to search
    """
    if type(max_depth) is not int or max_depth < 1:
        return _validation_error("max_depth", "Invalid max_depth", max_depth)
    max_depth = min(max_depth, 32)
    store = get_store()
    src_matches = store.find_symbols_by_name(source)
    tgt_matches = store.find_symbols_by_name(target)

    if not src_matches:
        return json.dumps({"error": f"Source symbol '{source}' not found"})
    if not tgt_matches:
        return json.dumps({"error": f"Target symbol '{target}' not found"})

    src_sym = src_matches[0]
    tgt_sym = tgt_matches[0]
    path = store.find_path(src_sym.id, tgt_sym.id, max_depth=max_depth)

    if path is None:
        return json.dumps(
            {
                "source": src_sym.qualified_name,
                "target": tgt_sym.qualified_name,
                "path": None,
                "message": "No path found between these symbols",
            }
        )

    return json.dumps(
        {
            "source": src_sym.qualified_name,
            "target": tgt_sym.qualified_name,
            "path": path,
            "length": len(path) - 1,
        },
        indent=2,
    )


@mcp.tool()
def get_file_coupling(limit: int = 20) -> str:
    """Analyze coupling between files based on cross-file relationships.

    Returns file pairs ranked by how many relationships exist between them.
    High coupling between files may indicate they should be merged or refactored.
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    coupling = store.get_file_coupling(limit=limit)
    return json.dumps(
        {
            "count": len(coupling),
            "file_pairs": coupling,
        },
        indent=2,
    )


@mcp.tool()
def get_change_impact(repo_path: str = ".", ref: str = "HEAD", max_depth: int = 3) -> str:
    """Analyze the impact of current git changes on the codebase.

    Detects which files/symbols changed in the current git diff, then traces
    reverse dependencies to find all affected symbols and files.

    Args:
        repo_path: Path to the git repository
        ref: Git ref to diff against (default: HEAD for uncommitted changes)
        max_depth: How deep to trace reverse dependencies
    """
    if type(max_depth) is not int or max_depth < 1:
        return _validation_error("max_depth", "Invalid max_depth", max_depth)
    max_depth = min(max_depth, 32)
    from pathlib import Path

    from codeatlas.git_integration import analyze_change_impact

    store = get_store()
    result = analyze_change_impact(store, Path(repo_path), ref=ref, max_depth=max_depth)

    return json.dumps(
        {
            "changed_files": result.changed_files,
            "changed_symbols": [
                {
                    "name": cs.symbol.qualified_name,
                    "kind": cs.symbol.kind.value,
                    "file": cs.symbol.file_path,
                    "line": cs.symbol.span.start.line + 1,
                    "change_type": cs.change_type,
                }
                for cs in result.changed_symbols
            ],
            "affected_symbols": [
                {
                    "name": s.qualified_name,
                    "kind": s.kind.value,
                    "file": s.file_path,
                    "line": s.span.start.line + 1,
                }
                for s in result.affected_symbols
            ],
            "affected_files": result.affected_files,
        },
        indent=2,
    )


@mcp.tool()
def find_similar_code(query: str, limit: int = 10) -> str:
    """Natural language search across the codebase using semantic similarity.

    Examples: "find all places where we handle authentication errors",
    "show me the database connection setup"
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    sem = get_semantic_index()
    results = sem.search(query, store, limit=limit)
    return json.dumps(
        {
            "query": query,
            "count": len(results),
            "results": [
                {
                    "name": sym.qualified_name,
                    "kind": sym.kind.value,
                    "file": sym.file_path,
                    "line": sym.span.start.line + 1,
                    "signature": sym.signature,
                    "docstring": sym.docstring,
                    "score": round(score, 4),
                }
                for sym, score in results
            ],
        },
        indent=2,
    )


@mcp.tool()
def find_by_decorator(
    decorator_name: str,
    file_filter: str | None = None,
    limit: int = 50,
) -> str:
    """Find all symbols that have a specific decorator or annotation.

    Useful for questions like "which functions are cached?", "find all route handlers",
    or "show me all abstract methods".

    Args:
        decorator_name: Partial or full decorator name (e.g. 'cached_property', 'route', 'Override')
        file_filter: Optional path substring to restrict results (e.g. 'src/api/')
        limit: Maximum number of results to return
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    results = store.find_symbols_by_decorator(decorator_name, file_filter=file_filter, limit=limit)
    return json.dumps(
        {
            "decorator": decorator_name,
            "file_filter": file_filter,
            "count": len(results),
            "symbols": [
                {
                    "name": s.qualified_name,
                    "kind": s.kind.value,
                    "file": s.file_path,
                    "line": s.span.start.line + 1,
                    "decorators": s.decorators,
                    "signature": s.signature,
                }
                for s in results
            ],
        },
        indent=2,
    )


@mcp.tool()
def get_symbol_history(
    symbol_name: str,
    repo_path: str = ".",
    max_commits: int = 10,
) -> str:
    """Get the git commit history for a symbol — who changed it, when, and why.

    Shows commits that touched the file containing the symbol, filtered to the
    symbol's line range. Useful for understanding why code evolved and who to ask.

    Args:
        symbol_name: Name of the symbol to look up
        repo_path: Path to the git repository (default: current directory)
        max_commits: Maximum number of commits to return
    """
    if type(max_commits) is not int or max_commits < 1:
        return _validation_error("max_commits", "Invalid max_commits", max_commits)
    max_commits = min(max_commits, 100)
    import subprocess

    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    sym = matches[0]
    start_line = sym.span.start.line + 1
    end_line = sym.span.end.line + 1

    try:
        result = subprocess.run(
            [
                "git",
                "log",
                f"-{max_commits}",
                "--pretty=format:%H%x1f%an%x1f%ae%x1f%ad%x1f%s",
                "--date=short",
                f"-L{start_line},{end_line}:{sym.file_path}",
            ],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=15,
        )
        raw = result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        raw = ""

    commits: list[dict[str, Any]] = []
    if raw:
        for line in raw.splitlines():
            if not line or "\x1f" not in line:
                continue
            parts = line.split("\x1f", 4)
            if len(parts) == 5:
                commits.append(
                    {
                        "hash": parts[0][:8],
                        "author": parts[1],
                        "email": parts[2],
                        "date": parts[3],
                        "message": parts[4],
                    }
                )

    return json.dumps(
        {
            "symbol": sym.qualified_name,
            "kind": sym.kind.value,
            "file": sym.file_path,
            "lines": f"{start_line}-{end_line}",
            "commit_count": len(commits),
            "commits": commits,
        },
        indent=2,
    )


@mcp.tool()
def get_symbol_diff(since_ref: str, repo_path: str = ".") -> str:
    """Compare symbols between a git ref and the current working tree.

    Classifies every symbol in files that changed as added, removed, or
    modified (qualified_name exists in both versions but the span or
    signature changed). Much more precise than file-level diffs when you
    want to answer "what functions did this branch actually change?"

    Args:
        since_ref: Git ref to compare against (commit SHA, branch, or HEAD~N)
        repo_path: Path to the git repository (default: current directory)
    """
    from pathlib import Path as _Path

    from codeatlas.git_integration import compute_symbol_diff

    result = compute_symbol_diff(_Path(repo_path), since_ref=since_ref)
    return json.dumps(
        {
            "since_ref": since_ref,
            "added": result["added"],
            "removed": result["removed"],
            "modified": result["modified"],
        },
        indent=2,
    )


@mcp.tool()
def get_pagerank(limit: int = 20, kind_filter: str | None = None) -> str:
    """Rank symbols by PageRank importance.

    Unlike raw degree (``get_hotspots``/hub analysis), PageRank weights a
    symbol by the importance of the symbols that point at it. Surfaces
    quiet-but-critical APIs whose incoming edges all come from load-bearing
    callers.

    Args:
        limit: Maximum number of symbols to return (default 20)
        kind_filter: Optional symbol kind filter (e.g. "class", "function")
    """
    clamped = _validate_limit(limit)
    if isinstance(clamped, str):
        return clamped
    if kind_filter is not None:
        validated = _validate_kind(kind_filter, field="kind_filter")
        if validated.startswith("{"):
            return validated
        kind_filter = validated
    store = get_store()
    ranking = store.get_pagerank_ranking(limit=clamped, kind_filter=kind_filter)
    return json.dumps({"count": len(ranking), "ranking": ranking}, indent=2)


@mcp.tool()
def get_hotspots(repo_path: str = ".", limit: int = 20) -> str:
    """Identify the highest-risk files by combining git churn with graph in-degree.

    A file that changes frequently AND is heavily depended upon is a hotspot —
    it's both likely to introduce bugs and likely to break many callers when it does.

    Args:
        repo_path: Path to the git repository (default: current directory)
        limit: Maximum number of hotspot files to return
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    hotspots = store.get_hotspots(repo_path=repo_path, limit=limit)
    return json.dumps(
        {
            "count": len(hotspots),
            "hotspots": hotspots,
        },
        indent=2,
    )


@mcp.tool()
def get_symbol_coverage(symbol_name: str) -> str:
    """Find which test functions/files reference a given symbol.

    Checks the is_test flag on callers to build a test-coverage map for a symbol.
    Returns which test files cover it and via what relationship (CALLS, IMPORTS, etc.).

    Args:
        symbol_name: The name of the symbol to look up
    """
    store = get_store()
    result = store.get_symbol_coverage(symbol_name)
    return json.dumps(result, indent=2)


@mcp.tool()
def get_api_surface(file_filter: str | None = None, limit: int = 200) -> str:
    """Return all public non-test symbols — the exported API of the codebase.

    Excludes symbols starting with '_' (private by convention), imports, variables,
    and anything in test files. Useful for generating documentation or writing a client.

    Args:
        file_filter: Only include symbols from files matching this path prefix
        limit: Maximum number of symbols to return (default 200)
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    symbols = store.get_api_surface(file_filter=file_filter, limit=limit)
    by_file: dict[str, list[dict[str, Any]]] = {}
    for s in symbols:
        by_file.setdefault(s.file_path, []).append(
            {
                "name": s.name,
                "qualified_name": s.qualified_name,
                "kind": s.kind.value,
                "line": s.span.start.line + 1,
                "signature": s.signature,
                "docstring": s.docstring,
            }
        )
    return json.dumps(
        {
            "total": len(symbols),
            "file_filter": file_filter,
            "files": [
                {"file": fp, "count": len(syms), "symbols": syms}
                for fp, syms in sorted(by_file.items())
            ],
        },
        indent=2,
    )


@mcp.tool()
def get_file_content(
    file_path: str,
    start_line: int | None = None,
    end_line: int | None = None,
) -> str:
    """Return the raw source content of a file, optionally restricted to a line range.

    Useful for reading the actual code around a symbol returned by other tools.
    Lines are 1-indexed. If start_line/end_line are omitted the whole file is returned.

    Args:
        file_path: Absolute or relative path to the source file
        start_line: First line to return (1-indexed, inclusive)
        end_line: Last line to return (1-indexed, inclusive)
    """
    if start_line is not None and (type(start_line) is not int or start_line < 1):
        return _validation_error("start_line", "Invalid start_line", start_line)
    if end_line is not None and (type(end_line) is not int or end_line < 1):
        return _validation_error("end_line", "Invalid end_line", end_line)
    root = Path(os.environ.get("STRATUM_REPO_ROOT") or Path.cwd()).resolve()
    try:
        path = (root / file_path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return _validation_error("file_path", "File not found in repository")
        with path.open("rb") as source:
            raw = source.read((1 << 20) + 1)
        if len(raw) > 1 << 20:
            return _validation_error("file_path", "File exceeds 1 MiB")
        content = raw.decode(errors="replace")
    except OSError as exc:
        return json.dumps({"error": str(exc)})

    lines = content.splitlines()
    total = len(lines)

    if start_line is not None or end_line is not None:
        lo = max(1, start_line or 1)
        hi = min(total, end_line or total)
        selected = lines[lo - 1 : hi]
        snippet = "\n".join(selected)
    else:
        lo, hi = 1, total
        snippet = content

    return json.dumps(
        {
            "file_path": str(path),
            "start_line": lo,
            "end_line": hi,
            "total_lines": total,
            "content": snippet,
        },
        indent=2,
    )


@mcp.tool()
def get_coverage_gaps(
    file_filter: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> str:
    """Find public symbols with zero test coverage — no test function calls or imports them.

    Returns the highest-priority symbols to write tests for, ordered by file and line.
    Excludes private symbols (leading underscore), imports, variables, and test-file symbols.
    Supports cursor-style pagination via ``offset`` + ``has_more``.

    Args:
        file_filter: Only include symbols from files matching this path prefix
        limit: Maximum number of symbols to return (default 100, max 500)
        offset: Number of symbols to skip before returning (default 0)
    """
    if type(offset) is not int or offset < 0:
        return _validation_error("offset", "Invalid offset", offset)
    validated_limit = _validate_limit(limit)
    if isinstance(validated_limit, str):
        return validated_limit
    if offset < 0:
        return _validation_error("offset", "offset must be >= 0", value=offset)

    store = get_store()
    probe = store.get_coverage_gaps(
        file_filter=file_filter,
        limit=validated_limit + 1,
        offset=offset,
    )
    has_more = len(probe) > validated_limit
    gaps = probe[:validated_limit]
    by_file: dict[str, list[dict[str, Any]]] = {}
    for s in gaps:
        by_file.setdefault(s.file_path, []).append(
            {
                "name": s.name,
                "qualified_name": s.qualified_name,
                "kind": s.kind.value,
                "line": s.span.start.line + 1,
                "signature": s.signature,
            }
        )
    return json.dumps(
        {
            "total_uncovered": len(gaps),
            "file_filter": file_filter,
            "offset": offset,
            "has_more": has_more,
            "next_offset": offset + len(gaps) if has_more else None,
            "files": [
                {"file": fp, "count": len(syms), "symbols": syms}
                for fp, syms in sorted(by_file.items())
            ],
        },
        indent=2,
    )


@mcp.tool()
def get_symbol_context(symbol_name: str, context_lines: int = 5) -> str:
    """Return a symbol's full metadata AND the surrounding source code in one call.

    Combines get_symbol_details + get_file_content so agents can understand a symbol
    without making two separate tool calls.

    Args:
        symbol_name: Name of the symbol to look up
        context_lines: Extra lines to include before/after the symbol's span (default 5)
    """
    if type(context_lines) is not int or context_lines < 0:
        return _validation_error("context_lines", "Invalid context_lines", context_lines)
    context_lines = min(context_lines, 100)
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found"})

    sym = matches[0]
    deps = store.get_dependencies(sym.id)
    dependents = store.get_dependents(sym.id)

    # Read source snippet
    source_snippet: str | None = None
    snippet_start: int | None = None
    snippet_end: int | None = None
    file_path = Path(sym.file_path)
    if file_path.exists():
        try:
            lines = file_path.read_text(errors="replace").splitlines()
            lo = max(0, sym.span.start.line - context_lines)
            hi = min(len(lines), sym.span.end.line + context_lines + 1)
            source_snippet = "\n".join(lines[lo:hi])
            snippet_start = lo + 1  # 1-indexed
            snippet_end = hi
        except OSError:
            pass

    return json.dumps(
        {
            "symbol": {
                "id": sym.id,
                "name": sym.name,
                "qualified_name": sym.qualified_name,
                "kind": sym.kind.value,
                "file": sym.file_path,
                "line": sym.span.start.line + 1,
                "language": sym.language,
                "signature": sym.signature,
                "docstring": sym.docstring,
                "decorators": sym.decorators,
                "is_test": sym.is_test,
            },
            "relationships": {
                "outgoing_count": len(deps),
                "incoming_count": len(dependents),
                "depends_on": [r.target_id for r in deps[:10]],
                "depended_by": [r.source_id for r in dependents[:10]],
            },
            "source": {
                "snippet": source_snippet,
                "start_line": snippet_start,
                "end_line": snippet_end,
            },
        },
        indent=2,
    )


@mcp.tool()
def find_usages(symbol_name: str, limit: int = 50) -> str:
    """Find every place in the codebase that calls, imports, or references a symbol.

    Returns all relationships where the symbol is the *target* — i.e., what depends on it.
    Useful for impact analysis: "if I change this function, what breaks?"

    Args:
        symbol_name: Name of the symbol to look up (partial matches supported)
        limit: Maximum number of usages to return (default 50)
    """
    if type(limit) is not int or limit < 1:
        return _validation_error("limit", "Invalid limit", limit)
    limit = min(limit, 500)
    store = get_store()
    matches = store.find_symbols_by_name(symbol_name)
    if not matches:
        return json.dumps({"error": f"Symbol '{symbol_name}' not found", "symbol": symbol_name})

    sym = matches[0]
    dependents = store.get_dependents(sym.id)[:limit]

    by_file: dict[str, list[dict[str, Any]]] = {}
    for rel in dependents:
        caller_file = rel.file_path
        line = rel.span.start.line + 1 if rel.span else None
        by_file.setdefault(caller_file, []).append(
            {
                "caller_id": rel.source_id,
                "kind": rel.kind.value,
                "line": line,
            }
        )

    return json.dumps(
        {
            "symbol": sym.qualified_name,
            "symbol_id": sym.id,
            "kind": sym.kind.value,
            "file": sym.file_path,
            "usage_count": len(dependents),
            "usages": [{"file": fp, "references": refs} for fp, refs in sorted(by_file.items())],
        },
        indent=2,
    )


@mcp.resource("codeatlas://graph/summary")
def graph_summary_resource() -> str:
    """Expose graph statistics as an MCP resource."""
    store = get_store()
    with store.read_snapshot():
        stats = {
            **store.get_stats(),
            "languages": store.get_language_breakdown(),
            "kinds": store.get_kind_breakdown(),
            "relationship_confidence": store.get_confidence_stats(),
        }
    return json.dumps(stats, indent=2)


@mcp.resource("codeatlas://symbol/{symbol_id}")
def symbol_resource(symbol_id: str) -> str:
    """Expose a symbol detail document as an MCP resource."""
    store = get_store()
    sym = store.get_symbol_by_id(symbol_id)
    if sym is None:
        return json.dumps({"error": f"symbol {symbol_id} not found"})
    return json.dumps(
        {
            "symbol": {
                "id": sym.id,
                "name": sym.name,
                "qualified_name": sym.qualified_name,
                "kind": sym.kind.value,
                "file": sym.file_path,
                "line": sym.span.start.line + 1,
                "signature": sym.signature,
                "docstring": sym.docstring,
            },
            "dependencies": [r.target_id for r in store.get_dependencies(sym.id)],
            "dependents": [r.source_id for r in store.get_dependents(sym.id)],
        },
        indent=2,
    )


@mcp.resource("codeatlas://file/{path}")
def file_resource(path: str) -> str:
    """Expose a file overview document as an MCP resource."""
    store = get_store()
    symbols = store.get_symbols_in_file(path)
    return json.dumps(
        {
            "file": path,
            "symbol_count": len(symbols),
            "symbols": [
                {
                    "id": sym.id,
                    "qualified_name": sym.qualified_name,
                    "kind": sym.kind.value,
                    "line": sym.span.start.line + 1,
                    "signature": sym.signature,
                }
                for sym in symbols
            ],
        },
        indent=2,
    )


@mcp.prompt()
def review_change(change_summary: str) -> str:
    """Prompt template for graph-aware code review."""
    return (
        "Review this change using CodeAtlas graph context. First call get_agent_context "
        "for the changed symbols, then inspect dependents and coverage gaps before "
        f"summarizing risk.\n\nChange summary:\n{change_summary}"
    )


@mcp.prompt()
def explain_architecture(area: str) -> str:
    """Prompt template for architecture explanation."""
    return (
        "Explain the architecture of this area using CodeAtlas. Use graph_summary_resource, "
        "search_symbols, get_agent_context, and file dependency tools. Focus on entrypoints, "
        f"core abstractions, and risky hubs.\n\nArea: {area}"
    )


@mcp.prompt()
def find_change_impact(symbol_name: str) -> str:
    """Prompt template for impact analysis."""
    return (
        "Analyze the impact of changing this symbol. Use get_symbol_details, find_usages, "
        "get_impact_analysis, and get_agent_context. Return affected files, callers, tests, "
        f"and confidence caveats.\n\nSymbol: {symbol_name}"
    )


@mcp.tool()
def investigate_failure(issue: str, budget: int = 8192) -> str:
    """Rank Python files for a failure at HEAD in the server's working repository.
    Returns source to the requesting client. Calls and tests are name-based hints.
    """
    if type(budget) is not int or budget < 1:
        return _validation_error("budget", "Invalid budget", budget)
    budget = min(budget, 32768)
    import sqlite3
    import tarfile

    from codeatlas.investigation.report import investigate

    try:
        return investigate(Path.cwd(), issue, budget=budget).decode()
    except (OSError, ValueError, RuntimeError, tarfile.TarError, sqlite3.Error) as exc:
        return json.dumps({"error": str(exc)})

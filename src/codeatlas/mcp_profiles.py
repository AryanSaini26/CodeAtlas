"""Opt-in five-tool surface and deterministic schema accounting."""

from __future__ import annotations

import ast
import importlib
import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from codeatlas import server
from codeatlas.git_integration import get_file_at_ref
from codeatlas.investigation.context_pack import encode
from codeatlas.investigation.report import Definition, _parse


def _test_span(root: Path, commit: str, selector: str) -> dict[str, Any] | None:
    path, *scope = selector.split("::")
    try:
        body = get_file_at_ref(root, commit, path)
    except UnicodeDecodeError:
        return None
    tree = _parse(body) if body else None
    if not tree or not scope:
        return None
    block = tree.body
    for name in scope:
        choices = [n for n in block if isinstance(n, Definition) and n.name == name]
        if len(choices) != 1:
            return None
        node = choices[0]
        block = node.body
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    return dict(
        path=path,
        start=node.lineno,
        end=node.end_lineno,
        evidence="test call spelling",
        selector=selector,
    )


def diagnose(issue: str, budget: int = 8192) -> str:
    """Rank two leads at HEAD and show available test evidence. Byte cap includes JSON."""
    if type(budget) is not int or not 1024 <= budget <= 8192:
        return '{"error":"Choose a budget between 1024 and 8192 bytes."}'
    packet = json.loads(server.investigate_failure(issue, budget))
    if "error" in packet:
        return (
            encode(packet).decode()
            if len(encode(packet)) <= budget
            else '{"error":"Investigation failed"}'
        )
    return select_leads(Path.cwd(), packet, budget).decode()


def select_leads(root: Path, packet: dict[str, Any], budget: int) -> bytes:
    """Project a full packet into lean evidence at the same committed revision."""
    # A split primary source may have a second, distant window. Keep the one
    # covering the stated line. Never present a different span as its evidence.
    windows = packet["excerpts"]
    leads = packet["leads"]
    result: dict[str, Any] = {
        "commit": packet["commit"],
        "last_local_path": packet["last_local_path"],
        "leads": [],
        "test_hint": None,
        "omitted": {
            "other_leads": max(len(leads) - 2, 0),
            "unverified_callers": True,
            "source_shortened": packet["shortened"],
            "budget": [],
        },
    }
    for role, lead in zip(("primary", "alternative"), leads, strict=False):
        entry = {k: lead[k] for k in ("path", "line", "symbol", "evidence")}
        entry["role"] = role
        window = next(
            (
                w
                for w in windows
                if w["path"] == lead["path"]
                and w["start"] <= lead["line"] < w["start"] + len(w["lines"])
            ),
            None,
        )
        if window:
            entry.update(
                start=window["start"],
                end=window["start"] + len(window["lines"]) - 1,
                lines=window["lines"],
            )
        else:
            entry.update(start=lead["line"], end=lead["line"])
        result["leads"].append(entry)
    result["omitted"]["other_windows"] = len(windows) - sum(
        "lines" in row for row in result["leads"]
    )
    if leads and leads[0].get("tests"):
        result["test_hint"] = _test_span(root, packet["commit"], leads[0]["tests"][0])

    def fits() -> bool:
        return len(encode(result)) <= budget

    # Keep both locations and test provenance ahead of longer source windows.
    omitted = result["omitted"]["budget"]
    for row in reversed(result["leads"]):
        if not fits() and "lines" in row:
            row.pop("lines")
            omitted.append(row["role"] + "_source")
    for key in ("test_hint", "last_local_path"):
        if not fits() and result[key]:
            result[key] = None
            omitted.append(key)
    while result["leads"] and not fits():
        omitted.append(result["leads"].pop()["role"])
    return encode(result)


def profile(name: str) -> FastMCP:
    """Select once at startup. The full server keeps its prompts and resources."""
    if name == "full":
        return server.mcp
    if name != "lean":
        raise ValueError("Choose full or lean")
    small = FastMCP("stratum-lean")
    for tool, fn, summary in (
        ("search_code", server.search_symbols, "Search indexed definitions by name, file or kind."),
        ("trace_symbol", server.trace_call_chain, "Follow calls from the first matching symbol."),
        (
            "impact_of",
            server.get_impact_analysis,
            "Find upstream references to the first matching symbol.",
        ),
        (
            "file_excerpt",
            server.get_file_content,
            "Read a local source file or inclusive one-based line range.",
        ),
        (
            "investigate_failure",
            diagnose,
            "Rank two Python failure leads at HEAD with source and a possible test. 1024–8192 bytes.",
        ),
    ):
        small.add_tool(fn, name=tool, description=summary)
    return small


async def measure(encoding: str | None, issue: str | None) -> dict[str, Any]:
    """Measure canonical JSON and optional result text, independent of client billing."""
    tokenizer = importlib.import_module("tiktoken").get_encoding(encoding) if encoding else None

    def size(text: str) -> dict[str, int]:
        counts = {"bytes": len(text.encode())}
        if tokenizer:
            counts["tokens"] = len(tokenizer.encode_ordinary(text))
        return counts

    report: dict[str, Any] = {
        "mcp": version("mcp"),
        "encoding": encoding,
        "units": "Compact tools/list result and optional returned UTF-8 text. Excludes envelopes, client prompts and billing.",
    }
    for name in ("full", "lean"):
        tools = await profile(name).list_tools()
        definitions = [
            tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in tools
        ]
        payload = json.dumps(
            {"tools": definitions}, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        )
        row: dict[str, Any] = {"tools": len(tools), "list": size(payload)}
        if issue is not None:
            answer = (diagnose if name == "lean" else server.investigate_failure)(issue)
            data = json.loads(answer)
            if "error" in data:
                raise ValueError(data["error"])
            row.update(result=size(answer), revision=data["commit"])
        report[name] = row
    if issue is not None and report["lean"]["revision"] != report["full"]["revision"]:
        raise ValueError("HEAD changed between calls. Retry on one revision.")
    return report

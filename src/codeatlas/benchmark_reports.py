"""Benchmark inputs, measurements and reports shared by the CLI workflows."""

import json as _json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click


def _profile_payload() -> dict[str, str]:
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
    }


def _render_bench_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# CodeAtlas Benchmark",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Repo | `{payload['repo']}` |",
        f"| Workers | {payload['workers']} |",
        f"| Files | {payload['files']:,} |",
        f"| Symbols | {payload['symbols']:,} |",
        f"| Relationships | {payload['relationships']:,} |",
        f"| LOC | {payload['loc']:,} |",
        f"| Elapsed | {payload['elapsed_seconds']:.3f}s |",
        f"| Files/sec | {payload['files_per_sec']:,.1f} |",
        f"| Symbols/sec | {payload['symbols_per_sec']:,.1f} |",
        f"| LOC/sec | {payload['loc_per_sec']:,.0f} |",
    ]
    if "profile" in payload:
        profile = payload["profile"]
        lines.extend(
            [
                "",
                "## Environment",
                "",
                "| Field | Value |",
                "|-------|-------|",
                f"| Timestamp UTC | `{profile['timestamp_utc']}` |",
                f"| Python | `{profile['python']}` |",
                f"| Platform | `{profile['platform']}` |",
                f"| Machine | `{profile['machine']}` |",
            ]
        )
    if "eval" in payload:
        lines.extend(
            [
                "",
                "## Retrieval Eval",
                "",
                "| Mode | Effective | Symbol recall@k | File recall@k | MRR | Avg latency | Context savings | Misses |",
                "|------|-----------|-----------------|---------------|-----|-------------|-----------------|--------|",
            ]
        )
        for row in payload["eval"]["comparison"]:
            lines.append(
                f"| `{row['mode']}` | `{row['mode_effective']}` | "
                f"{row['symbol_recall_at_k']:.3f} | {row['file_recall_at_k']:.3f} | "
                f"{row['mrr']:.3f} | {row['avg_latency_ms']:.2f} ms | "
                f"{row['avg_context_savings']:.2%} | {row['miss_count']} |"
            )
    return "\n".join(lines)


def _load_bench_repos(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text()
    try:
        data = _json.loads(raw)
    except _json.JSONDecodeError as exc:
        raise click.ClickException(
            f"{path} must be JSON-compatible YAML in this build; failed to parse: {exc}"
        ) from exc
    repos = data.get("repos", data) if isinstance(data, dict) else data
    if not isinstance(repos, list) or not repos:
        raise click.ClickException("repos file must contain a non-empty repos list")
    normalized: list[dict[str, Any]] = []
    for idx, repo in enumerate(repos, 1):
        if not isinstance(repo, dict):
            raise click.ClickException(f"repo entry {idx} must be an object")
        name = str(repo.get("name", "")).strip()
        if not name:
            raise click.ClickException(f"repo entry {idx} is missing name")
        if not repo.get("path") and not repo.get("url"):
            raise click.ClickException(f"repo entry {name} must include path or url")
        normalized.append(repo)
    return normalized


def _materialize_bench_repo(spec: dict[str, Any], cache_root: Path) -> Path:
    if spec.get("path"):
        path = Path(str(spec["path"]))
        if not path.exists():
            raise click.ClickException(f"local benchmark repo does not exist: {path}")
        return path

    name = str(spec["name"])
    url = str(spec["url"])
    commit = str(spec.get("commit", spec.get("ref", "HEAD")))
    repo_dir = cache_root / name
    if not repo_dir.exists():
        subprocess.run(["git", "clone", url, str(repo_dir)], check=True)
    else:
        subprocess.run(["git", "-C", str(repo_dir), "fetch", "origin", commit], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "checkout", "--detach", commit], check=True)
    return repo_dir


def _aggregate_bench_suite(reports: list[dict[str, Any]]) -> dict[str, Any]:
    totals: dict[str, Any] = {
        "repos": len(reports),
        "files": sum(int(r["files"]) for r in reports),
        "symbols": sum(int(r["symbols"]) for r in reports),
        "relationships": sum(int(r["relationships"]) for r in reports),
        "loc": sum(int(r["loc"]) for r in reports),
        "elapsed_seconds": round(sum(float(r["elapsed_seconds"]) for r in reports), 3),
    }
    mode_rows: dict[str, dict[str, float]] = {}
    mode_counts: dict[str, int] = {}
    for report in reports:
        for row in report.get("eval", {}).get("comparison", []):
            mode = str(row["mode"])
            bucket = mode_rows.setdefault(
                mode,
                {
                    "symbol_recall_at_k": 0.0,
                    "file_recall_at_k": 0.0,
                    "mrr": 0.0,
                    "avg_latency_ms": 0.0,
                    "avg_context_savings": 0.0,
                    "miss_count": 0.0,
                },
            )
            mode_counts[mode] = mode_counts.get(mode, 0) + 1
            for key in bucket:
                bucket[key] += float(row[key])
    comparison = []
    for mode, bucket in mode_rows.items():
        count = max(1, mode_counts[mode])
        comparison.append(
            {
                "mode": mode,
                "symbol_recall_at_k": round(bucket["symbol_recall_at_k"] / count, 6),
                "file_recall_at_k": round(bucket["file_recall_at_k"] / count, 6),
                "mrr": round(bucket["mrr"] / count, 6),
                "avg_latency_ms": round(bucket["avg_latency_ms"] / count, 3),
                "avg_context_savings": round(bucket["avg_context_savings"] / count, 4),
                "miss_count": int(bucket["miss_count"]),
            }
        )
    totals["comparison"] = comparison
    return totals


def _render_bench_suite_markdown(payload: dict[str, Any]) -> str:
    aggregate = payload["aggregate"]
    lines = [
        "# CodeAtlas OSS Benchmark Suite",
        "",
        "## Aggregate",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Repos | {aggregate['repos']} |",
        f"| Files | {aggregate['files']:,} |",
        f"| Symbols | {aggregate['symbols']:,} |",
        f"| Relationships | {aggregate['relationships']:,} |",
        f"| LOC | {aggregate['loc']:,} |",
        f"| Total indexing time | {aggregate['elapsed_seconds']:.3f}s |",
        "",
        "## Aggregate Retrieval Eval",
        "",
        "| Mode | Symbol recall@k | File recall@k | MRR | Avg latency | Context savings | Misses |",
        "|------|-----------------|---------------|-----|-------------|-----------------|--------|",
    ]
    for row in aggregate["comparison"]:
        lines.append(
            f"| `{row['mode']}` | {row['symbol_recall_at_k']:.3f} | "
            f"{row['file_recall_at_k']:.3f} | {row['mrr']:.3f} | "
            f"{row['avg_latency_ms']:.2f} ms | {row['avg_context_savings']:.2%} | "
            f"{row['miss_count']} |"
        )
    lines.extend(
        [
            "",
            "## Repositories",
            "",
            "| Repo | Commit | Files | Symbols | Relationships | Symbols/sec |",
            "|------|--------|-------|---------|---------------|-------------|",
        ]
    )
    for report in payload["repos"]:
        commit = str(report.get("repo_commit", "unknown"))
        lines.append(
            f"| `{report['repo_name']}` | `{commit[:12]}` | {report['files']:,} | "
            f"{report['symbols']:,} | {report['relationships']:,} | "
            f"{report['symbols_per_sec']:,.1f} |"
        )
    lines.append("")
    return "\n".join(lines)


def _render_perf_payload(
    repos_path: str, reports: list[dict[str, Any]], *, profile: bool
) -> dict[str, Any]:
    total_elapsed = sum(float(report["elapsed_seconds"]) for report in reports)
    total_files = sum(int(report["files"]) for report in reports)
    total_symbols = sum(int(report["symbols"]) for report in reports)
    total_relationships = sum(int(report["relationships"]) for report in reports)
    total_loc = sum(int(report["loc"]) for report in reports)
    payload: dict[str, Any] = {
        "repos_file": repos_path,
        "repo_count": len(reports),
        "totals": {
            "files": total_files,
            "symbols": total_symbols,
            "relationships": total_relationships,
            "loc": total_loc,
            "elapsed_seconds": round(total_elapsed, 3),
            "files_per_sec": round(total_files / total_elapsed, 1) if total_elapsed else 0.0,
            "symbols_per_sec": round(total_symbols / total_elapsed, 1) if total_elapsed else 0.0,
            "relationships_per_sec": round(total_relationships / total_elapsed, 1)
            if total_elapsed
            else 0.0,
        },
        "repos": reports,
    }
    if profile:
        payload["profile"] = _profile_payload()
    return payload


def _render_perf_markdown(payload: dict[str, Any]) -> str:
    totals = payload["totals"]
    lines = [
        "# CodeAtlas Scale And Systems Report",
        "",
        "## Aggregate",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Repos | {payload['repo_count']} |",
        f"| Files | {totals['files']:,} |",
        f"| Symbols | {totals['symbols']:,} |",
        f"| Relationships | {totals['relationships']:,} |",
        f"| LOC | {totals['loc']:,} |",
        f"| Wall time | {totals['elapsed_seconds']:.3f}s |",
        f"| Files/sec | {totals['files_per_sec']:,.1f} |",
        f"| Symbols/sec | {totals['symbols_per_sec']:,.1f} |",
        f"| Relationships/sec | {totals['relationships_per_sec']:,.1f} |",
        "",
        "## Repositories",
        "",
        "| Repo | Commit | Files | Symbols | Relationships | LOC | Time | Symbols/sec |",
        "|------|--------|-------|---------|---------------|-----|------|-------------|",
    ]
    for report in payload["repos"]:
        lines.append(
            f"| `{report['repo_name']}` | `{str(report['repo_commit'])[:12]}` | "
            f"{report['files']:,} | {report['symbols']:,} | {report['relationships']:,} | "
            f"{report['loc']:,} | {report['elapsed_seconds']:.3f}s | "
            f"{report['symbols_per_sec']:,.1f} |"
        )
    lines.append("")
    return "\n".join(lines)


def _count_loc(files: list[Path]) -> int:
    total = 0
    for path in files:
        try:
            with path.open("rb") as fh:
                total += sum(1 for _ in fh)
        except OSError:
            continue
    return total

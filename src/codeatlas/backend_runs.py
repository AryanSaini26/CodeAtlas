"""Join owner-supplied observations without combining revisions or CI runs."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from codeatlas.backend_probe import LABEL, OUTCOMES, SCHEMA, shard_numbers


@dataclass
class Run:
    name: str
    total: int
    shards: set[int] = field(default_factory=set)
    checks: dict[str, list[str]] = field(default_factory=dict)
    interrupted: bool = False

    def missing(self) -> list[int]:
        return sorted(set(range(1, self.total + 1)) - self.shards)

    def result(self, node: str) -> str:
        if node not in self.checks:
            return "missing"
        outcomes = self.checks[node]
        if "failed" in outcomes:
            return "failed"
        if "rerun" in outcomes or len(outcomes) > 1:
            return "retry"
        if self.interrupted or len(self.shards) != self.total:
            return "partial"
        return outcomes[0] if outcomes else "collected"


def read_runs(
    paths: tuple[Path, ...], head: str, backends: set[str], environment: str
) -> dict[str, Run]:
    runs: dict[str, Run] = {}
    remaining = 8 * 1024 * 1024
    for path in paths:
        with path.open("rb") as stream:
            raw = stream.read(remaining + 1)
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Limit all run logs to 8 MiB in total.")
        try:
            item = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise ValueError("Expected a JSON file from the backend_probe pytest plugin.") from exc
        if not isinstance(item, dict) or item.get("schema") != SCHEMA:
            raise ValueError("Expected a backend-run.v1 log.")
        if item.get("revision") != head or item.get("environment") != environment:
            raise ValueError("Run does not match the exact head revision and environment.")
        backend, name = item.get("backend"), item.get("run")
        if (
            not isinstance(backend, str)
            or backend not in backends
            or not isinstance(name, str)
            or not LABEL.fullmatch(name)
            or type(item.get("exit")) is not int
        ):
            raise ValueError("Invalid backend, run ID or pytest exit status.")
        shard, total = shard_numbers(item.get("shard"))
        run = runs.setdefault(backend, Run(name, total))
        if (run.name, run.total) != (name, total) or shard in run.shards:
            raise ValueError("Supply distinct shards from a single run per backend.")
        run.shards.add(shard)
        run.interrupted |= item["exit"] not in (0, 1)
        checks = item.get("checks")
        if not isinstance(checks, dict):
            raise ValueError("Missing check outcomes.")
        for node, history in checks.items():
            if (
                not isinstance(history, list)
                or len(history) > 100
                or any(not isinstance(v, str) or v not in OUTCOMES for v in history)
            ):
                raise ValueError("Invalid check history.")
            if node in run.checks:
                raise ValueError("A node was reported by multiple shards.")
            run.checks[node] = history
    return runs

"""Offline, advisory ordering of tests across explicitly approved, pinned Python wheels."""

import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from math import ceil
from pathlib import Path
from statistics import median
from types import FrameType
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Token = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")]
Symbol = Annotated[str, Field(pattern=r"^[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*){1,12}$", max_length=200)]
Time = Annotated[int, Field(ge=0, le=86_400_000)]
Strategy = Literal["diverse", "fastest", "coverage", "keyword", "priority"]
STRATEGIES: tuple[Strategy, ...] = ("diverse", "fastest", "coverage", "keyword", "priority")
Key = tuple[str, str]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Consumer(Record):
    package: Token
    version: Token
    wheel: Digest
    environment: Digest
    # Higher means more important to the maintainer. Do not infer user counts.
    priority: int = Field(default=0, ge=0, le=1000)
    tests: list[Token] = Field(min_length=1, max_length=256)


class Policy(Record):
    schema_id: Literal["stratum.downstream.v1"] = Field(alias="schema")
    package: Token
    base: Digest
    head: Digest
    symbols: list[Symbol] = Field(min_length=1, max_length=128)
    consumers: dict[Token, Consumer] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if self.base == self.head:
            raise ValueError("Base and candidate must be different wheels.")
        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError("Duplicate symbol.")
        for client in self.consumers.values():
            if len(set(client.tests)) != len(client.tests):
                raise ValueError("Duplicate test.")
        if sum(len(client.tests) for client in self.consumers.values()) > 2048:
            raise ValueError("Select at most 2048 checks per report.")
        return self


class Observation(Record):
    symbol: Symbol
    caller: Annotated[str, Field(pattern=r"^[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*$", max_length=200)]
    line: int = Field(ge=1, le=10_000_000)


class Check(Record):
    name: Token
    ms: Time
    state: Literal["pass", "fail", "skip", "setup", "collection", "teardown", "infrastructure"]
    signature: Token | None = None
    calls: list[Observation] = Field(default_factory=list, max_length=256)

    @model_validator(mode="after")
    def check_signature(self) -> Self:
        if (self.state not in ("pass", "skip")) != bool(self.signature):
            raise ValueError("Supply a stable error signature only for failed checks.")
        return self


class Run(Record):
    attempt: int = Field(ge=1, le=2048)
    consumer: Token
    wheel: Digest
    environment: Digest
    upstream: Digest
    startup_ms: Time
    checks: list[Check] = Field(min_length=1, max_length=256)


class Evidence(Record):
    runs: list[Run] = Field(min_length=1, max_length=2048)


@contextmanager
def trace_calls(symbols: list[str], consumer_module: str) -> Iterator[list[Observation]]:
    """Record direct, synchronous Python crossings only. Never copy locals, args or paths."""
    if sys.getprofile() is not None:
        raise RuntimeError("An active profiler owns this thread.")
    calls: list[Observation] = []
    seen: set[tuple[str, str, int]] = set()
    targets = set(symbols)

    def profile(frame: FrameType, event: str, arg: Any) -> None:
        back = frame.f_back
        if event != "call" or back is None or len(calls) >= 256:
            return
        name = f"{frame.f_globals.get('__name__')}.{frame.f_code.co_qualname}"
        if name not in targets:
            return
        caller = str(back.f_globals.get("__name__"))
        if caller != consumer_module and not caller.startswith(consumer_module + "."):
            return
        line = back.f_lineno
        site = (name, caller, line)
        if site not in seen and line > 0:
            # A generated module can have an unreportable name. Leave the test untouched.
            with suppress(ValueError):
                calls.append(Observation(symbol=name, caller=caller, line=line))
                seen.add(site)

    sys.setprofile(profile)
    try:
        yield calls
    finally:
        sys.setprofile(None)


def _index(policy: Policy, evidence: Evidence, upstream: str) -> dict[Key, list[tuple[Check, int]]]:
    """Reject evidence from a different consumer, environment or upstream revision."""
    index: dict[Key, list[tuple[Check, int]]] = defaultdict(list)
    recorded: set[tuple[str, int]] = set()
    for run in evidence.runs:
        identity = run.consumer, run.attempt
        if identity in recorded:
            raise ValueError("Duplicate consumer attempt.")
        recorded.add(identity)
        client = policy.consumers.get(run.consumer)
        if (
            not client
            or run.upstream != upstream
            or run.environment != client.environment
            or run.wheel != client.wheel
        ):
            raise ValueError("Run does not match the approved consumer, environment or upstream.")
        names: set[str] = set()
        for check in run.checks:
            if check.name not in client.tests or check.name in names:
                raise ValueError("Unexpected or duplicate test in a run.")
            if any(c.symbol not in policy.symbols for c in check.calls):
                raise ValueError("Observation outside the specified changes.")
            names.add(check.name)
            index[run.consumer, check.name].append((check, run.startup_ms))
    return index


def _state(attempts: list[tuple[Check, int]]) -> str:
    states = {(c.state, c.signature) for c, _ in attempts}
    if not states:
        return "missing"
    if len(states) > 1:
        return "unstable"
    return attempts[0][0].state


def _verdict(before: list[tuple[Check, int]], after: list[tuple[Check, int]]) -> str:
    old, new = _state(before), _state(after)
    if "unstable" in (old, new):
        return "unstable"
    if old != "pass":
        return "baseline-" + old
    if new in ("missing", "skip", "infrastructure"):
        return new
    if min(len(before), len(after)) < 2:
        return "unconfirmed"
    return "unchanged" if new == "pass" else "new-" + new


def _duration(attempts: list[tuple[Check, int]]) -> tuple[int, int]:
    return ceil(median(s for _, s in attempts)), max(1, ceil(median(c.ms for c, _ in attempts)))


def plan(
    policy: Policy, baseline: Evidence, budget_ms: int, strategy: Strategy = "diverse"
) -> dict[str, Any]:
    """Select using baseline data only. Charge one shared cold start per consumer."""
    if not 1 <= budget_ms <= 86_400_000 or strategy not in STRATEGIES:
        raise ValueError("Use an allowed strategy and a budget between 1 and 86400000 ms.")
    histories = _index(policy, baseline, policy.base)
    tests: dict[Key, dict[str, Any]] = {}
    pending: set[Key] = set()
    uses: dict[Key, set[tuple[str, str, str, int]]] = {}
    names: dict[Key, set[str]] = {}
    words = {part.lower() for sym in policy.symbols for part in re.findall("[a-zA-Z]+", sym)}
    for cid, client in policy.consumers.items():
        for test in client.tests:
            key = (cid, test)
            attempts = histories.get(key, [])
            state = _state(attempts)
            setup, duration = _duration(attempts) if attempts else (0, 0)
            calls = sorted(
                {(c.symbol, c.caller, c.line) for check, _ in attempts for c in check.calls}
            )
            uses[key] = {(client.package, *c) for c in calls}
            names[key] = {c[0] for c in calls}
            tests[key] = {
                "consumer": cid,
                "name": test,
                "package": client.package,
                "version": client.version,
                "baseline": state,
                "startup_ms": setup,
                "test_ms": duration,
                "calls": [dict(symbol=s, caller=m, line=n) for s, m, n in calls],
                "excluded": "budget" if state == "pass" else "baseline-" + state,
            }
            if state == "pass":
                pending.add(key)

    started: set[str] = set()
    covered: set[str] = set()
    sites: set[tuple[str, str, str, int]] = set()
    projects: set[str] = set()
    selected: list[dict[str, Any]] = []
    spent = 0

    def cost(k: Key) -> int:
        row = tests[k]
        return int(row["test_ms"]) + (0 if k[0] in started else int(row["startup_ms"]))

    def rank(k: Key) -> tuple[int, int, int, int, Key]:
        client = policy.consumers[k[0]]
        fresh = names[k] - covered
        new_sites = uses[k] - sites
        if strategy == "diverse":
            return (
                -len(fresh),
                -int(bool(new_sites) and client.package not in projects),
                -len(new_sites),
                cost(k),
                k,
            )
        if strategy == "coverage":
            return (-len(fresh), 0, 0, cost(k), k)
        if strategy == "priority":
            return (-client.priority, 0, 0, cost(k), k)
        if strategy == "keyword":
            tokens = set(re.findall("[a-zA-Z]+", k[1].lower()))
            return (-len(tokens & words), 0, 0, cost(k), k)
        return (0, 0, 0, cost(k), k)

    while pending:
        chosen = min((k for k in pending if spent + cost(k) <= budget_ms), key=rank, default=None)
        if chosen is None:
            break
        row = tests[chosen]
        spent += cost(chosen)
        selected.append(
            {
                **row,
                "excluded": None,
                "cost_ms": cost(chosen),
                "end_ms": spent,
                "new_sites": len(uses[chosen] - sites),
                "new_symbols": sorted(names[chosen] - covered),
            }
        )
        pending.remove(chosen)
        names_for_test = names[chosen]
        started.add(chosen[0])
        if names_for_test:
            projects.add(row["package"])
        covered.update(names_for_test)
        sites.update(uses[chosen])

    return {
        "schema": "stratum.downstream-plan.v1",
        "package": policy.package,
        "base": policy.base,
        "head": policy.head,
        "strategy": strategy,
        "budget_ms": budget_ms,
        "estimated_ms": spent,
        "selected": selected,
        "excluded": [row for k, row in tests.items() if k in pending or row["baseline"] != "pass"],
        "uncovered": sorted(set(policy.symbols) - covered),
    }


def replay(
    policy: Policy,
    baseline: Evidence,
    candidate: Evidence,
    budget_ms: int,
    strategy: Strategy = "diverse",
) -> dict[str, Any]:
    """Freeze the queue before reading outcomes. Never promote missing timings to zero."""
    result = plan(policy, baseline, budget_ms, strategy)
    base = _index(policy, baseline, policy.base)
    head = _index(policy, candidate, policy.head)
    issues: set[tuple[str, str, str]] = set()
    found: set[tuple[str, str, str]] = set()
    first = elapsed = 0
    started: set[str] = set()
    timed = True
    for row in result["selected"] + result["excluded"]:
        key = (row["consumer"], row["name"])
        before, after = base.get(key, []), head.get(key, [])
        verdict = _verdict(before, after)
        row["verdict"] = verdict
        row["candidate"] = _state(after)
        row["candidate_signature"] = (
            after[0][0].signature if after and row["candidate"] != "unstable" else None
        )
        row["baseline_signature"] = (
            before[0][0].signature if before and row["baseline"] != "unstable" else None
        )
        row["actual_end_ms"] = None
        if row["excluded"] is None:
            if not after:
                timed = False
            if timed:
                start, duration = _duration(after)
                elapsed += duration + (0 if key[0] in started else start)
                started.add(key[0])
                row["actual_end_ms"] = elapsed
        if verdict.startswith("new-"):
            issue = (key[0], verdict, str(row["candidate_signature"]))
            issues.add(issue)
            if row["actual_end_ms"] is not None and elapsed <= budget_ms:
                found.add(issue)
                first = first or elapsed
    result["replay"] = {
        "first_ms": first or None,
        "elapsed_ms": elapsed if timed else None,
        "found": len(found),
        "known": len(issues),
        "missed": [dict(consumer=c, reason=v, signature=s) for c, v, s in sorted(issues - found)],
        "unknown": sum(
            r["verdict"] not in ("unchanged",) and not r["verdict"].startswith("new-")
            for r in result["selected"] + result["excluded"]
        ),
    }
    return result


def render(result: dict[str, Any], markdown: bool = False) -> str:
    prefix = "### " if markdown else ""
    lines = [
        f"{prefix}{result['package']} downstream tests · {result['strategy']}",
        f"{result['base'][:12]} → {result['head'][:12]} · {result['estimated_ms']} of {result['budget_ms']} ms planned.",
        f"{len(result['selected'])} selected · {len(result['excluded'])} set aside. Keep full CI running.",
    ]
    if stats := result.get("replay"):
        first = f"{stats['first_ms']} ms" if stats["first_ms"] else "none in budget"
        lines.append(
            f"Replay found {stats['found']} of {stats['known']} confirmed changes. First warning {first}. Unresolved checks {stats['unknown']}."
        )
        for lost in stats["missed"][:20]:
            lines.append(f"Missed {lost['consumer']} · {lost['reason']} · {lost['signature']}")
    for group in ("selected", "excluded"):
        rows = result[group]
        lines.extend(["", prefix + group.capitalize() + f" ({len(rows)})"])
        for row in rows[:50]:
            label = row["excluded"] or f"+{row['cost_ms']} ms"
            line = f"- {row['consumer']} · {row['version']} / {row['name']} · {label}"
            if row.get("verdict") and row["verdict"] != label:
                line += f" · {row['verdict']}"
            if row.get("actual_end_ms") and row["actual_end_ms"] > result["budget_ms"]:
                line += " · finished over budget"
            if row["calls"]:
                call = row["calls"][0]
                line += f" · {call['caller']}:{call['line']} → {call['symbol']}"
            else:
                line += " · no direct call observed"
            lines.append(line)
        if len(rows) > 50:
            lines.append("Full inventory in JSON.")
    if result["uncovered"]:
        lines.append(f"No selected evidence for {len(result['uncovered'])} changed symbols.")
    return "\n".join(lines)


def load(path: Path) -> Any:
    def unique(values: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = dict(values)
        if len(obj) != len(values):
            raise ValueError("Duplicate JSON field.")
        return obj

    if not path.is_file():
        raise ValueError("Use a regular JSON file.")
    with path.open("rb") as stream:
        raw = stream.read(8_388_609)
    if len(raw) > 8_388_608:
        raise ValueError("Report exceeds 8 MiB.")
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("Invalid nested report.") from exc

"""Evaluate one specific pytest workaround. Evidence files never start processes."""

import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal, Self

from pydantic import Field, model_validator

from codeatlas.downstream import Digest, Record, Token
from codeatlas.worker_probe import FREE, GROUP, PROBE_ID, REPEATS

Stage = Literal["working", "broken", "candidate"]
STAGES: tuple[Stage, ...] = ("working", "broken", "candidate")
Version = Annotated[str, Field(pattern=r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")]
Node = Annotated[str, Field(pattern=r"^[^\x00-\x1f\x7f]{1,512}$")]
Revision = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class Pair(Record):
    pytest: Version
    xdist: Version


class Install(Record):
    python: Annotated[str, Field(pattern=r"^3\.\d{1,2}$")]
    system: Token
    tests: list[Node] = Field(min_length=1, max_length=256)
    # Optional named subsets of consumer tests that must share a worker.
    groups: dict[Token, list[Node]] = Field(default_factory=dict, max_length=128)


class Policy(Record):
    schema_id: Literal["stratum.workaround.v1"] = Field(alias="schema")
    restriction: Literal["pytest<9.2", "pytest<9.2.0"]
    reason: Literal["loadgroup", "other", "unknown"]
    source: Annotated[str, Field(pattern=r"^[a-zA-Z0-9/._#:-]{1,200}$")]
    versions: dict[Stage, Pair]
    paths: dict[Token, Install] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def check(self) -> Self:
        if set(self.versions) != set(STAGES):
            raise ValueError("Pin working, broken and candidate package pairs.")
        working, broken, candidate = (self.versions[s] for s in STAGES)
        if not (
            tuple(map(int, working.pytest.split("."))) < (9, 2, 0)
            and working.xdist == broken.xdist
            and tuple(map(int, broken.xdist.split("."))) < (3, 9, 0)
            and broken.pytest == candidate.pytest
            and tuple(map(int, candidate.pytest.split("."))) >= (9, 2, 0)
            and tuple(map(int, candidate.xdist.split("."))) >= (3, 9, 0)
        ):
            raise ValueError(
                "Change only pytest across the break, then only xdist to 3.9.0 or newer."
            )
        for path in self.paths.values():
            if len(path.tests) != len(set(path.tests)) or any("::" not in n for n in path.tests):
                raise ValueError("Use unique, explicit pytest node IDs.")
            grouped: set[str] = set()
            for names in path.groups.values():
                members = set(names)
                if (
                    len(members) < 2
                    or len(members) != len(names)
                    or not members.issubset(path.tests)
                    or grouped & members
                ):
                    raise ValueError(
                        "Each declared group needs at least two distinct, disjoint approved tests."
                    )
                grouped.update(members)
        return self


class Check(Record):
    test: Node
    worker: Token
    outcome: Literal["passed", "failed", "skipped", "xfail", "rerun"]


class Trial(Record):
    code: int
    pytest: Version | None
    xdist: Version | None
    checks: list[Check] = Field(max_length=1024)


class Capture(Record):
    schema_id: Literal["stratum.workers.v1"] = Field(alias="schema")
    path: Token
    stage: Stage
    run: Token
    revision: Revision
    python: Version
    system: Token
    machine: Token
    environment: Digest
    probe: Digest
    probes: list[Trial] = Field(max_length=REPEATS)
    suite: list[Trial] = Field(max_length=2)


def _trial(
    trial: Trial,
    pair: Pair,
    tests: Sequence[str],
    *,
    probe: bool,
    groups: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    issues = []
    if trial.code:
        issues.append(
            {-2: "Timed out", -1: "Runner failed"}.get(trial.code, f"pytest exit {trial.code}")
        )
    if (trial.pytest, trial.xdist) != (pair.pytest, pair.xdist):
        issues.append("Installed versions differ from the requested pair")
    by_test = {c.test: c for c in trial.checks}
    if set(by_test) != set(tests) or len(by_test) != len(trial.checks):
        issues.append("Missing, extra or duplicate test results")
    if any(c.worker not in ("gw0", "gw1") for c in trial.checks):
        issues.append("Missing or unexpected worker identity")
    states = sorted({c.outcome for c in trial.checks if c.outcome != "passed"})
    if states:
        issues.append("Test outcomes include " + ", ".join(states))
    workers = [by_test[t].worker if t in by_test else None for t in tests]
    for name, members in (groups or {}).items():
        if len({by_test[t].worker for t in members if t in by_test}) > 1:
            issues.append(f"Consumer group {name} split across workers")
    if probe and not {"gw0", "gw1"}.issubset(workers):
        issues.append("Both workers must be active")
    state = "passed"
    if issues:
        state = "incomplete"
    elif probe:
        state = "together" if len(set(workers[: len(GROUP)])) == 1 else "split"
    return {
        "state": state,
        "issues": issues,
        "workers": workers,
        "pytest": trial.pytest,
        "xdist": trial.xdist,
        "passed": sum(c.outcome == "passed" for c in trial.checks),
    }


def _stage(row: Capture | None, stage: Stage, pair: Pair, path: Install) -> dict[str, Any]:
    issues: list[str] = []
    probes, suite = [], []
    if row is None:
        issues.append("No capture. Check installation and collector logs")
    else:
        if row.probe != PROBE_ID:
            issues.append("Unknown grouping probe")
        if row.system != path.system or not row.python.startswith(path.python + "."):
            issues.append("Python or operating system differs from the approved path")
        probes = [_trial(t, pair, GROUP + FREE, probe=True) for t in row.probes]
        suite = [_trial(t, pair, path.tests, probe=False, groups=path.groups) for t in row.suite]
        if len(probes) != REPEATS:
            issues.append(f"Need {REPEATS} grouping runs")
        if len(suite) != (0 if stage == "broken" else 2):
            issues.append("Run the selected tests twice on working and candidate only")
        for label, attempts in (("Probe", probes), ("Consumer", suite)):
            for run in attempts:
                issues.extend(f"{label} · {error}" for error in run["issues"])
            if len({run["state"] for run in attempts}) > 1:
                issues.append(f"{label} results varied between runs")
        if stage == "broken" and any(p["state"] == "together" for p in probes):
            issues.append("Broken control did not consistently reproduce the split")
        if stage != "broken" and any(p["state"] == "split" for p in probes):
            issues.append("The shared group split across workers")
    return {
        "stage": stage,
        "requested": pair.model_dump(),
        "python": row.python if row else None,
        "probes": probes,
        "suite": suite,
        "issues": list(dict.fromkeys(issues)),
    }


def compare(policy: Policy, captures: list[Capture], run: str, revision: str) -> dict[str, Any]:
    """Use a trusted policy and run identity. Never infer cause from a pin alone."""
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", run) or not re.fullmatch(
        r"[0-9a-f]{40}", revision
    ):
        raise ValueError("Supply a run ID and a 40-character lowercase commit SHA.")
    indexed: dict[tuple[str, Stage], Capture] = {}
    for c in captures:
        if c.path not in policy.paths or (c.run, c.revision) != (run, revision):
            raise ValueError("Unapproved path, run or revision.")
        if (c.path, c.stage) in indexed:
            raise ValueError("Duplicate capture for path and stage.")
        indexed[c.path, c.stage] = c

    paths = []
    for name, path in policy.paths.items():
        stages = [_stage(indexed.get((name, s)), s, policy.versions[s], path) for s in STAGES]
        issues = []
        envs = {(c.environment, c.python, c.machine, c.system) for c in captures if c.path == name}
        if len(envs) > 1:
            issues.append("Interpreter, machine or other installed packages changed between stages")
        if policy.reason != "loadgroup":
            issues.append(
                "The documented reason must be worker grouping. Leave unrelated or unclear caps in place"
            )
        ready = not issues and not any(s["issues"] for s in stages)
        paths.append(
            {
                "path": name,
                "system": path.system,
                "python": path.python,
                "tests": path.tests,
                "groups": path.groups,
                "issues": issues,
                "stages": stages,
                "ready": ready,
            }
        )

    ready = all(p["ready"] for p in paths)
    return {
        "schema": "stratum.workaround-report.v1",
        "run": run,
        "revision": revision,
        "restriction": policy.restriction,
        "reason": policy.reason,
        "source": policy.source,
        "ready": ready,
        "paths": paths,
        "action": (
            "Review the tested pytest and xdist pair together. Check all constraint files and run full CI before changing the cap."
            if ready
            else "Keep the cap. Resolve the evidence gaps before reviewing any change."
        ),
    }


def render(report: dict[str, Any], markdown: bool = False) -> str:
    heading = "## " if markdown else ""
    lines = [
        f"{heading}{report['restriction']} · {'Ready for review' if report['ready'] else 'Hold'}",
        "",
        report["action"],
        "",
        f"Reason · {report['reason']} · {report['source']}",
        f"Run · {report['run']} · {report['revision']}",
    ]
    for path in report["paths"]:
        lines.extend(
            ["", f"{heading}{path['path']} · Python {path['python']} · {path['system']}", ""]
        )
        for issue in path["issues"]:
            lines.append(f"- {issue}")
        for stage in path["stages"]:
            pair = stage["requested"]
            runs = stage["probes"]
            status = ", ".join(t["state"] for t in runs) or "missing"
            observed = sorted(
                {f"{t['pytest'] or '?'}/{t['xdist'] or '?'}" for t in runs + stage["suite"]}
            )
            suite = ", ".join(t["state"] for t in stage["suite"])
            lines.append(
                f"- {stage['stage']} · pytest {pair['pytest']} / xdist {pair['xdist']} · installed {', '.join(observed) or 'unknown'} · groups {status}"
                + (f" · consumer {suite}" if suite else "")
            )
            lines.extend(f"  - {error}" for error in stage["issues"])
    return "\n".join(lines)


# Narrow search only. Nearby comments are review hints, never policy inputs.
_CAP = re.compile(r"(?<![\w.-])pytest\s*(?:>=?\s*[0-9.]+\s*,\s*)?<\s*9\.2(?:\.0)?(?![\w.])", re.I)
_PIN = re.compile(
    r"(?<![\w.-])pytest[-_]xdist\s*((?:(?:==|!=|>=|<=|<|>|~=)\s*[0-9.*]+)(?:\s*,\s*(?:==|!=|>=|<=|<|>|~=)\s*[0-9.*]+)*)",
    re.I,
)
_GROUP = re.compile(
    r"\b(?:loadgroup|xdist_group)\b|pytest-xdist(?:/issues/|#)138[68]\b|pytest(?:/issues/|#)15303\b",
    re.I,
)
_OTHER = re.compile(r"pytest[-_]forked|pytest\.approx|pytest(?:/issues/|#)15412\b", re.I)


def scan_sites(text: str) -> list[dict[str, Any]]:
    """Show literal constraints. Read adjacent comments, never infer intent from flags."""
    lines = text.splitlines()
    results = []
    for i, line in enumerate(lines):
        active, _, comment = line.partition("#")
        if not active.strip():
            continue
        nearby = [comment]
        for prev in reversed(lines[max(0, i - 5) : i]):
            if not prev.lstrip().startswith("#"):
                break
            nearby.append(prev.strip())
        joined = " ".join(nearby)
        group = bool(_GROUP.search(joined))
        other = bool(_OTHER.search(joined))
        hint = "unknown" if group == other else ("loadgroup" if group else "other")
        for match in _CAP.finditer(active):
            results.append({"line": i + 1, "constraint": re.sub(r"\s", "", match[0]), "hint": hint})
        for match in _PIN.finditer(active):
            results.append(
                {
                    "line": i + 1,
                    "constraint": re.sub(r"\s", "", match[0]),
                    "hint": "check paired version",
                }
            )
        if len(results) > 256:
            raise ValueError("Too many matching sites. Narrow the input.")
    return results

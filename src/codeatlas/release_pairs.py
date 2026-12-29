"""Compare repeated local tests of two interacting distributions. Read data only."""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from codeatlas.downstream import Digest, Record, Token

Package = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=120)]
Version = Annotated[str, Field(pattern=r"^[0-9][a-zA-Z0-9.+!-]{0,79}$")]
Stage = Literal["working", "broken", "candidate"]
ORDER: tuple[Stage, ...] = ("working", "broken", "candidate")


class Observation(Record):
    path: Token
    stage: Stage
    platform: Token
    fixture: Digest
    packages: dict[Package, Version] = Field(min_length=2, max_length=1024)
    outcomes: list[Token] = Field(max_length=24)


class Comparison(Record):
    schema_id: Literal["stratum.release-pair.v1"] = Field(alias="schema")
    consumer: Package
    dependency: Package
    failure: Token
    fixture: Digest
    paths: list[Token] = Field(min_length=1, max_length=32)
    runs: list[Observation] = Field(max_length=96)

    @model_validator(mode="after")
    def check_shape(self) -> "Comparison":
        if self.consumer == self.dependency or self.failure.lower() in {
            "pass",
            "skip",
            "timeout",
            "error",
            "failed",
            "fail",
            "missing",
            "unknown",
        }:
            raise ValueError("Specify distinct distributions and a named failure signature.")
        keys = {(r.path, r.stage) for r in self.runs}
        if len(set(self.paths)) != len(self.paths) or len(keys) != len(self.runs):
            raise ValueError("Duplicate installation path or observation.")
        if any(r.path not in self.paths for r in self.runs):
            raise ValueError("Undeclared installation path.")
        return self


def _review(case: Comparison, path: str) -> dict[str, Any]:
    runs = {row.stage: row for row in case.runs if row.path == path}
    gaps: list[str] = []
    versions: dict[str, list[str]] = {}
    for stage in ORDER:
        if stage not in runs:
            gaps.append(f"Missing {stage} run")
            continue
        row = runs[stage]
        if row.fixture != case.fixture:
            gaps.append(f"{stage} uses a different probe")
        expected = case.failure if stage == "broken" else "pass"
        if len(row.outcomes) < 3 or set(row.outcomes) != {expected}:
            gaps.append(f"{stage} needs three or more consistent {expected} results")
        pair = [row.packages.get(p, "") for p in (case.consumer, case.dependency)]
        if not all(pair):
            gaps.append(f"{stage} lacks the two installed versions")
        versions[stage] = pair
    if len({row.platform for row in runs.values()}) > 1:
        gaps.append("Interpreter or platform changed")
    other = [
        {k: v for k, v in row.packages.items() if k not in {case.consumer, case.dependency}}
        for row in runs.values()
    ]
    if other and any(snapshot != other[0] for snapshot in other):
        gaps.append("Unrelated packages changed")
    if len(runs) == 3:
        working, broken, candidate = (versions[stage] for stage in ORDER)
        if working[0] != broken[0] or working[1] == broken[1]:
            gaps.append("The breaking step must change only the dependency")
        if candidate[1] != broken[1] or candidate[0] == broken[0]:
            gaps.append("The proposed repair must change only the consumer")
    return {"path": path, "versions": versions, "issues": gaps}


def review(case: Comparison) -> dict[str, Any]:
    """A positive result verifies only the named interaction, never a whole migration."""
    paths = [_review(case, path) for path in case.paths]
    problems = [] if all(not p["issues"] for p in paths) else ["One or more paths lack evidence"]
    if any(p["versions"] != paths[0]["versions"] for p in paths):
        problems.append("Installation paths resolved different version pairs")
    return {
        "consumer": case.consumer,
        "dependency": case.dependency,
        "failure": case.failure,
        "paths": paths,
        "issues": problems,
        "verified": not problems,
    }

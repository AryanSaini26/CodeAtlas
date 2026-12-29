"""Compare explicit test requirements against two CI job inventories, without executing CI."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from codeatlas.downstream import Digest
from codeatlas.downstream import Record as Strict
from codeatlas.origin import Label, Limit, Report, Target

Version = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$")]


class Requirement(Target):
    requires: list[Label] = Field(default_factory=list, max_length=64)
    min_cuda: Version | None = None
    dynamic: bool = False


class Runner(Strict):
    job: Label
    image: Label
    attempt: Limit = 1
    selects: list[Label] = Field(max_length=1000)
    provides: list[Label] | None = Field(default=None, max_length=128)
    cuda: Version | None = None
    trusted: bool = False
    cost: Limit


class Inventory(Strict):
    release: Label
    wheel: Digest | None = None
    cases: list[Requirement] = Field(min_length=1, max_length=1000)
    jobs: list[Runner] = Field(max_length=256)

    @model_validator(mode="after")
    def validate_keys(self) -> Self:
        cases = {case.id for case in self.cases}
        if len(cases) < len(self.cases) or len({j.job for j in self.jobs}) < len(self.jobs):
            raise ValueError("Duplicate case or job")
        if sum(len(j.selects) for j in self.jobs) > 10000:
            raise ValueError("Split the plan into smaller inventories")
        for runner in self.jobs:
            selected = set(runner.selects)
            if len(selected) != len(runner.selects) or not selected <= cases:
                raise ValueError("Unknown or duplicated selector")
        return self


def reason(case: Requirement, job: Runner) -> str:
    if (
        case.min_cuda
        and job.cuda
        and tuple(map(int, job.cuda.split("."))) < tuple(map(int, case.min_cuda.split(".")))
    ):
        return f"requires CUDA {case.min_cuda}+"
    if job.provides is not None:
        missing = sorted(set(case.requires) - set(job.provides))
        if missing:
            return f"missing {', '.join(missing)}"
    if case.dynamic or (case.min_cuda and not job.cuda) or (case.requires and job.provides is None):
        return "unknown"
    return "eligible"


class Choice(Strict):
    job: Label
    image: Label
    attempt: Limit
    reason: str
    cost: Limit
    trusted: bool
    result: str | None = None


class Analysis(Strict):
    id: Label
    status: Literal["ready", "gap", "unknown"]
    lost: bool
    evidence: Literal["confirmed", "unverified", "conflict"]
    next_job: Label | None
    choices: list[Choice]


class Plan(Strict):
    format: Literal["stratum.plan.v1"] = "stratum.plan.v1"
    release: Label
    previous: Label | None
    rows: list[Analysis]


def compare(current: Inventory, base: Inventory | None, reports: list[Report]) -> Plan:
    jobs = {j.job: j for j in current.jobs}
    cases = {c.id: c for c in current.cases}
    outcomes: dict[tuple[str, str], str] = {}
    observed: set[str] = set()
    for run in reports:
        job = jobs.get(run.job)
        if (
            job is None
            or run.job in observed
            or (run.release, run.image, run.attempt) != (current.release, job.image, job.attempt)
        ):
            raise ValueError("Duplicate, stale or unexpected job report")
        if current.wheel and current.wheel != run.wheel:
            raise ValueError("Wheel identity changed")
        observed.add(run.job)
        for check in run.checks:
            case = cases.get(check.id)
            if (
                case is None
                or check.id not in job.selects
                or (check.symbol, check.module, check.mode) != (case.symbol, case.module, case.mode)
            ):
                raise ValueError("Observed target disagrees with plan")
            outcomes[(job.job, check.id)] = f"{check.outcome} / {check.state}"
    prior: set[str] = set()
    if base:
        old = {c.id: c for c in base.cases}
        for job in base.jobs:
            for name in job.selects:
                if reason(old[name], job) == "eligible":
                    prior.add(name)
    options: dict[str, list[Choice]] = {name: [] for name in cases}
    for job in current.jobs:
        for name in job.selects:
            options[name].append(
                Choice(
                    job=job.job,
                    image=job.image,
                    attempt=job.attempt,
                    reason=reason(cases[name], job),
                    cost=job.cost,
                    trusted=job.trusted,
                    result=outcomes.get((job.job, name)),
                )
            )
    rows = []
    for name, choices in options.items():
        eligible = [o for o in choices if o.reason == "eligible"]
        uncertain = any(o.reason == "unknown" for o in choices)
        confirmed = [o for o in choices if o.result == "passed / match"]
        conflict = any(o.reason not in ("eligible", "unknown") for o in confirmed) or any(
            o.trusted
            and o.result
            and (o.result.endswith("mismatch") or o.result.startswith("failed"))
            for o in choices
        )
        verified = any(o.trusted for o in confirmed if o in eligible)
        possible = sorted((o.cost, o.job) for o in eligible if o.trusted and not o.result)
        gap = not eligible and not uncertain
        rows.append(
            Analysis(
                id=name,
                status="gap" if gap else "ready" if eligible else "unknown",
                lost=gap and name in prior,
                evidence="conflict" if conflict else "confirmed" if verified else "unverified",
                next_job=possible[0][1] if possible and not verified and not conflict else None,
                choices=choices,
            )
        )
    return Plan(release=current.release, previous=base.release if base else None, rows=rows)


def render(plan: Plan) -> str:
    lines = [
        f"## Stratum runner review for {plan.release}",
        "",
        "| Check | Eligibility | Evidence | Suggested job |",
        "| --- | --- | --- | --- |",
    ]
    for row in plan.rows:
        state = "lost last runner" if row.lost else row.status
        lines.append(f"| {row.id} | {state} | {row.evidence} | {row.next_job or '—'} |")
    return "\n".join(lines)

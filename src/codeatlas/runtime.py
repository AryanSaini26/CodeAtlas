"""Review portable CPU runtime comparisons without importing or executing a model."""

from __future__ import annotations

import math
from pathlib import Path
from statistics import median
from typing import Annotated, Literal, Self

import click
from pydantic import Field, model_validator

from codeatlas.downstream import Digest, Record, Token
from codeatlas.origin import load

LAYOUTS = ("plain", "transposed")
EMBEDDINGS = ("single", "batch")
Value = Annotated[float, Field(gt=0, le=600_000, allow_inf_nan=False)]
Samples = Annotated[list[Value], Field(min_length=5, max_length=200)]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,63}$")]


class Build(Record):
    version: Label
    python: Label
    module: Digest
    native: Digest
    build: Digest
    origin: Literal["distribution", "unverified"]


class Check(Record):
    name: Literal["plain", "transposed", "single", "batch"]
    model: Digest
    inputs: Digest
    batch: int = Field(ge=1, le=1024)
    old_ms: Samples
    new_ms: Samples
    max_error: float = Field(ge=0, le=1e9, allow_inf_nan=False)
    reference_error: float | None = Field(ge=0, le=1e9, allow_inf_nan=False)
    # Numerical summaries come from the capture, never from reevaluating a model here.
    rankings_match: bool | None
    normalized: bool | None
    old_hot_op: Token | None
    new_hot_op: Token | None

    @property
    def correct(self) -> bool:
        if self.name in LAYOUTS:
            return (
                self.reference_error is not None
                and max(self.max_error, self.reference_error) <= 0.005
            )
        return (
            self.max_error <= 0.001
            and self.normalized is True
            and (self.name == "single" or self.rankings_match is True)
        )

    def metrics(self, tail: bool) -> tuple[float, float]:
        def latency(items: list[float]) -> float:
            return sorted(items)[math.ceil(len(items) * 0.95) - 1] if tail else median(items)

        return latency(self.old_ms), latency(self.new_ms)


class Capture(Record):
    format: Literal["stratum.runtime.v1", "stratum.control.v1"]
    target: Token
    cpu: Annotated[str, Field(pattern=r"^[A-Za-z0-9().,+@_ -]{1,120}$")]
    flags: list[Label] = Field(max_length=24)
    provider: Literal["CPUExecutionProvider"]
    threads: int = Field(ge=1, le=64)
    warmups: int = Field(ge=1, le=100)
    old: Build
    new: Build
    checks: list[Check] = Field(min_length=2, max_length=2)

    @property
    def is_control(self) -> bool:
        return self.format == "stratum.control.v1"

    @property
    def environment(self) -> tuple[str, str, tuple[str, ...], int, int]:
        return self.target, self.cpu, tuple(sorted(self.flags)), self.threads, self.warmups

    @model_validator(mode="after")
    def paired(self) -> Self:
        a, b = self.checks
        if self.is_control:
            if self.old != self.new:
                raise ValueError("A control must use the identical runtime in both workers.")
        elif self.old.version == self.new.version or self.old.native == self.new.native:
            raise ValueError("Use two distinct runtime versions and native extensions.")
        if self.old.python != self.new.python:
            raise ValueError("Use the same Python release in both workers.")
        if len({len(xs) for check in self.checks for xs in (check.old_ms, check.new_ms)}) != 1:
            raise ValueError("Each workload needs the same number of paired samples.")
        if (a.name, b.name) == LAYOUTS:
            if a.batch != 16 or b.batch != 16 or a.model == b.model or a.inputs != b.inputs:
                raise ValueError("Use both Gemm layouts with the same 16-row input.")
            if any(
                c.reference_error is None
                or c.normalized is not None
                or c.rankings_match is not None
                for c in self.checks
            ):
                raise ValueError("Missing or inconsistent reference checks.")
        elif (a.name, b.name) == EMBEDDINGS:
            if (
                a.batch != 1
                or b.batch < 3
                or a.model != b.model
                or a.inputs == b.inputs
                or a.rankings_match is not None
                or b.rankings_match is None
                or any(c.normalized is None or c.reference_error is not None for c in self.checks)
            ):
                raise ValueError("Use one embedding model with single and batch inputs.")
        else:
            raise ValueError("Expected plain and transposed, or single and batch.")
        return self


def assess(capture: Capture, limit: int, tail: bool = False) -> str:
    """Never promote a correctness failure or an unverified worker to a pass."""
    if not all(check.correct for check in capture.checks):
        return "output mismatch"
    if any(build.origin != "distribution" for build in [capture.old, capture.new]):
        return "unknown origin"
    if tail and len(capture.checks[0].old_ms) < 20:
        return "insufficient samples"
    for check in capture.checks:
        base, new = check.metrics(tail)
        if new > base * (1 + limit / 100) or (
            capture.is_control and base > new * (1 + limit / 100)
        ):
            return "over budget"
    return "within budget"


def calibrate(runs: list[Capture], limit: int, tail: bool, required: bool) -> list[str]:
    """Match controls by workload, host configuration and exact build, in either order."""
    upgrades = [r for r in runs if not r.is_control]
    controls = [r for r in runs if r.is_control]
    if not upgrades:
        raise ValueError("Include an upgrade capture with your controls.")
    if len({(r.old.version, r.new.version) for r in upgrades}) != 1:
        raise ValueError("Upgrade versions must match.")
    groups = {}
    for r in upgrades:
        key = (r.environment, r.old.model_dump_json(), r.new.model_dump_json())
        groups[key] = r
    used = set()
    problems = []
    for number, r in enumerate(groups.values(), 1):
        for version in [r.old, r.new]:
            matches = [
                i
                for i, c in enumerate(controls)
                if c.environment == r.environment and c.old == version
            ]
            used.update(matches)
            name = f"Group {number} · {r.target} · {r.cpu} · {version.version}"
            if (required or controls) and not matches:
                problems.append(f"{name} · missing control")
            for i in matches:
                state = assess(controls[i], limit, tail)
                if state != "within budget":
                    detail = "noisy control" if state == "over budget" else state
                    problems.append(f"{name} · {detail}")
    if len(used) != len(controls):
        raise ValueError("A control does not match a measured machine and build.")
    return problems


@click.command("runtime")
@click.argument(
    "files", type=click.Path(exists=True, path_type=Path, dir_okay=False), nargs=-1, required=True
)
@click.option(
    "--limit",
    type=click.IntRange(0, 100),
    default=10,
    show_default=True,
    help="Maximum latency increase in percent.",
)
@click.option("--p95", is_flag=True, help="Compare nearest-rank p95, with at least 20 samples.")
@click.option(
    "--require", multiple=True, help="Additional required OS-architecture, e.g. Windows-x86_64."
)
@click.option(
    "--calibrated",
    is_flag=True,
    help="Require a stable same-build control for both versions on every machine.",
)
@click.option("--strict", is_flag=True, help="Exit 1 for missing, inconclusive or blocked targets.")
def runtime(
    files: tuple[Path, ...],
    limit: int,
    p95: bool,
    require: tuple[str, ...],
    strict: bool,
    calibrated: bool,
) -> None:
    """Check matched ONNX Runtime captures. No model files or network access needed."""
    try:
        if len(files) > 16:
            raise ValueError("Use at most 16 captures.")
        runs = [load(path, Capture) for path in files]
        upgrades = [r for r in runs if not r.is_control]
        seen = {r.target for r in upgrades}
        if len({r.model_dump_json() for r in runs}) != len(runs):
            raise ValueError("Do not count an identical capture twice.")
        if (
            len(
                {
                    (
                        r.old.python,
                        r.threads,
                        tuple((c.name, c.model, c.inputs, c.batch) for c in r.checks),
                    )
                    for r in runs
                }
            )
            > 1
        ):
            raise ValueError(
                "The versions, Python release, threads, model and inputs must match across targets."
            )
        problems = calibrate(runs, limit, p95, calibrated)
        if any(
            not value
            or len(value) > 80
            or not value.isascii()
            or not value.replace("-", "").replace("_", "").isalnum()
            for value in require
        ):
            raise ValueError("Use an OS-architecture name.")
    except (OSError, ValueError, RecursionError) as exc:
        raise click.ClickException(f"Invalid capture. {exc}") from exc

    missing = sorted(set(require).difference(seen))
    ok = not missing and not problems
    click.echo(
        f"ONNX Runtime {upgrades[0].old.version} → {upgrades[0].new.version} · {'p95' if p95 else 'median'} · +{limit}% budget"
    )
    for index, run in enumerate(runs, 1):
        state = assess(run, limit, p95)
        ok &= state == "within budget"
        unit = "thread" if run.threads == 1 else "threads"
        kind = f"Control {run.old.version}" if run.is_control else "Run"
        click.echo(f"{kind} {index} · {run.target} · {run.cpu} · {run.threads} {unit} · {state}")
        for case in run.checks:
            old, new = case.metrics(p95)
            click.echo(
                f"  {case.name}: {old:.4f} → {new:.4f} ms ({(new / old - 1) * 100:+.1f}%) · output {'matched' if case.correct else 'failed'}"
            )
    for problem in problems:
        click.echo(problem)
    if problems:
        click.echo("Repeat on an idle machine before attributing any slowdown to the upgrade.")
    elif len(upgrades) == len(runs):
        click.echo("Timing comparison only. No same-build controls supplied.")
    else:
        click.echo("Same-build controls within budget for both versions in each group.")
    for target in missing:
        click.echo(f"{target} · missing capture")
    click.echo("All supplied checks within budget." if ok else "Hold for review.")
    if strict and not ok:
        raise click.exceptions.Exit(1)


if __name__ == "__main__":
    runtime()

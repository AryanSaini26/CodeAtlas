"""Opt-in source checks in trusted Python children. The parent reads data only."""

import hashlib
import json
import os
import secrets
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import Literal, Self

import click
from pydantic import Field, model_validator

from codeatlas.downstream import Digest, Record, Token
from codeatlas.origin import SIZE, Dotted, _definitions, load, write


class Expected(Record):
    id: Token
    module: Dotted
    symbol: Dotted
    path: str = Field(min_length=1, max_length=4096)
    digest: Digest


class Plan(Record):
    format: Literal["stratum.children.v1"]
    parent: Token
    checks: list[Expected] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(self.checks) != len({c.id for c in self.checks}):
            raise ValueError("Use a unique ID for each child.")
        return self

    def fingerprint(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


Location = Literal["expected", "other", "unknown"]


class Receipt(Record):
    format: Literal["stratum.child.v1"]
    parent: Token
    plan: Digest
    id: Token
    process: Token
    location: Location
    digest: Digest | None
    outcome: Literal["passed", "failed"]


def _source(path: Path) -> bytes:
    if path.suffix != ".py" or not path.is_file():
        raise ValueError("Expected a regular Python source file.")
    with path.open("rb") as f:
        source = f.read(SIZE + 1)
    if len(source) > SIZE:
        raise ValueError("Maximum source size is 4 MiB.")
    return source


def _observe(frame: FrameType, expected: Path) -> tuple[Location, str | None]:
    code = frame.f_code
    filename = frame.f_globals.get("__file__")
    if not isinstance(filename, str) or not Path(code.co_filename).is_absolute():
        return "unknown", None
    try:
        actual = Path(code.co_filename).resolve(strict=True)
        if actual != Path(filename).resolve(strict=True):
            return "unknown", None
        if actual != expected:
            # Never follow an unexpected source into a different tree to read it.
            return "other", None
        source = _source(actual)
        fresh = compile(
            source, code.co_filename, "exec", dont_inherit=True, optimize=sys.flags.optimize
        )
        if code in _definitions(fresh):
            return "expected", hashlib.sha256(source).hexdigest()
    except (OSError, RuntimeError, ValueError, SyntaxError):
        pass
    return "unknown", None


@contextmanager
def observe_child(plan: Path, check_id: str, report: Path) -> Iterator[None]:
    """Wrap one task in its own child. Pass a fresh output path, never private arguments."""
    specification = load(plan, Plan)
    check = next((c for c in specification.checks if c.id == check_id), None)
    if check is None or report.exists():
        raise ValueError("Use a planned child ID and a new report path.")
    expected = (plan.absolute().parent / check.path).resolve()
    destination = report.absolute()
    pid = os.getpid()
    hits: set[tuple[Location, str | None]] = set()
    calls = 0

    def track(frame: FrameType, event: str, arg: object) -> None:
        nonlocal calls
        if (
            event != "call"
            or frame.f_code.co_qualname != check.symbol
            or frame.f_globals.get("__name__") != check.module
            or os.getpid() != pid
        ):
            return
        calls += 1
        # This opt-in probe is for a narrow test, not a profiler for hot loops.
        if calls <= 64:
            hits.add(_observe(frame, expected))
        elif calls == 65:
            hits.add(("unknown", None))

    available = sys.getprofile() is None
    if available:
        sys.setprofile(track)
    passed = False
    try:
        yield
        passed = True
    finally:
        if sys.getprofile() is track:
            sys.setprofile(None)
        else:
            hits.clear()
        if os.getpid() == pid:
            location, digest = next(iter(hits)) if len(hits) == 1 else ("unknown", None)
            receipt = Receipt(
                format="stratum.child.v1",
                parent=specification.parent,
                plan=specification.fingerprint(),
                id=check.id,
                process=secrets.token_hex(8),
                digest=digest,
                location=location,
                outcome="passed" if passed else "failed",
            )
            write(destination, receipt.model_dump(mode="json"))


def review(plan: Plan, receipts: list[Receipt]) -> list[dict[str, str]]:
    expected = {c.id: c for c in plan.checks}
    seen: dict[str, Receipt] = {}
    fingerprint = plan.fingerprint()
    for item in receipts:
        if (
            item.id not in expected
            or item.id in seen
            or item.parent != plan.parent
            or item.plan != fingerprint
        ):
            raise ValueError("Duplicate child, unknown child or receipt for a different plan.")
        seen[item.id] = item
    rows = []
    for key, check in expected.items():
        observed = seen.get(key)
        state = "unknown"
        if observed:
            if observed.location == "other":
                state = "mismatch"
            elif observed.location == "expected" and observed.digest:
                state = "match" if observed.digest == check.digest else "mismatch"
        rows.append(
            {"id": key, "origin": state, "execution": observed.outcome if observed else "missing"}
        )
    return rows


@click.command()
@click.argument("plan", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("receipts", nargs=-1, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--strict", is_flag=True, help="Exit 1 unless every planned call matched and returned."
)
@click.option("--json", "as_json", is_flag=True)
def children(plan: Path, receipts: tuple[Path, ...], strict: bool, as_json: bool) -> None:
    """Compare observed child calls with an independent local source plan."""
    try:
        spec = load(plan, Plan)
        if len(receipts) > len(spec.checks):
            raise ValueError("More reports than planned children.")
        rows = review(spec, [load(path, Receipt) for path in receipts])
    except (ValueError, OSError, RecursionError) as exc:
        raise click.ClickException(str(exc)[:500]) from exc
    if as_json:
        click.echo(json.dumps({"parent": spec.parent, "checks": rows}))
    else:
        click.echo(f"Child evidence · {spec.parent}")
        for row in rows:
            click.echo(f"{row['id']} · {row['origin']} · {row['execution']}")
    if strict and not all(
        row["origin"] == "match" and row["execution"] == "passed" for row in rows
    ):
        raise click.exceptions.Exit(1)

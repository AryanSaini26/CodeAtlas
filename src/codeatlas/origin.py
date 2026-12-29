"""Portable observations from trusted, opt-in pytest jobs.

Never conflate the test outcome, the execution site and a runner's eligibility.
Reports carry aliases, module names and fingerprints, never source or arguments.
"""

import hashlib
import json
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from types import CodeType
from typing import Annotated, Literal, Self, TypeVar

from pydantic import Field, model_validator

from codeatlas.downstream import Digest
from codeatlas.downstream import Record as Strict
from codeatlas.downstream import load as read_json

Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
Dotted = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_.]{0,159}$")]
Mode = Literal["wheel", "installed", "source", "editable"]
Site = Literal["checkout", "install", "other", "mixed", "unseen"]
State = Literal["match", "mismatch", "unknown"]
Outcome = Literal["passed", "failed", "skipped", "incomplete"]
Limit = Annotated[int, Field(ge=1, le=1_000_000)]
SIZE = 4 * 1024 * 1024


T = TypeVar("T", bound=Strict)


def load(path: Path, model: type[T]) -> T:
    if path.stat().st_size > SIZE:
        raise ValueError("Input exceeds 4 MiB")
    return model.model_validate(read_json(path))


def write(path: Path, data: object) -> None:
    raw = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    if len(raw) > SIZE:
        raise ValueError("Split the report into smaller jobs (4 MiB limit)")
    with path.open("x", encoding="ascii") as out:
        out.write(raw)


class Job(Strict):
    release: Label
    job: Label
    image: Label
    attempt: Limit = 1


class Target(Strict):
    id: Label
    module: Dotted
    symbol: Dotted
    mode: Mode


class Rule(Target):
    node: Annotated[str, Field(min_length=1, max_length=1024)]


class Policy(Job):
    checkout: str
    install: str | None = None
    wheel: str | None = None
    checks: list[Rule] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_rules(self) -> Self:
        if len(set(c.id for c in self.checks)) != len(self.checks):
            raise ValueError("Duplicate check alias")
        if not self.wheel and any(c.mode == "wheel" for c in self.checks):
            raise ValueError("Wheel checks require a local wheel")
        return self


class Observation(Target):
    outcome: Outcome
    location: Site
    line: Limit | None = None
    file: Digest | None = None
    verified: bool = False
    wheel_file: Digest | None = None

    @property
    def state(self) -> State:
        if self.location == "unseen":
            return "unknown"
        wanted = "checkout" if self.mode in ("source", "editable") else "install"
        if self.location != wanted:
            return "mismatch"
        if not self.verified or not self.line or not self.file:
            return "unknown"
        if self.mode == "wheel" and self.file != self.wheel_file:
            return "mismatch" if self.wheel_file else "unknown"
        return "match"


class Report(Job):
    format: Literal["stratum.run.v1"]
    process: Label
    wheel: Digest | None = None
    checks: list[Observation] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({c.id for c in self.checks}) != len(self.checks):
            raise ValueError("Duplicate observation")
        if not self.wheel and any(c.mode == "wheel" for c in self.checks):
            raise ValueError("Wheel identity is missing")
        return self

    def handoff(self) -> dict[str, str | int]:
        states = [c.state for c in self.checks]
        verdict = (
            "mismatch" if "mismatch" in states else "unknown" if "unknown" in states else "match"
        )
        return {
            "schema": "stratum.origin.v1",
            "release": self.release,
            "attempt": self.attempt,
            "verdict": verdict,
            "matched": states.count("match"),
            "mismatched": states.count("mismatch"),
            "unknown": states.count("unknown"),
        }


def _definitions(code: CodeType) -> list[CodeType]:
    """Collect Python definitions from a compiled file without importing it."""
    result = [code]
    for obj in code.co_consts:
        if isinstance(obj, CodeType):
            result.extend(_definitions(obj))
    return result


@dataclass(frozen=True)
class Hit:
    location: Site
    line: int | None = None
    file: str | None = None
    verified: bool = False
    wheel_file: str | None = None


class Sources:
    """Only resolve files for explicitly requested definitions in trusted local roots."""

    def __init__(self, policy: Policy, base: Path, default_install: Path) -> None:
        self.checkout = (base / policy.checkout).resolve(strict=True)
        self.install = ((base / policy.install) if policy.install else default_install).resolve(
            strict=True
        )
        if self.checkout == self.install or not self.install.is_dir() or not self.checkout.is_dir():
            raise ValueError("Expected distinct checkout and install directories")
        self.wheel = (base / policy.wheel).resolve(strict=True) if policy.wheel else None
        self.digest: str | None = None
        self.members: dict[str, str] = {}
        if self.wheel:
            with self.wheel.open("rb") as stream:
                self.digest = hashlib.file_digest(stream, "sha256").hexdigest()
                with zipfile.ZipFile(stream) as archive:
                    requested = {
                        c.module.replace(".", "/") for c in policy.checks if c.mode == "wheel"
                    }
                    members = {s + suffix for s in requested for suffix in (".py", "/__init__.py")}
                    for info in archive.infolist():
                        name = info.filename
                        if name not in members:
                            continue
                        if name in self.members or info.file_size > SIZE:
                            raise ValueError("Duplicate or oversized wheel source")
                        with archive.open(info) as part:
                            self.members[name] = hashlib.sha256(part.read(SIZE + 1)).hexdigest()

    def observe(self, code: CodeType, module_file: object) -> Hit:
        if not isinstance(module_file, str) or not Path(code.co_filename).is_absolute():
            return Hit("unseen")
        try:
            path = Path(code.co_filename).resolve(strict=True)
            if not path.is_relative_to(self.install) and not path.is_relative_to(self.checkout):
                return Hit("other")
            # A .venv may live under the repo, or the repo in an environment.
            install = path.is_relative_to(self.install) and not (
                self.checkout.is_relative_to(self.install) and path.is_relative_to(self.checkout)
            )
            location: Site = "install" if install else "checkout"
            if (
                path.suffix != ".py"
                or path != Path(module_file).resolve(strict=True)
                or not path.is_file()
            ):
                return Hit(location)
            with path.open("rb") as f:
                source = f.read(SIZE + 1)
            if len(source) > SIZE:
                return Hit(location)
            compiled = compile(
                source, code.co_filename, "exec", dont_inherit=True, optimize=sys.flags.optimize
            )
            fingerprint = (
                self.members.get(path.relative_to(self.install).as_posix()) if install else None
            )
            return Hit(
                location,
                code.co_firstlineno,
                hashlib.sha256(source).hexdigest(),
                code in _definitions(compiled),
                fingerprint,
            )
        except (OSError, ValueError, SyntaxError, RecursionError, RuntimeError):
            return Hit("unseen")

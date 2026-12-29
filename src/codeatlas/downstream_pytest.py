"""Optional, opt-in pytest bridge. Load only in a trusted, serial consumer test job."""

import hashlib
import sys
import time
from collections.abc import Iterator
from math import ceil
from pathlib import Path
from typing import Any

import pytest
from pydantic import Field

from codeatlas.downstream import (
    Check,
    Digest,
    Evidence,
    Observation,
    Record,
    Run,
    Symbol,
    Token,
    load,
    trace_calls,
)


class Capture(Record):
    consumer: Token
    wheel: Digest
    environment: Digest
    upstream: Digest
    attempt: int = Field(ge=1, le=2048)
    module: Token
    symbols: list[Symbol] = Field(min_length=1, max_length=128)
    selectors: dict[Token, str] = Field(min_length=1, max_length=256)


def pytest_addoption(parser: pytest.Parser) -> None:
    section = parser.getgroup("stratum")
    section.addoption("--stratum-run", help="Trusted run metadata and exact pytest node IDs.")
    section.addoption("--stratum-output", help="New file for this run's observations.")


def pytest_configure(config: pytest.Config) -> None:
    source = config.getoption("--stratum-run")
    output = config.getoption("--stratum-output")
    if not source or not output or Path(output).exists():
        raise pytest.UsageError("Supply --stratum-run and a new --stratum-output path.")
    if getattr(config.option, "numprocesses", 0) or hasattr(config, "workerinput"):
        raise pytest.UsageError("Use one serial pytest worker.")
    if sys.getprofile() is not None:
        raise pytest.UsageError("An active profiler owns this thread.")
    try:
        spec = Capture.model_validate(load(Path(source)))
    except (OSError, ValueError) as exc:
        raise pytest.UsageError("Invalid Stratum run metadata.") from exc
    if len(set(spec.selectors.values())) != len(spec.selectors):
        raise pytest.UsageError("Expected unique node IDs.")
    config.pluginmanager.register(Recorder(spec, Path(output)))


class Recorder:
    def __init__(self, spec: Capture, output: Path):
        self.start = time.perf_counter()
        self.spec = spec
        self.output = output
        self.names = {node: name for name, node in spec.selectors.items()}
        self.startup_ms: int | None = None
        self.checks: list[Check] = []
        self.reports: dict[str, list[pytest.TestReport]] = {}

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        if session.testsfailed:
            return
        nodes = [item.nodeid for item in session.items]
        if len(nodes) != len(self.names) or set(nodes) != self.names.keys():
            raise pytest.UsageError("Collected tests must match the approved run exactly.")

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.reports.setdefault(report.nodeid, []).append(report)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item: pytest.Item) -> Iterator[None]:
        start = time.perf_counter()
        if self.startup_ms is None:
            self.startup_ms = ceil((start - self.start) * 1000)
        with trace_calls(self.spec.symbols, self.spec.module) as calls:
            yield
        duration = ceil((time.perf_counter() - start) * 1000)
        self.record(item.nodeid, duration, calls)

    def record(self, node: str, ms: int, calls: list[Observation]) -> None:
        reports = self.reports.pop(node, [])
        phases = [report.when for report in reports]
        if len(set(phases)) != len(phases):
            raise pytest.UsageError("Separate retries into independent runs.")
        failure = next((r for r in reports if r.failed), None)
        data: dict[str, Any] = dict(name=self.names[node], ms=ms, calls=calls)
        if failure:
            # Compare failure locations without copying traceback text or argument values.
            crash = getattr(failure.longrepr, "reprcrash", None)
            line = getattr(crash, "lineno", 0)
            fingerprint = f"{self.names[node]}:{line}"
            data["state"] = "fail" if failure.when == "call" else failure.when
            data["signature"] = "failure-" + hashlib.sha256(fingerprint.encode()).hexdigest()[:16]
        elif any(r.skipped for r in reports):
            data["state"] = "skip"
        elif phases == ["setup", "call", "teardown"]:
            data["state"] = "pass"
        else:
            data.update(state="infrastructure", signature="incomplete")
        self.checks.append(Check.model_validate(data))

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if exitstatus not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
            return
        if len(self.checks) != len(self.names) or self.startup_ms is None:
            return
        meta = self.spec.model_dump(exclude={"module", "symbols", "selectors"})
        run = Run(**meta, startup_ms=self.startup_ms, checks=self.checks)
        with self.output.open("x", encoding="utf-8") as handle:
            handle.write(Evidence(runs=[run]).model_dump_json(indent=2) + "\n")

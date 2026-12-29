"""Opt in with pytest -p codeatlas.origin_pytest --stratum-origin … --origin-out …"""

import os
import secrets
import sys
import sysconfig
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from codeatlas.origin import Hit, Observation, Outcome, Policy, Report, Rule, Sources, load, write


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("stratum")
    group.addoption(
        "--stratum-origin", help="Local release policy with test aliases and expected sources."
    )
    group.addoption("--origin-out", help="New file for one process and job attempt.")


def pytest_configure(config: pytest.Config) -> None:
    policy = config.getoption("--stratum-origin")
    output = config.getoption("--origin-out")
    if not policy and not output:
        return
    if not policy or not output or Path(output).exists():
        raise pytest.UsageError("Supply --stratum-origin and a new --origin-out file.")
    if getattr(config.option, "numprocesses", 0) or hasattr(config, "workerinput"):
        raise pytest.UsageError("Record one serial worker per process.")
    try:
        spec = load(Path(policy), Policy)
        sources = Sources(spec, Path(policy).absolute().parent, Path(sysconfig.get_path("purelib")))
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as error:
        raise pytest.UsageError("Check the local origin policy, directories and wheel.") from error
    config.pluginmanager.register(Recorder(spec, sources, Path(output)))


class Recorder:
    def __init__(self, spec: Policy, sources: Sources, output: Path) -> None:
        self.spec = spec
        self.sources = sources
        self.output = output
        self.rules: dict[str, list[Rule]] = defaultdict(list)
        self.hits: dict[str, Hit] = {}
        self.events: dict[str, list[pytest.TestReport]] = defaultdict(list)
        self.pid = os.getpid()
        for check in spec.checks:
            self.rules[check.node].append(check)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Iterator[None]:
        rules = self.rules.get(item.nodeid)
        if not rules or sys.getprofile() is not None:
            yield
            return
        aliases: dict[tuple[str, str], list[str]] = defaultdict(list)
        for rule in rules:
            aliases[(rule.module, rule.symbol)].append(rule.id)
        observed: set[tuple[int, str]] = set()

        def profile(frame: FrameType, event: str, arg: Any) -> None:
            if event != "call":
                return
            module = frame.f_globals.get("__name__")
            if not isinstance(module, str):
                return
            target = aliases.get((module, frame.f_code.co_qualname))
            if not target or os.getpid() != self.pid:
                return
            source = frame.f_globals.get("__file__")
            key = (id(frame.f_code), str(source))
            if key in observed:
                return
            if len(observed) >= 2048:
                for name in target:
                    self.hits[name] = Hit("unseen")
                return
            observed.add(key)
            hit = self.sources.observe(frame.f_code, source)
            for name in target:
                prior = self.hits.setdefault(name, hit)
                if prior != hit:
                    self.hits[name] = (
                        Hit("mixed") if prior.location != hit.location else Hit("unseen")
                    )

        sys.setprofile(profile)
        try:
            yield
        finally:
            if sys.getprofile() is profile:
                sys.setprofile(None)
            else:
                for rule in rules:
                    self.hits[rule.id] = Hit("unseen")

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.nodeid in self.rules:
            self.events[report.nodeid].append(report)

    def result(self, rule: Rule) -> Observation:
        events = self.events[rule.node]
        phases = [e.when for e in events]
        hit = self.hits.get(rule.id, Hit("unseen"))
        outcome: Outcome = "incomplete"
        if len(phases) != len(set(phases)):
            hit = Hit("unseen")
        elif any(e.failed for e in events):
            outcome = "failed"
        elif any(e.skipped for e in events):
            outcome = "skipped"
        elif phases == ["setup", "call", "teardown"] and all(e.passed for e in events):
            outcome = "passed"
        return Observation(**rule.model_dump(exclude={"node"}), outcome=outcome, **asdict(hit))

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if os.getpid() != self.pid:
            return
        report = Report(
            format="stratum.run.v1",
            release=self.spec.release,
            job=self.spec.job,
            image=self.spec.image,
            attempt=self.spec.attempt,
            process=secrets.token_hex(8),
            wheel=self.sources.digest,
            checks=[self.result(c) for c in self.spec.checks],
        )
        try:
            write(self.output, report.model_dump())
        except (OSError, ValueError) as exc:
            raise pytest.UsageError("Cannot save Stratum observations to a new file.") from exc

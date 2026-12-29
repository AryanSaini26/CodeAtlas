"""Opt-in pytest plugin for a trusted checkout, distinct from offline analysis."""

import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from codeatlas.revision_impact import pin

SCHEMA = "stratum.backend-run.v1"
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,99}")
OUTCOMES = {"passed", "skipped", "failed", "rerun", "xfail", "xpass"}


def pytest_addoption(parser: Any) -> None:
    group = parser.getgroup("stratum")
    group.addoption("--stratum-log", help="Create a backend-diff observation file")
    group.addoption("--stratum-backend", help="Name matching --backend")
    group.addoption("--stratum-environment", help="Your immutable runner / lockfile ID")
    group.addoption("--stratum-run", help="Unique run ID shared by its shards")
    group.addoption("--stratum-shard", default="1/1", help="Shard number / total, e.g. 2/3")


def _revision(root: Path) -> str:
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=normal"], cwd=root
    ):
        raise ValueError("Record in a clean checkout with the log outside the tree.")
    return pin(root, "HEAD")


class Recorder:
    def __init__(self, config: Any) -> None:
        self.path = Path(config.option.stratum_log).resolve()
        if self.path.exists():
            raise ValueError("Choose a new --stratum-log path.")
        self.root = Path(config.rootpath)
        if self.root != Path(
            subprocess.check_output(
                ["git", "rev-parse", "--show-toplevel"], cwd=self.root, text=True
            ).strip()
        ):
            raise ValueError("Set pytest --rootdir to the Git root for stable node IDs.")
        self.revision = _revision(self.root)
        self.fields: dict[str, str] = {}
        for key in ("backend", "environment", "run"):
            value = getattr(config.option, "stratum_" + key)
            if not value or not LABEL.fullmatch(value):
                raise ValueError(f"Supply a short label for --stratum-{key}.")
            self.fields[key] = value
        self.shard = config.option.stratum_shard
        shard_numbers(self.shard)
        self.collected: set[str] = set()
        self.checks: dict[str, list[str]] = defaultdict(list)

    def pytest_collection_finish(self, session: Any) -> None:
        self.collected.update(item.nodeid for item in session.items)

    def pytest_runtest_logreport(self, report: Any) -> None:
        if report.when != "call" and report.passed:
            return
        if hasattr(report, "wasxfail"):
            result = "xpass" if report.passed else "xfail"
        else:
            result = report.outcome
        self.collected.add(report.nodeid)
        self.checks[report.nodeid].append(result)

    def pytest_sessionfinish(self, session: Any, exitstatus: int) -> None:
        import pytest

        try:
            if _revision(self.root) != self.revision:
                raise ValueError("The commit changed during collection.")
            data = dict(
                schema=SCHEMA,
                revision=self.revision,
                shard=self.shard,
                **self.fields,
                exit=int(exitstatus),
                checks={k: self.checks[k] for k in sorted(self.collected)},
            )
            with self.path.open("x", encoding="utf-8") as output:
                json.dump(data, output)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise pytest.UsageError(f"Could not record Stratum evidence. {exc}") from exc


def shard_numbers(value: object) -> tuple[int, int]:
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,2}/[1-9][0-9]{0,2}", value):
        number, total = map(int, value.split("/"))
        if number <= total:
            return number, total
    raise ValueError("Use N/TOTAL for each shard, 1 <= N <= TOTAL <= 999.")


def pytest_configure(config: Any) -> None:
    import pytest

    if config.option.stratum_log and not hasattr(config, "workerinput"):
        try:
            config.pluginmanager.register(Recorder(config), "stratum-recorder")
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise pytest.UsageError(str(exc)) from exc

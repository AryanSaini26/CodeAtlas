"""A minimal pytest timing plugin. Keep all reports outside evaluated checkouts."""

import json
import os
import time
from pathlib import Path

observations = {}


def pytest_runtest_logreport(report):
    if report.failed or report.when == "call" or report.skipped:
        observations[report.nodeid] = (report.outcome, time.monotonic_ns())


def pytest_sessionfinish(session, exitstatus):
    Path(os.environ["STUDY_REPORT"]).write_text(json.dumps(observations))

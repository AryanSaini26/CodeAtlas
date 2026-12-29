"""Record the pytest/xdist workers in *this* interpreter, without installing Stratum.

Run this file by absolute path from a trusted consumer checkout. Never run tests
named by downloaded evidence. Only explicit CLI arguments can start a suite.
"""

import argparse
import hashlib
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
from importlib import import_module
from importlib.metadata import distributions, version
from pathlib import Path
from typing import Any

# Put grouped items first. A broken scheduler assigns those to different
# workers. Independent items are needed to prove the second worker was active.
PROBE = """import pytest

@pytest.mark.xdist_group("shared")
@pytest.mark.parametrize("case", range(4))
def test_shared(case):
    pass

@pytest.mark.parametrize("case", range(4))
def test_free(case):
    pass
"""
GROUP = tuple(f"test_probe.py::test_shared[{i}]" for i in range(4))
FREE = tuple(f"test_probe.py::test_free[{i}]" for i in range(4))
REPEATS = 3
PROBE_ID = hashlib.sha256(PROBE.encode()).hexdigest()


def environment() -> str:
    """Compare other installed Python distributions without exposing private names."""
    packages = sorted(
        (d.name, d.version)
        for d in distributions()
        if d.name.lower().replace("_", "-") not in ("pytest", "pytest-xdist")
    )
    return hashlib.sha256(json.dumps(packages).encode()).hexdigest()


class Results:
    """Only keep test IDs, outcomes and worker IDs, never messages or output."""

    def __init__(self) -> None:
        self.checks: list[dict[str, str]] = []

    def pytest_runtest_logreport(self, report: Any) -> None:
        if report.when != "call" and report.passed:
            return
        name = report.nodeid
        # xdist <= 3.8 decorated the node ID. New versions send the group
        # separately. Worker identity, not that suffix, is the observation.
        if "@" in name and "@" in name.split("]")[-1]:
            name = name.rsplit("@", 1)[0]
        self.checks.append(
            {
                "test": name,
                "worker": getattr(report, "worker_id", "local"),
                "outcome": "xfail" if hasattr(report, "wasxfail") else report.outcome,
            }
        )


def _child(destination: Path, tests: list[str]) -> None:
    import pytest

    xdist = import_module("xdist")

    if (pytest.__version__, xdist.__version__) != (version("pytest"), version("pytest-xdist")):
        raise RuntimeError("Imported modules disagree with installed distributions.")
    results = Results()
    options = ["-n", "2", "--dist=loadgroup", "-q"]
    if tests:
        # Match python -m pytest in the consumer's own checkout.
        sys.path.insert(0, str(Path.cwd()))
    else:
        options += ["-p", "xdist.plugin", "-c", "pytest.ini"]
    code = pytest.main([*options, *(tests or ["test_probe.py"])], plugins=[results])
    destination.write_text(
        json.dumps(
            {
                "code": int(code),
                "checks": results.checks,
                "pytest": version("pytest"),
                "xdist": version("pytest-xdist"),
            }
        ),
        encoding="utf-8",
    )


def attempt(tests: list[str], timeout: int) -> dict[str, Any]:
    failed = {"code": -1, "checks": [], "pytest": None, "xdist": None}
    with tempfile.TemporaryDirectory(prefix="stratum-work-") as scratch:
        base = Path(scratch)
        dest = base / "result.json"
        env = os.environ.copy()
        if not tests:
            for key in list(env):
                if key.startswith(("PYTEST_", "COV_CORE_", "COVERAGE_")):
                    del env[key]
            env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
            (base / "test_probe.py").write_text(PROBE, encoding="utf-8")
            (base / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        command = [sys.executable, "-I", str(Path(__file__).resolve()), "_run", str(dest), *tests]
        with subprocess.Popen(
            command,
            env=env,
            cwd=Path.cwd() if tests else base,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=os.name == "posix",
        ) as proc:
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                return {**failed, "code": -2}
            if proc.returncode or not dest.is_file():
                return failed
        data: dict[str, Any] = json.loads(dest.read_text(encoding="utf-8"))
        return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", required=True, help="Policy path ID, e.g. pypi-linux")
    parser.add_argument("--stage", choices=("working", "broken", "candidate"), required=True)
    parser.add_argument("--run", required=True, help="One unique ID shared by this comparison")
    parser.add_argument("--revision", required=True, help="Consumer Git commit, 40 hex digits")
    parser.add_argument("--test", action="append", default=[], help="Exact trusted pytest node ID")
    parser.add_argument("--output", type=Path, required=True, help="New capture filename")
    parser.add_argument("--timeout", type=int, default=120, help="Seconds per subprocess")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 3600:
        parser.error("Use a timeout from 1 to 3600 seconds.")
    if args.stage == "broken" and args.test:
        parser.error("The broken control runs only the synthetic probe.")
    if any(not name or name.startswith(("-", "@")) or "::" not in name for name in args.test):
        parser.error("Pass explicit pytest node IDs like tests/test_files.py::test_write.")
    if args.output.exists():
        parser.error("Use a new output file for each capture.")
    report = {
        "schema": "stratum.workers.v1",
        "path": args.path,
        "stage": args.stage,
        "run": args.run,
        "revision": args.revision,
        "python": platform.python_version(),
        "system": sys.platform,
        "environment": environment(),
        "probe": PROBE_ID,
        "machine": platform.machine(),
        "probes": [attempt([], args.timeout) for _ in range(REPEATS)],
        "suite": [attempt(args.test, args.timeout) for _ in range(2)] if args.test else [],
    }
    if environment() != report["environment"]:
        parser.error("Installed distributions changed while collecting evidence.")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print(f"Saved {args.path} / {args.stage}. Run stratum workarounds to evaluate the evidence.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["_run"]:
        _child(Path(sys.argv[2]), sys.argv[3:])
    else:
        main()

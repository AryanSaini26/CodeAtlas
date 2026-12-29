"""Isolated historical import and behavior probes beyond the two interactive cases."""

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
# Each row compares the same two upstream wheels with pinned consumers.
OLD = {"click": "8.0.3", "jinja2": "3.0.3", "itsdangerous": "2.0.1", "werkzeug": "2.0.3"}
NEW = {"click": "8.1.7", "jinja2": "3.1.2", "itsdangerous": "2.1.2", "blinker": "1.6.2"}
CASES = [
    ("cli-help", "click", "8.1.8", "8.2.0", "typer", ("0.15.3", "0.16.0"), {}),
    ("template", "jinja2", "3.0.3", "3.1.0", "flask", ("1.1.2", "2.0.2", "2.0.3"), OLD),
    ("signing", "itsdangerous", "2.0.1", "2.1.0", "flask", ("1.1.2", "2.0.3"), OLD),
    ("wrappers", "werkzeug", "2.0.3", "2.1.0", "flask", ("1.1.2", "2.0.3"), OLD),
    (
        "login-security",
        "werkzeug",
        "2.0.3",
        "2.1.0",
        "flask_login",
        ("0.5.0", "0.6.2"),
        dict(OLD, flask="2.0.3"),
    ),
    ("url-quote", "werkzeug", "2.3.7", "3.0.0", "flask", ("2.2.2", "2.2.5", "2.3.3"), NEW),
    (
        "login-urls",
        "werkzeug",
        "2.3.7",
        "3.0.0",
        "flask_login",
        ("0.6.2", "0.6.3"),
        dict(NEW, flask="2.3.3"),
    ),
    ("test-client", "werkzeug", "3.0.6", "3.1.0", "flask", ("2.2.5", "2.3.3"), NEW),
]


def smoke(case, consumer):
    module = importlib.import_module(consumer)
    if case == "test-client":
        module.Flask("probe", root_path=".").test_client()
    if case == "cli-help":
        from typer.testing import CliRunner

        app = module.Typer()

        @app.command()
        def greet(name: str):
            print(name)

        result = CliRunner().invoke(app, ["--help"])
        if result.exception:
            raise result.exception
        if result.exit_code or "Usage" not in result.stdout:
            raise AssertionError("expected command help")


def probe(case, consumer):
    start = time.perf_counter_ns()
    try:
        smoke(case, consumer)
    except (ImportError, AttributeError, TypeError, AssertionError) as exc:
        # Only record predictable error categories and missing symbols.
        match = re.search(
            r"cannot import name '([a-zA-Z_]+)'|has no attribute '([a-zA-Z_]+)'|([a-zA-Z_.]+metavar)",
            str(exc),
        )
        issue = next((s for s in match.groups() if s), None) if match else None
        state = f"{type(exc).__name__}.{issue}" if issue else type(exc).__name__
    else:
        state = "pass"
    return {"state": state, "probe_us": (time.perf_counter_ns() - start) // 1000}


def worker(case, consumer, paths):
    sys.path[:0] = paths
    cold = probe(case, consumer)
    # Keep the worker alive for a second invocation against an already-used interpreter.
    warm = probe(case, consumer)
    print(json.dumps({**cold, "warm": warm}))


def run(folder, dest, unpacked):
    lock = dict(
        line.split(" --hash=sha256:")
        for line in (ROOT / "matrix-wheels.txt").read_text().splitlines()
    )
    files = {}
    for path in folder.glob("*.whl"):
        package, version, *_ = path.name.split("-")
        key = f"{package.lower()}=={version}"
        if key in lock and hashlib.sha256(path.read_bytes()).hexdigest() == lock[key]:
            # Only expand hash-pinned artifacts from the reviewed matrix lock.
            files[key] = unpacked / key
            with ZipFile(path) as bundle:
                bundle.extractall(files[key])
    environment = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "system": platform.system(),
        "dependencies": {
            pkg: importlib.metadata.version(pkg)
            for pkg in ["MarkupSafe", "shellingham", "rich", "typing_extensions"]
        },
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    rows = []
    for case, upstream, base, head, consumer, versions, deps in CASES:
        for version in versions:
            row = dict(
                case=case,
                upstream=upstream,
                consumer=consumer,
                version=version,
                dependencies={k: v for k, v in deps.items() if k != upstream},
            )
            for revision in (base, head):
                pins = {**deps, upstream: revision, consumer: version}
                paths = [str(files[f"{k}=={v}"]) for k, v in pins.items()]
                attempts = []
                for _ in range(3):
                    start = time.perf_counter_ns()
                    proc = subprocess.run(
                        [
                            sys.executable,
                            "-I",
                            str(Path(__file__).resolve()),
                            "--worker",
                            case,
                            consumer,
                            *paths,
                        ],
                        text=True,
                        capture_output=True,
                        env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"},
                        timeout=30,
                    )
                    if proc.returncode:
                        raise RuntimeError(proc.stderr)
                    attempts.append(
                        {
                            **json.loads(proc.stdout),
                            "process_us": (time.perf_counter_ns() - start) // 1000,
                        }
                    )
                row["base" if revision == base else "head"] = dict(
                    version=revision, attempts=attempts
                )
            rows.append(row)
            print(
                case,
                version,
                [[a["state"] for a in row[side]["attempts"]] for side in ("base", "head")],
                flush=True,
            )
    dest.write_text(json.dumps({"environment": environment, "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs="+", help=argparse.SUPPRESS)
    parser.add_argument("--wheels", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(*args.worker[:2], args.worker[2:])
    elif args.wheels and args.output:
        with TemporaryDirectory() as folder:
            run(args.wheels, args.output, Path(folder))
    else:
        parser.error("Specify --wheels and --output")

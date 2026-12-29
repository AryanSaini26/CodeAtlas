"""Re-run approved, local Python wheels. No requests, credentials or customer data."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata as metadata
import json
import os
import platform
import subprocess
import sys
import time
import warnings
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "src"))
from codeatlas.downstream import Evidence, Policy, replay, trace_calls  # noqa: E402

MATRICES = {
    "httpx": (
        ["0.27.2", "0.28.0"],
        ["httpx._client.Client.__init__", "httpx._client.AsyncClient.__init__"],
        [
            ("starlette", "0.36.3", ["client-headers", "strict-warnings"]),
            ("starlette", "0.37.2", ["client-headers", "strict-warnings"]),
            ("openai", "1.55.2", ["default-client", "async-client"]),
            ("openai", "1.55.3", ["default-client", "async-client"]),
        ],
    ),
    "click": (
        ["8.2.1", "8.3.0"],
        ["click.core.Parameter.value_is_missing"],
        [
            ("typer", version, ["argument-missing", "argument-present"])
            for version in ("0.17.4", "0.18.0")
        ],
    ),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel(folder, package, version):
    key = f"{package}=={version}"
    hashes = dict(
        line.split(" --hash=sha256:") for line in (ROOT / "wheels.txt").read_text().splitlines()
    )
    path = (folder / f"{package}-{version}-py3-none-any.whl").resolve(strict=True)
    if digest(path) != hashes[key]:
        raise ValueError(f"Wrong wheel for {key}")
    return path


def get_test(package):
    if package == "openai":
        from openai import AsyncOpenAI, OpenAI

        def initialize(test):
            if test == "async-client":
                asyncio.run(AsyncOpenAI(api_key="unused").close())
            else:
                OpenAI(api_key="unused").close()

        return initialize
    if package == "starlette":
        from starlette.testclient import TestClient

        async def app(scope, receive, send):
            raise AssertionError("No request expected")

        def headers(test):
            if test == "strict-warnings":
                warnings.simplefilter("error", DeprecationWarning)
            client = TestClient(app, headers={"user-agent": "probe"})
            try:
                if client.headers["user-agent"] != "probe":
                    raise AssertionError("Header changed")
            finally:
                client.close()

        return headers

    from typer import Typer
    from typer.testing import CliRunner

    def argument(test):
        app = Typer()

        @app.command()
        def hello(name: str):
            print(f"Hello {name}")

        supplied = test == "argument-present"
        result = CliRunner().invoke(app, ["Ada"] if supplied else [])
        if supplied:
            if result.exit_code or "Hello Ada" not in result.output:
                raise AssertionError("Expected greeting")
        elif result.exit_code != 2 or "Missing argument" not in result.output:
            raise AssertionError("Expected a usage error")

    return argument


def worker(folder, family, version, index):
    _, symbols, clients = MATRICES[family]
    package, release, tests = clients[index]
    upstream, consumer = wheel(folder, family, version), wheel(folder, package, release)
    sys.path[:0] = [str(upstream), str(consumer)]
    check = get_test(package)
    for project, path in ((family, upstream), (package, consumer)):
        if not sys.modules[project].__file__.startswith(str(path) + os.sep):
            raise RuntimeError(f"Wrong source for {project}")
    checks = []
    for name in tests:
        start = time.perf_counter()
        state, signature = "pass", None
        with warnings.catch_warnings(), trace_calls(symbols, package) as calls:
            warnings.simplefilter("default")
            try:
                check(name)
            except (TypeError, DeprecationWarning, AssertionError) as exc:
                state = "fail"
                signature = (
                    type(exc).__name__ + "-" + hashlib.sha256(str(exc).encode()).hexdigest()[:12]
                )
                print(
                    package, release, version, name, type(exc).__name__, str(exc), file=sys.stderr
                )
        checks.append(
            dict(
                name=name,
                state=state,
                signature=signature,
                calls=[c.model_dump() for c in calls],
                ms=ceil(1000 * (time.perf_counter() - start)),
            )
        )
    print(json.dumps(checks))


def record(folder, family, out):
    versions, symbols, clients = MATRICES[family]
    environment = {
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "packages": {
            name: metadata.version(name)
            for name in (
                "anyio",
                "certifi",
                "distro",
                "h11",
                "httpcore",
                "idna",
                "jiter",
                "pydantic",
                "pydantic-core",
                "typing_extensions",
                "rich",
                "shellingham",
                "sniffio",
                "tqdm",
            )
        },
        "probe_sha256": digest(Path(__file__)),
    }
    env_hash = hashlib.sha256(json.dumps(environment, sort_keys=True).encode()).hexdigest()
    consumers = {}
    for idx, (package, release, tests) in enumerate(clients):
        consumers[f"{package}-{release}"] = dict(
            package=package,
            version=release,
            wheel=digest(wheel(folder, package, release)),
            environment=env_hash,
            tests=tests,
            priority=len(clients) - idx,
        )
    policy = Policy.model_validate(
        dict(
            schema="stratum.downstream.v1",
            package=family,
            base=digest(wheel(folder, family, versions[0])),
            head=digest(wheel(folder, family, versions[1])),
            symbols=symbols,
            consumers=consumers,
        )
    )
    reports = {"base": [], "candidate": []}
    for attempt in range(1, 4):
        for idx, (cid, client) in enumerate(consumers.items()):
            for side, version in list(zip(reports, versions))[:: 1 if attempt % 2 else -1]:
                start = time.perf_counter()
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(Path(__file__).resolve()),
                        str(folder),
                        family,
                        "--worker",
                        version,
                        str(idx),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=45,
                    env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"},
                )
                if proc.returncode:
                    raise RuntimeError(proc.stderr)
                checks = json.loads(proc.stdout)
                startup = max(
                    0, ceil((time.perf_counter() - start) * 1000) - sum(c["ms"] for c in checks)
                )
                reports[side].append(
                    dict(
                        attempt=attempt,
                        consumer=cid,
                        upstream=digest(wheel(folder, family, version)),
                        environment=env_hash,
                        wheel=client["wheel"],
                        startup_ms=startup,
                        checks=checks,
                    )
                )
                if attempt == 1:
                    print(cid, side, startup, proc.stderr.strip(), flush=True)
    runs = {side: Evidence.model_validate({"runs": rows}) for side, rows in reports.items()}
    replay(policy, runs["base"], runs["candidate"], 100000)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in {
        "environment": environment,
        "policy": policy.model_dump(by_alias=True),
        **{k: v.model_dump() for k, v in runs.items()},
    }.items():
        (out / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("family", choices=MATRICES)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.wheels, args.family, args.worker[0], int(args.worker[1]))
    elif args.out:
        record(args.wheels, args.family, args.out)
    else:
        parser.error("Supply an output directory with --out.")

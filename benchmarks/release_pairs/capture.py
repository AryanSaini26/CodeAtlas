"""Replay just the four included offline probes. No downloads or dependency changes."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
probe = here / "probe.py"
fingerprint = hashlib.sha256(probe.read_bytes()).hexdigest()
expected = {
    "starlette": ("TypeError", "unexpected keyword argument 'app'", "client-argument"),
    "flask": ("ImportError", "cannot import name 'url_quote'", "url-quote"),
    "typer": ("TypeError", "TyperArgument.make_metavar()", "argument-help"),
    "toolbelt": ("ImportError", "cannot import name 'appengine'", "appengine-import"),
}
installed = """import importlib.metadata as m,json,platform
print(json.dumps([platform.python_version(), platform.system(), platform.machine(),
 {p.name.lower().replace('_','-'):p.version for p in m.distributions()}]))"""


def capture(folder, line):
    key, first, last, working, broken, *pins = line.split()
    error, message, label = expected[key]
    dependency = working.partition("==")[0].lower()
    consumer = first.partition("==")[0].lower()
    result = dict(
        schema="stratum.release-pair.v1",
        dependency=dependency,
        consumer=consumer,
        failure=label,
        fixture=fingerprint,
        paths=["linux"],
        runs=[],
    )
    for stage, pair in [
        ("working", [first, working]),
        ("broken", [first, broken]),
        ("candidate", [last, broken]),
    ]:
        py = folder / f"{key}-{stage}" / "bin/python"
        python, system, machine, versions = json.loads(
            subprocess.check_output([py, "-I", "-c", installed], timeout=30)
        )
        desired = dict(pin.lower().split("==") for pin in pair + pins)
        if desired != versions or system != "Linux":
            raise ValueError(f"Wrong installed packages or platform in {key}-{stage}")
        outcomes = []
        for _ in range(3):
            proc = subprocess.run(
                [py, "-I", probe, key], capture_output=True, text=True, timeout=45
            )
            if proc.returncode == 0:
                outcomes.append("pass")
            elif (
                proc.returncode == 1
                and error + ":" in proc.stderr
                and message in proc.stderr.splitlines()[-1]
            ):
                outcomes.append(label)
            else:
                raise RuntimeError(f"Unexpected probe error in {key}-{stage}")
        result["runs"].append(
            dict(
                path="linux",
                stage=stage,
                platform=f"{system}-{machine}-{python}",
                fixture=fingerprint,
                packages=versions,
                outcomes=outcomes,
            )
        )
    return result


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve()
    for spec in (here / "specifications").read_text().splitlines():
        item = capture(target, spec)
        key = spec.split()[0]
        (here / (key + ".json")).write_text(json.dumps(item, indent=2, sort_keys=True) + "\n")
        print(key, [row["outcomes"] for row in item["runs"]], flush=True)

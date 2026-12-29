"""One isolated, trusted Python process. Controlled by capture.py over pipes."""

import hashlib
import json
import platform
import re
import sys
from collections import Counter
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns

import numpy as np
import onnxruntime as ort
from onnxruntime.capi import onnxruntime_pybind11_state as extension


def identify():
    dist = metadata.distribution("onnxruntime")
    paths = [Path(m.__file__).resolve() for m in (ort, extension)]
    native = paths[1]
    # Check the actual loaded locations against the installed distribution.
    # A location match doesn't authenticate a wheel or its external libraries.
    members = {Path(dist.locate_file(f)).resolve() for f in (dist.files or ())}
    aligned = all(p in members for p in paths) and ort.__version__ == dist.version
    return {
        "version": ort.__version__,
        "python": platform.python_version(),
        "module": hashlib.sha256(paths[0].read_bytes()).hexdigest(),
        "native": hashlib.sha256(native.read_bytes()).hexdigest(),
        "build": hashlib.sha256(ort.get_build_info().encode()).hexdigest(),
        "origin": "distribution" if aligned else "unverified",
    }


def create(model, threads, profile=False):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.enable_profiling = profile
    session = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise ValueError("CPU-only execution required.")
    return session


def hot_op(model, feeds, threads):
    instrumented = create(model, threads, profile=True)
    for _ in range(3):
        instrumented.run(None, feeds)
    trace = Path(instrumented.end_profiling())
    costs = Counter()
    for event in json.loads(trace.read_text(encoding="utf-8")):
        name = event.get("args", {}).get("op_name", "")
        if event["cat"] == "Node" and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", name):
            costs[name] += event.get("dur", 0)
    trace.unlink()
    return costs.most_common(1)[0][0] if costs else None


def main():
    model = Path(sys.argv[1]).read_bytes()
    threads = int(sys.argv[2])
    session = create(model, threads)
    output = sys.argv[3]
    with np.load("inputs.npz", allow_pickle=False) as archive:
        feeds = dict(archive)
    if len(session.get_outputs()) != 1:
        raise ValueError("Use a self-contained ONNX graph with one output tensor.")
    np.save(f"{output}.npy", session.run(None, feeds)[0], allow_pickle=False)
    info = identify()
    print(json.dumps(info), flush=True)
    for line in sys.stdin:
        if line.strip() == "profile":
            answer = hot_op(model, feeds, threads)
        elif line.strip() == "run":
            start = perf_counter_ns()
            result = session.run(None, feeds)[0]
            answer = (perf_counter_ns() - start) / 1_000_000
            if not np.all(np.isfinite(result)):
                raise ValueError("Non-finite output on timed input.")
        else:
            raise ValueError("Unknown worker instruction.")
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()

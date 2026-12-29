"""Alternate two trusted local CPU runtimes. Never transmit a model or download a wheel."""

import argparse
import hashlib
import json
import platform
import re
import subprocess
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

import numpy as np

from codeatlas.origin import write
from codeatlas.runtime import Capture

WORKER = Path(__file__).resolve().with_name("worker.py")
SEED = 7351


def machine():
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    cpu = platform.processor() or arch
    flags = []
    info = Path("/proc/cpuinfo")
    if info.is_file():
        section = info.read_text().split("\n\n")[0]
        fields = {
            k.strip(): v.strip()
            for k, v in (line.split(":", 1) for line in section.splitlines() if ":" in line)
        }
        cpu = fields.get("model name", cpu)
        capabilities = fields.get("flags", fields.get("Features", "")).split()
        flags = sorted(
            set(capabilities)
            & {
                "avx",
                "avx2",
                "avx512f",
                "avx512_fp16",
                "avx512_bf16",
                "f16c",
                "neon",
                "fphp",
                "asimdhp",
                "sve",
                "sve2",
                "sve2p1",
                "sme",
                "sme2",
            }
        )
    return {
        "target": f"{platform.system()}-{arch}",
        "cpu": re.sub(r"[^A-Za-z0-9().,+@_ -]", "", cpu)[:120] or arch,
        "flags": flags,
    }


def digest(data):
    return hashlib.sha256(data).hexdigest()


def gemm(m=16, k=1024, n=768):
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    # Non-square B. Toggle transB AND transpose the stored weights.
    rng = np.random.default_rng(SEED)
    a, b, c = [
        (rng.standard_normal(shape) * 0.03).astype("float16") for shape in ((m, k), (k, n), (n,))
    ]
    reference = a.astype("float32") @ b.astype("float32") + c
    for transpose in (False, True):
        layout = np.ascontiguousarray(b.T if transpose else b)
        graph = helper.make_graph(
            [helper.make_node("Gemm", ["A", "B", "C"], ["Y"], transB=int(transpose))],
            "paired",
            [helper.make_tensor_value_info("A", TensorProto.FLOAT16, (m, k))],
            [helper.make_tensor_value_info("Y", TensorProto.FLOAT16, (m, n))],
            [numpy_helper.from_array(layout, "B"), numpy_helper.from_array(c, "C")],
        )
        model = helper.make_model(graph, ir_version=8, opset_imports=[helper.make_opsetid("", 17)])
        onnx.checker.check_model(model)
        yield (
            ("transposed" if transpose else "plain"),
            model.SerializeToString(),
            {"A": a},
            reference,
        )


def embeddings(model, single, batch):
    graph = model.read_bytes()
    for label, file in [("single", single), ("batch", batch)]:
        with np.load(file, allow_pickle=False) as archive:
            feeds = dict(archive)
        sizes = {v.shape[0] for v in feeds.values() if v.ndim}
        if (
            len(sizes) != 1
            or (label == "single" and sizes != {1})
            or (label == "batch" and not 3 <= next(iter(sizes)) <= 1024)
        ):
            raise ValueError("Provide one single input and a batch of 3–1024 rows.")
        if not all(
            v.ndim and v.dtype.kind in "biuf" and np.isfinite(v).all() for v in feeds.values()
        ):
            raise ValueError("Inputs must be finite numeric tensors with a batch dimension.")
        yield label, graph, feeds, None


@contextmanager
def start(python, directory, threads, slot):
    cmd = [str(python.absolute()), "-I", str(WORKER), "model.onnx", str(threads), slot]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=directory
    ) as proc:
        try:
            yield proc
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def reply(proc, operation=None):
    if operation:
        print(operation, file=proc.stdin, flush=True)
    data = proc.stdout.readline()
    if not data:
        raise ValueError("Worker exited before returning a result.")
    return json.loads(data)


def quality(outputs, reference, size):
    expected_shape = (size, reference.shape[1] if reference is not None else 384)
    if not all(
        v.shape == expected_shape and v.dtype.kind == "f" and np.all(np.isfinite(v))
        for v in outputs
    ):
        raise ValueError(f"Expected two finite floating outputs of shape {expected_shape}.")
    a, b = [v.astype("float64") for v in outputs]
    error = float(np.max(np.abs(a - b)))
    ref_error = normalized = rankings_match = None
    if reference is not None:
        ref_error = float(max(np.max(np.abs(v - reference)) for v in (a, b)))
    else:
        norms = [np.linalg.norm(v, axis=1) for v in (a, b)]
        normalized = all(np.all(np.abs(d - 1) <= 0.001) for d in norms)
        if size > 1:
            # First row is the query, remaining rows are the retrieval corpus.
            def ranking(v):
                unit = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-15)
                return np.argsort(-(unit[1:] @ unit[0]), kind="stable")[:10].tolist()

            rankings_match = ranking(a) == ranking(b)
    return {
        "max_error": error,
        "reference_error": ref_error,
        "normalized": normalized,
        "rankings_match": rankings_match,
    }


def paired(args, name, graph, feeds, reference):
    with tempfile.TemporaryDirectory(prefix="stratum-") as scratch, ExitStack() as stack:
        base = Path(scratch)
        (base / "model.onnx").write_bytes(graph)
        with (base / "inputs.npz").open("wb") as f:
            np.savez(f, **feeds)
        ids = [
            digest(k.encode())
            + digest(str(v.dtype).encode())
            + digest(str(v.shape).encode())
            + digest(v.tobytes())
            for k, v in sorted(feeds.items())
        ]
        size = next(iter(feeds.values())).shape[0]
        out = {
            "name": name,
            "model": digest(graph),
            "inputs": digest("".join(ids).encode()),
            "batch": size,
        }
        workers = {}
        versions = {}
        for slot in ("old", "new"):
            proc = stack.enter_context(start(getattr(args, slot), base, args.threads, slot))
            workers[slot] = proc
            versions[slot] = reply(proc)
            out[slot + "_ms"] = []
        outputs = [np.load(base / f"{slot}.npy", allow_pickle=False) for slot in workers]
        out.update(quality(outputs, reference, size))
        for i in range(args.warmups + args.rounds):
            for slot in ("new", "old") if i % 2 else ("old", "new"):
                ms = reply(workers[slot], "run")
                if i >= args.warmups:
                    out[slot + "_ms"].append(ms)
        for slot, proc in workers.items():
            out[slot + "_hot_op"] = reply(proc, "profile") if args.profile else None
        return versions, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="Trusted baseline Python executable")
    parser.add_argument("new", type=Path, help="Trusted candidate Python executable")
    parser.add_argument("report", type=Path, help="New JSON report")
    parser.add_argument("--rounds", type=int, default=40)
    parser.add_argument("--warmups", type=int, default=8)
    parser.add_argument(
        "--control", action="store_true", help="Run an identical build twice for a noise check."
    )
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument(
        "--profile", action="store_true", help="Collect a separate profile after timed runs"
    )
    parser.add_argument(
        "--model",
        type=Path,
        help="Optional self-contained normalized 384-dimensional embedding model",
    )
    parser.add_argument("--single", type=Path, help="One row in NPZ format")
    parser.add_argument(
        "--batch", type=Path, help="Query followed by at least two documents in NPZ format"
    )
    args = parser.parse_args()
    if not (1 <= args.threads <= 64 and 1 <= args.warmups <= 100 and 5 <= args.rounds <= 200):
        parser.error("Use 1–64 threads, 1–100 warmups and 5–200 rounds.")
    if any((args.model, args.single, args.batch)) and not all(
        (args.model, args.single, args.batch)
    ):
        parser.error("Provide --model, --single and --batch together.")
    if args.report.exists():
        parser.error("Choose a new report path.")
    source = embeddings(args.model, args.single, args.batch) if args.model else gemm()
    try:
        checks = []
        versions = None
        for case in source:
            current, check = paired(args, *case)
            if versions is not None and current != versions:
                raise ValueError("Runtime identity changed between workers.")
            versions = current
            checks.append(check)
        report = Capture.model_validate(
            {
                "format": "stratum.control.v1" if args.control else "stratum.runtime.v1",
                "threads": args.threads,
                "warmups": args.warmups,
                "provider": "CPUExecutionProvider",
                **machine(),
                **versions,
                "checks": checks,
            }
        )
        write(args.report, report.model_dump())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

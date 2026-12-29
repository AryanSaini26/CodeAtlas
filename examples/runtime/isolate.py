"""Try to reproduce a slowdown with a synthetic FP16 Gemm. No source weights are used."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median
from types import SimpleNamespace

import capture


def shape(source: Path, index: int) -> tuple[int, int, int, int]:
    """Accept only statically typed rank-2 inputs with a constant B and vector bias."""
    import onnx

    if source.stat().st_size > 64 * 1024**2:
        raise ValueError("Select a local graph declaration under 64 MiB.")
    g = onnx.load(source, load_external_data=False, format="protobuf").graph
    if not 0 <= index < len(g.node):
        raise ValueError("Select an existing zero-based node index.")
    op = g.node[index]
    if op.domain or op.op_type != "Gemm" or len(op.input) != 3:
        raise ValueError("Only standard Gemm with constant weights and bias is supported.")
    attrs = {a.name: onnx.helper.get_attribute_value(a) for a in op.attribute}
    if (
        set(attrs) - {"transA", "transB", "alpha", "beta"}
        or attrs.get("transA", 0)
        or attrs.get("transB", 0) not in (0, 1)
        or any(attrs.get(a, 1) != 1 for a in ("alpha", "beta"))
    ):
        raise ValueError("Require transA=0 and unit alpha and beta.")
    transpose = int(attrs.get("transB", 0))
    tensors = {v.name: v for v in g.initializer}
    types = {v.name: v.type.tensor_type for v in [*g.input, *g.value_info]}
    a, b, c = op.input
    if a not in types or any(key not in tensors for key in (b, c)):
        raise ValueError("Need declared activation dimensions and constant B and bias.")
    if any(
        t != onnx.TensorProto.FLOAT16
        for t in [types[a].elem_type, tensors[b].data_type, tensors[c].data_type]
    ):
        raise ValueError("Expected three float16 inputs.")
    m, k = (d.dim_value for d in types[a].shape.dim)
    inner, n = list(tensors[b].dims)[:: -1 if transpose else 1]
    if (
        inner != k
        or list(tensors[c].dims) != [n]
        or not (1 <= m <= 128 and 1 <= k <= 4096 and 1 <= n <= 4096 and k * n <= 4194304)
    ):
        raise ValueError("Require bounded fixed M,K,N and a matching vector bias.")
    return m, k, n, transpose


def qualifies(trials, limit):
    """Fail closed on noise, mismatched outputs, or a changed hottest operation."""
    states = []
    for control, versions, result in trials:
        a, b = median(result["old_ms"]), median(result["new_ms"])
        if max(result["max_error"], result["reference_error"]) > 0.005:
            return False
        if any(v["origin"] != "distribution" for v in versions.values()):
            return False
        if result["old_hot_op"] != "Gemm" or result["new_hot_op"] != "Gemm":
            return False
        if versions["old"]["python"] != versions["new"]["python"]:
            return False
        if not control and versions["old"]["version"] == versions["new"]["version"]:
            return False
        if control:
            if versions["old"] != versions["new"] or max(a, b) > min(a, b) * (1 + limit / 100):
                return False
        elif versions["old"]["native"] == versions["new"]["native"] or b <= a * (1 + limit / 100):
            return False
        states.append(control)
    if states != [True, True, False, False]:
        return False
    return all(
        r["old"] == trials[0][1]["old"] and r["new"] == trials[1][1]["old"]
        for _, r, _ in trials[2:]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path)
    parser.add_argument("node", type=int)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--limit", type=int, default=10, choices=range(1, 101), metavar="1..100")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output folder.")
    m, k, n, t = shape(args.graph, args.node)
    case = list(capture.gemm(m, k, n))[t]
    trials = []
    for u, v in [
        (args.old, args.old),
        (args.new, args.new),
        (args.old, args.new),
        (args.old, args.new),
    ]:
        opts = SimpleNamespace(old=u, new=v, threads=1, warmups=8, rounds=60, profile=True)
        versions, check = capture.paired(opts, *case)
        trials.append((u == v, versions, check))
    if not qualifies(trials, args.limit):
        raise SystemExit(
            "Inconclusive. Controls, output, build, Gemm profile or repeated slowdown did not hold. Nothing exported."
        )
    args.out.mkdir()
    (args.out / "synthetic.onnx").write_bytes(case[1])
    (args.out / "evidence.json").write_text(
        json.dumps(
            dict(
                shape=[m, k, n],
                transB=t,
                seed=capture.SEED,
                limit=args.limit,
                machine=capture.machine(),
                trials=trials,
            ),
            indent=2,
        ),
        encoding="utf8",
    )
    capture.np.savez(args.out / "inputs.npz", **case[2])
    print("Synthetic Gemm slowdown reproduced. Review shapes and machine metadata before sharing.")


if __name__ == "__main__":
    main()

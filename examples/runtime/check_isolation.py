"""Optional checks with the local ONNX extras installed. No customer model needed."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import capture
import isolate
import onnx


def main():
    with TemporaryDirectory() as work:
        path = Path(work) / "private.onnx"
        for i, (_, model, _, _) in enumerate(capture.gemm(3, 21, 33)):
            graph = onnx.load_from_string(model)
            graph.graph.name = "DoNotCopyThis"
            path.write_bytes(graph.SerializeToString())
            dims = isolate.shape(path, 0)
            assert dims == (3, 21, 33, i)
            regenerated = list(capture.gemm(*dims[:3]))[i][1]
            assert b"DoNotCopyThis" not in regenerated and regenerated == model
            graph.graph.node[0].op_type = "MatMul"
            path.write_bytes(graph.SerializeToString())
            try:
                isolate.shape(path, 0)
            except ValueError:
                pass
            else:
                raise AssertionError("Accepted unsupported graph")
    a = {"native": "a", "origin": "distribution", "python": "3.12", "version": "1"}
    b = dict(a, native="b", version="2")
    trials = []
    for u, v in [(a, a), (b, b), (a, b), (a, b)]:
        trials.append(
            (
                u == v,
                dict(old=u, new=v),
                dict(
                    old_ms=[1.0] * 60,
                    new_ms=[1.0 if u == v else 1.5] * 60,
                    max_error=0,
                    reference_error=0,
                    old_hot_op="Gemm",
                    new_hot_op="Gemm",
                ),
            )
        )
    assert isolate.qualifies(trials, 10)
    for i, k, v in [
        (0, "old_ms", [2.0] * 60),
        (1, "max_error", 1),
        (2, "new_hot_op", "Cast"),
        (3, "new_ms", [1.05] * 60),
    ]:
        copy = deepcopy(trials)
        copy[i][2][k] = v
        assert not isolate.qualifies(copy, 10)
    print("Synthetic isolation and negative controls passed.")


if __name__ == "__main__":
    main()

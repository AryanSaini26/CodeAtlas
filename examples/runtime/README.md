# Should we upgrade ONNX Runtime?

[Open the runtime comparison](https://aryansaini.dev/stratum/runtime/). Inspect both runs before deciding. The viewer reads JSON locally and accepts up to 16 captures of 128 KiB each. It never opens an ONNX model. Select a measurement to inspect individual timings, switch from median to p95, add a machine to the required list, or download the review as Markdown.

## Review the included runs

From the repository root in a Python 3.11+ virtual environment, run

```sh
python -m pip install -e .
stratum runtime examples/runtime/run-1.json examples/runtime/run-2.json
stratum runtime examples/runtime/run-1.json examples/runtime/run-2.json --require Windows-x86_64 --strict
```

The second command reports both sessions. The last deliberately exits 1. One workload exceeded the default 10% limit in one session, and the inputs contain no native Windows observation. Use `--limit 30` for a 30% allowance or `--p95` for nearest-rank p95 with at least 20 pairs per workload. The check requires every supplied workload on every supplied run to meet the limit. Additional targets use the recorded OS and normalized architecture, such as `Linux-aarch64`. A target name alone says nothing about a particular chip. Review the CPU model, flags and worker identities before accepting evidence.

Both runs used an AMD EPYC 9V74 Linux x86-64 host, Python 3.12.16, NumPy 2.6.0, ONNX 1.24.0 and one inference thread. Each layout got eight warmups and 60 pairs of measured calls. The candidate's median with transposed weights rose 29.7% in the first session and fell 3.7% in the second. Both passed the numerical checks. These short runs on a shared host disagree. Repeat on idle, representative machines before deciding. No claim about other CPUs, production models or kernel selection follows from these captures.

## Take a new measurement

Only run trusted Python interpreters and trusted model files. The worker runs locally under isolated Python with installed site packages. It has your normal OS permissions. No installation, model download or remote job happens during capture.

```sh
python -m pip install numpy onnx
python -m venv .venv/old
python -m venv .venv/new
.venv/old/bin/python -m pip install numpy==2.6.0 onnxruntime==1.28.0
.venv/new/bin/python -m pip install numpy==2.6.0 onnxruntime==1.32.0
python examples/runtime/capture.py .venv/old/bin/python .venv/new/bin/python run.json --threads 1 --warmups 8 --rounds 60 --profile
stratum runtime run.json --strict
```

Choose versions with wheels for your OS and Python. On Windows use `Scripts/python.exe` in each environment. Match the two NumPy versions, CPU allocation and thread count. Use a new output path each time. The script starts independent child processes for the two builds on each workload. It alternates old-first and new-first, times synchronous calls inside each process, and collects an optional three-call operator profile in a separate untimed session. A profile reports only the busiest operation type by total node time. No proof of hardware-specific internals is implied.

The default fixture multiplies a 16 × 1024 matrix by a 1024 × 768 matrix using FP16 Gemm. It transposes the stored weights together with the graph attribute. Both workloads must agree with a shared FP32 reference and across versions to 0.005 absolute error on their first outputs. Nonfinite results fail capture. The fixed tolerance is specific to this seeded fixture.

## Check embedding output

For an optional second experiment, supply a single self-contained ONNX model with one normalized, pooled 384-dimensional output per row. Use NPZ archives with matching numeric input names, dtypes and row counts. The first archive has one query. The second has the query followed by two or more corpus rows. Supply the exact same inputs across machines.

```sh
python examples/runtime/capture.py .venv/old/bin/python .venv/new/bin/python text.json --model encoder.onnx --single query.npz --batch retrieval.npz --profile
stratum runtime text.json --strict
```

The check compares finite output tensors, unit norms and cross-version maximum absolute error with a tolerance of 0.001. For the batch it also requires the same top ten document order by cosine similarity, or all documents if fewer. Stable sorting favors the original order for ties. Use a separately exported pooled encoder. A raw token-level graph will fail the shape check. Matching ranks on one example does not establish retrieval quality for a corpus.

## Scope and trust

- Keep synthetic and embedding captures in separate reviews. Matching versions, Python, threads, graph digests and input fingerprints are required across the files in each review. Each file must contain both workloads. Exact duplicate captures are rejected.
- Each worker reports its loaded Python module, native extension and runtime build fingerprints. Their locations are checked against installed distribution metadata. Unverified origin, a quality failure, insufficient samples, a missing target or a budget miss fails strict mode. These checks do not authenticate submitted data or all shared libraries.
- The local report includes CPU model, selected feature flags, software versions, hashes, aggregated output checks and individual timings. It omits file paths, raw inputs, model weights, vectors, and profile traces. A fingerprint can still reveal a known model or input. Share only reviewed reports.
- The runner keeps intermediate files in a temporary directory. Use an external CI timeout for native model execution. Repeat runs to assess scheduling noise. A result within budget is a check on the supplied inputs, never automatic release approval.

## Verification

Run `python -m pytest tests/test_runtime.py --no-cov` with the development dependencies. For the optional browser regression suite install Python Playwright and Chromium, then use `python examples/runtime/check_viewer.py`. Set `CHROMIUM_PATH` to choose a local Chromium executable. The checks exercise imports, malformed reports, exports, controls, keyboard focus, local file privacy and five viewport widths.

Further background is available in the [upstream CPU regression discussion](https://github.com/microsoft/onnxruntime/issues/35063) and [ONNX Runtime profiling guide](https://onnxruntime.ai/docs/performance/tune-performance/profiling-tools.html).

## Check timing noise before deciding

Capture both builds twice on the same machine with matching settings. Use fresh output paths.

```sh
python examples/runtime/capture.py .venv/old/bin/python .venv/old/bin/python aa.json --control --rounds 60
python examples/runtime/capture.py .venv/new/bin/python .venv/new/bin/python bb.json --control --rounds 60
python examples/runtime/capture.py .venv/old/bin/python .venv/new/bin/python ab.json --rounds 60
stratum runtime aa.json ab.json bb.json --strict --calibrated
```

The browser accepts those three files together. Controls use `stratum.control.v1` and require the entire worker identity to match. A comparison without controls is descriptive. Supply at least one control or use `--calibrated` to require coverage of both builds per CPU, platform, flags, thread count, warmup count and model/input configuration. `--strict` returns 1 on a missing or unstable control. Upgrade comparisons are directional. For controls, the larger latency divided by the smaller must fit the same allowance. This catches suspicious speedups too. Match CPU allocation and power settings yourself. Metadata cannot identify a physical machine.

“Try noise check” in the viewer uses `docs/runtime/controls.js`. The 16 measured sessions ran on a shared AMD EPYC 9V74 Linux x86-64 host with the default FP16 fixture, one thread, eight warmups and 60 paired timings per layout. Worker launch order was AB, AA, BA, BB, AA, AA, AB, BA, BB, BB, AA, BB, AB, AB, BA, BA. A was 1.28.0 and B was 1.32.0. BA captures are reoriented to compare B against A. Four of sixteen control comparisons exceeded +10% in the forward direction. Two additional speedups triggered the two-sided noise check. Four of sixteen upgrade comparisons exceeded +10%. This fixture illustrates a reason to retest, without establishing that the versions are equivalent.

## Isolate a synthetic FP16 Gemm

For a trusted local ONNX graph, specify a zero-based node index. The optional script reads the declaration with external data disabled. It creates a new graph and seeded inputs using only the selected matrix dimensions and transposition. Only that synthetic graph runs.

```sh
python examples/runtime/check_isolation.py
python examples/runtime/isolate.py local.onnx 3 .venv/old/bin/python .venv/new/bin/python reproduction --limit 10
```

Supported cases are standard FP16 Gemm with static 2-D activation, constant weights, vector bias, no transA, and unit alpha and beta. Graph declarations must fit 64 MiB. M is at most 128, K and N at most 4096 and K × N at most 4,194,304. The tool runs two same-build controls and two fresh upgrade trials, using the default output tolerance. An inconclusive result exits without writing a bundle. Export requires a repeated slowdown, both stable controls, matching outputs, verified worker origins and Gemm as the busiest profiled operator in every worker. A change in fusion or in surrounding operations may remove the original issue. A successful probe demonstrates the isolated operation only.

Review the generated model, inputs and `evidence.json` before sharing. They expose matrix dimensions and machine metadata. No automatic upload occurs. The evidence bundle is independent of the two-layout viewer format.

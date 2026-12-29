# A marker moved between two tests

[Open the comparison](https://aryansaini.dev/stratum/coverage/) or use the same HTML offline. The file embeds the extracted names, definition lines, marker names and Git blob IDs for one Python module. It contains no remote script or upload endpoint.

We parsed three versions of [vLLM's multimodal render tests](https://github.com/vllm-project/vllm/blob/a870fdfe89641d4a27b560c70d9d6d88a19d98d1/tests/entrypoints/e2e/scale_out/render/test_render_multimodal.py). The [pytest setup hook](https://github.com/vllm-project/vllm/blob/a870fdfe89641d4a27b560c70d9d6d88a19d98d1/tests/entrypoints/e2e/conftest.py#L16-L26) establishes the backend policy. No vLLM tests or GPU jobs ran as part of this replay.

| Source revision | Functions | Rust exclusion | Definition line |
| --- | ---: | --- | ---: |
| [9d233f17](https://github.com/vllm-project/vllm/pull/73018) | 3 | Local file rejection | 111 |
| [a870fdfe](https://github.com/vllm-project/vllm/pull/75470) | 4 | Domain check | 113 |
| [9e755498](https://github.com/vllm-project/vllm/pull/78542) | 4 | Local file rejection | 145 |

A check counting functions and skip markers sees identical totals on the last two versions. Their Rust selectors differ in both directions. The Python policy has no exclusion for this marker and sees no eligibility changes on the repair.

## Reproduce with a full local vLLM Git history

Run from Stratum with the full package installed. The script reads three pinned Git commits and compares its output against the embedded snapshot records. It never imports the target test module.

```sh
python benchmarks/backend/replay.py ../vllm
stratum backend-diff --repo ../vllm \
  --base a870fdfe89641d4a27b560c70d9d6d88a19d98d1 \
  --head 9e755498934071aca9a85bec6e66616e000c5186 \
  --backend Rust=skip_rust_frontend --backend Python \
  --file tests/entrypoints/e2e/scale_out/render/test_render_multimodal.py \
  --format json > ../comparison.json
```

For the first transition, expect two collection suggestions for Rust and one for Python. The repair suggests two for Rust and none for Python. Required CI stays intact. A suggestion does not establish test execution, correctness or savings.

## Validate independently

Run `pytest -o addopts='' tests/test_backend_diff.py` for the local two-parent Git merges, marker and parameter cases, partial runs and an actual pytest collection and run on a synthetic fixture. For the optional browser checks, install Playwright and its browser, then run `python benchmarks/backend/check_viewer.py`. Set `BROWSER` to chromium, firefox or webkit. `BROWSER_BIN` can point to an existing executable and `AXE` to a local axe-core script.

For the next evaluation, freeze the marker policy and select unseen changes from two suites. Have a maintainer compare the flagged selectors with path overlap, marker counts, the existing CI selector and a type checker. Count items that already have an equivalent warning, false alarms, missed changes, intentional exclusions and cases where the owner lacks execution evidence. Record time to confirmation separately from compute. The replay above is a known example, outside that evaluation.

# Stratum

Start from a failed Python test, stack trace or bug report. Compare the last local file with other leads in the same commit. Stratum also provides the CodeAtlas graph explorer for navigation and impact queries.

**[Which copy did pytest run?](https://aryansaini.dev/stratum/origin/)** In a recorded example, both tests pass even when the checkout shadows the installed wheel. [Trace your own definitions](https://github.com/AryanSaini26/CodeAtlas/tree/main/examples/origin) and check whether any eligible CI job still runs them.

**[Compare backend tests](https://aryansaini.dev/stratum/coverage/)** on three vLLM revisions. A single marker moved between two tests. [Check your merge](cli.md#compare-backend-tests) against both parents, then compare the plan with actual pytest outcomes. The browser viewer reads local reports without uploads.

**[Review a pytest version cap](https://aryansaini26.github.io/CodeAtlas/workarounds/)** across two Linux installs. All 144 synthetic probe calls passed, yet the known broken pair split the group on all six runs. [Collect your own evidence](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/workarounds).

**[Compare downstream test orders](https://aryansaini26.github.io/CodeAtlas/downstream/)** on recorded HTTPX and Click upgrades. Adjust the CI budget to see the failures an order missed. [Record your own consumer tests](https://github.com/AryanSaini26/CodeAtlas/tree/main/benchmarks/downstream).

**[Try three real fixes in your browser](https://aryansaini26.github.io/CodeAtlas/try/)** · [Download the portable Python CLI](https://aryansaini26.github.io/CodeAtlas/try/#local)

Pick a file before seeing the patch. Compare the leads when they disagree, then try a bug in your own repository.

![Replay showing two different leads for Django 13297](assets/investigate.svg)

## Try a Failure

```sh
uvx --from git+https://github.com/AryanSaini26/CodeAtlas.git stratum investigate --file failure.txt
```

See [setup](getting-started.md) for the full graph CLI and [MCP tools](mcp-tools.md) for agent integration. Use committed source and check the named test before running it.

## Graph Quick Start

From a clone of CodeAtlas, install `python -m pip install ".[mcp,api]"` into a virtual environment.


```bash
cd your-repo
codeatlas init                 # write codeatlas.toml + .codeatlas/
codeatlas index --workers 4    # parallel parse + graph build
codeatlas stats                # node/edge counts
codeatlas rank --limit 10      # top-10 PageRank
codeatlas hotspots --limit 10  # high-risk churn × in-degree
codeatlas serve                # start MCP server on stdio
```

See [Getting Started](getting-started.md) for the full walkthrough.

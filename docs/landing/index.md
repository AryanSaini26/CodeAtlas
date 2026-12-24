# Investigate a Python failure

Use a local traceback, bug report or pytest node ID to find a first file to read, with a second lead when the traceback and ranking disagree. [Start here](../getting-started.md).

![Traceback and alternative in Django](../assets/investigate.svg)

## Explore the graph

From the CodeAtlas checkout install the optional tools with `python -m pip install ".[api,mcp]"`, then switch to your target project.

```bash
codeatlas index .
stratum ui
```

Start an MCP server with `codeatlas serve` in that project.

```json
{
  "mcpServers": {
    "codeatlas": { "command": "codeatlas", "args": ["serve"] }
  }
}
```

## Screens

![Dashboard](../assets/screenshots/02-overview.png)

![Stratum hosted gateway](../assets/screenshots/07-hosted.png)

![Blast-radius diff](../assets/screenshots/06-diff.png)

## What's in the box

- **24 languages** via tree-sitter — Python, TypeScript/TSX, Go, Rust, JavaScript, Java, Kotlin, C, C++, C#, Ruby, PHP, Scala, Bash, Lua, Elixir, Swift, Haskell, SQL, Zig, OCaml, Julia, PowerShell, Svelte.
- **Graph analysis** — PageRank, label-propagation communities, cycle detection, dead code, hotspots, coverage gaps, shortest path, file coupling.
- **Exports** — DOT, JSON, Mermaid, GraphML, CSV, Cypher.
- **Sync** — file watcher, GitHub webhook, `pre-commit install` hook.
- **Visibility** — CLI, HTTP/JSON API, React web UI, VS Code extension.

## Links

- GitHub: <https://github.com/AryanSaini26/CodeAtlas>
- Docs: <https://aryansaini26.github.io/CodeAtlas/>
- VS Code extension: *(pending marketplace publish)*

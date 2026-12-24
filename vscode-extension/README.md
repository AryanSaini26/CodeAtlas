# Stratum VS Code Extension

Select a traceback in a trusted local workspace and run **Stratum: Investigate Python Failure**. The extension reads committed Python sources through the installed `stratum` executable on PATH. The selection goes over stdin. Results open beside the editor. No HTTP server is required for this command. For multiple roots, pick the repository to inspect.

Install with `pipx install git+https://github.com/AryanSaini26/CodeAtlas.git`, then restart VS Code.

Query your CodeAtlas knowledge graph from the editor. Assumes `codeatlas server` (or `codeatlas ui`) is running and reachable at `codeatlas.apiBase` (default `http://127.0.0.1:8080`).

## Commands

- **CodeAtlas: Search Symbols** — Full-text search the graph; jump to the match.
- **CodeAtlas: Show Symbol at Cursor** — Open a side panel with signature, docstring, and call neighbors for the symbol under the cursor.
- **CodeAtlas: Open Web UI** — Open the React UI in your browser.

## Settings

- `codeatlas.apiBase` — Base URL of the API (default `http://127.0.0.1:8080`).
- `codeatlas.apiKey` — Optional `X-API-Key` for servers started with `--api-key`.

## Development

```bash
cd vscode-extension
npm install
npm run compile
# Then press F5 in VS Code to launch an Extension Development Host
```

## Packaging

```bash
npm install -g @vscode/vsce
npm run package   # produces codeatlas-vscode-<version>.vsix
```

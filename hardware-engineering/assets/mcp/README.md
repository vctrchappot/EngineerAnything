# MCP configuration templates

Model Context Protocol (MCP) servers are **optional** accelerators. Native CLI and Python libraries (`build123d`, `kicad-cli`, `prusa-slicer`, `trimesh`) remain the deterministic verification baseline.

## Available templates

| Template | Target clients | Included servers |
| --- | --- | --- |
| [`mechanical-cad.mcp.json`](mechanical-cad.mcp.json) | Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`), Gemini CLI / Antigravity (`settings.json` `mcpServers` block) | `build123d-mcp`, `agentcad`, `freecad-mcp`, `blender-mcp` |
| [`electronics-pcb.mcp.json`](electronics-pcb.mcp.json) | Claude Code, Cursor, Gemini CLI / Antigravity | `kicad-mcp-pro`, `kicad-mcp-server`, `konnect` |
| [`claude-cursor-gemini.mcp.json`](claude-cursor-gemini.mcp.json) | Combined starter template for hybrid mechanical + electronic work | `build123d-mcp`, `kicad-mcp-pro` |
| [`codex.config.toml`](codex.config.toml) | OpenAI Codex (`~/.codex/config.toml` or `.codex/config.toml`) | `build123d_mcp`, `agentcad`, `kicad_mcp_pro` |

## Client placement

- **Claude Code:** Copy the chosen JSON file to `.mcp.json` at your project root (or merge into `~/.claude.json`).
- **Cursor:** Copy to `.cursor/mcp.json` (workspace) or `~/.cursor/mcp.json` (global).
- **Gemini CLI / Google Antigravity:** Merge the `mcpServers` object into `.gemini/settings.json` or `~/.gemini/settings.json`.
- **Codex:** Append the `[mcp_servers.*]` sections from [`codex.config.toml`](codex.config.toml) to `.codex/config.toml` or `~/.codex/config.toml`.
- **T3 Code:** Configure MCP servers through the active underlying provider configuration above.

## Security and verification rules

1. **Pin versions** before relying on any MCP server (replace bare package names with pinned `==version` specifiers once tested).
2. **Enable only what the project needs.** Do not enable CAD/Blender/KiCad bridges that execute arbitrary local Python unless you trust the workspace and isolate outputs.
3. **Never place API keys or credentials directly in committed config files.** Pass secrets via environment variables or the client's secret manager.
4. **Verify before trusting:** Confirm the MCP server completes `initialize`, returns `tools/list`, and passes a disposable fixture check. Always cross-check exported STEP/STL/Gerber/ERC/DRC artifacts with deterministic CLI validators.
5. **Status honesty:** All MCP server templates in this directory are **documented configurations, not pre-verified runtime integrations**. Verify on your local host before promotion.

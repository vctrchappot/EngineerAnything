# MCP configuration templates

Model Context Protocol (MCP) servers are **optional** accelerators for **EngineerAnything**. Native CLIs, compilers, solvers, and Python libraries (`build123d`, `trimesh`, `pygltflib`, `ezdxf`, `kicad-cli`, `prusa-slicer`, `clang`, `node`) remain the deterministic verification baseline.

## Available templates

| Template | Target clients | Included servers |
| --- | --- | --- |
| [`mechanical-cad.mcp.json`](mechanical-cad.mcp.json) | Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`), Gemini CLI / Antigravity (`settings.json`) | `build123d-mcp`, `agentcad`, `freecad-mcp`, `blender-mcp` |
| [`cgi-3d-vfx.mcp.json`](cgi-3d-vfx.mcp.json) | Claude Code, Cursor, Gemini CLI / Antigravity | `blender-mcp`, `build123d-mcp` |
| [`electronics-pcb.mcp.json`](electronics-pcb.mcp.json) | Claude Code, Cursor, Gemini CLI / Antigravity | `kicad-mcp-pro`, `kicad-mcp-server`, `konnect` |
| [`code-eda.mcp.json`](code-eda.mcp.json) | Claude Code, Cursor, Gemini CLI / Antigravity | `circuit-synth`, `kicad-mcp-pro`, `build123d-mcp` |
| [`embedded-hil.mcp.json`](embedded-hil.mcp.json) | Claude Code, Cursor, Gemini CLI / Antigravity | `embedded-debugger-mcp`, `flashprobe-mcp` (authorization-gated for hardware flashing) |
| [`claude-cursor-gemini.mcp.json`](claude-cursor-gemini.mcp.json) | Compact hybrid hardware starter | `build123d-mcp`, `kicad-mcp-pro` |
| [`full-stack-engineering.mcp.json`](full-stack-engineering.mcp.json) | Full interdisciplinary product engineering (CAD + 3D/CGI + PCB + Web UI) | `build123d-mcp`, `blender-mcp`, `kicad-mcp-pro`, `playwright` |
| [`codex.config.toml`](codex.config.toml) | OpenAI Codex (`~/.codex/config.toml` or `.codex/config.toml`) | `build123d_mcp`, `agentcad`, `blender_mcp`, `kicad_mcp_pro` |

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
4. **Verify before trusting:** Confirm the MCP server completes `initialize`, returns `tools/list`, and passes a disposable fixture check. Always cross-check exported artifacts (`STEP`, `GLB`, `DXF`, `Gerber`, `G-code`) with deterministic CLI validators.
5. **Status honesty:** All MCP server templates in this directory are **documented configurations, not pre-verified runtime integrations**. Verify on your local host before promotion.

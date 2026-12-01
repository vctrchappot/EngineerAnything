# Installation and Client Synchronization

This repository maintains **one canonical implementation** of the `hardware-engineering` master skill and its four companion domain skills. You do not need to install every CAD, slicer, or EDA tool up front — install only the native engines required by your active hardware project.

## 1. Clone the repository

```bash
git clone https://github.com/vctrchappot/engineeringskills.git
cd engineeringskills
```

## 2. Synchronize skills into your agent client

The bundled utility [`engineering.py`](../hardware-engineering/scripts/engineering.py) installs skills into any workspace using symlinks (default) or standalone copies. It runs in **dry-run mode by default** until `--apply` is passed.

### Client directory mapping

| Client flag | Workspace path | Supported environments |
| --- | --- | --- |
| `--client codex` | `<workspace>/.agents/skills/` | OpenAI Codex |
| `--client antigravity` | `<workspace>/.agents/skills/` | Google Antigravity |
| `--client t3-code` | `<workspace>/.agents/skills/` | T3 Code (via underlying providers) |
| `--client claude` | `<workspace>/.claude/skills/` | Claude Code |
| `--client cursor` | `<workspace>/.cursor/skills/` | Cursor |
| `--client gemini` | `<workspace>/.gemini/skills/` | Gemini CLI |
| `--client all` | All unique client directories above | Multi-agent workspaces |

### Common commands

```bash
# Preview installation of all 5 skills across all client directories (dry-run)
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client all --all-skills

# Apply symlink installation for a single client (e.g. Claude Code or Codex)
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client claude --all-skills --apply
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client codex --all-skills --apply

# Install only the master hardware-engineering skill
python3 hardware-engineering/scripts/engineering.py install /path/to/workspace --client compatible --apply

# Use copy mode when symlinks are not supported (e.g., restricted containers or Windows setups)
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client cursor --all-skills --mode copy --apply

# Audit existing installations and detect drifted copies
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client all --all-skills --check
```

## 3. Check host environment readiness

Run `doctor` to inspect Python, `uv`, `docker`, `git`, `cmake`, detected native tools, and domain readiness without making any changes:

```bash
python3 hardware-engineering/scripts/engineering.py doctor
python3 hardware-engineering/scripts/engineering.py discover --capability cad --probe
```

## 4. Install native engineering engines (as needed)

### Parametric CAD and mesh checks (Python)

Install pinned `build123d`, `trimesh`, and `matplotlib` in an isolated virtual environment:

```bash
uv venv /tmp/hardware-engineering-venv
uv pip install --python /tmp/hardware-engineering-venv/bin/python \
  build123d==0.13.0 trimesh==5.2.2 matplotlib==3.11.2
```

> Export `HARDWARE_CAD_PYTHON=/path/to/venv/bin/python` if you place the venv outside `/tmp/hardware-engineering-venv`.

### Offline KiCad + PrusaSlicer container (reproducible PCB & slicing)

Build the pinned Debian 13 container from [`hardware-engineering/benchmarks/Dockerfile`](../hardware-engineering/benchmarks/Dockerfile) (`KiCad 9.0.2` + `PrusaSlicer 2.9.2`):

```bash
docker build -t hardware-engineering-bench:debian13 hardware-engineering/benchmarks
```

Alternatively, install native host applications directly:
- **KiCad:** https://www.kicad.org/download/ (ensure `kicad-cli` is on `PATH` or installed in `/Applications/KiCad/`).
- **PrusaSlicer / OrcaSlicer:** Official releases from GitHub.
- **Embedded SDKs:** Install PlatformIO, ESP-IDF, Zephyr, or Pico SDK only for projects with firmware.

## 5. Optional MCP server templates

Starter MCP configurations are provided in [`hardware-engineering/assets/mcp/`](../hardware-engineering/assets/mcp/README.md):

- **Claude Code:** Copy a JSON template to `.mcp.json` at the project root.
- **Cursor:** Copy to `.cursor/mcp.json`.
- **Gemini CLI / Antigravity:** Merge `mcpServers` into `.gemini/settings.json`.
- **OpenAI Codex:** Merge blocks from [`codex.config.toml`](../hardware-engineering/assets/mcp/codex.config.toml) into `.codex/config.toml`.

Always pin MCP package versions and verify each server on disposable fixtures before trusting its outputs.

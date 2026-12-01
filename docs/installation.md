# Installation and Client Synchronization

This repository maintains **one canonical implementation** of **EngineerAnything** (`engineer-anything`) and its 10 modular companion skills. Install only the native engines required by your active engineering disciplines.

## 1. Clone the repository

```bash
git clone https://github.com/vctrchappot/engineeringskills.git
cd engineeringskills
```

## 2. Synchronize skills into your agent client

The bundled utility [`engineer.py`](../engineer-anything/scripts/engineer.py) installs skills into any workspace using symlinks (default) or standalone copies. It runs in **dry-run mode by default** until `--apply` is passed.

| Client flag | Workspace path | Supported environments |
| --- | --- | --- |
| `--client codex` | `<workspace>/.agents/skills/` | OpenAI Codex |
| `--client antigravity` | `<workspace>/.agents/skills/` | Google Antigravity |
| `--client t3-code` | `<workspace>/.agents/skills/` | T3 Code (via underlying providers) |
| `--client claude` | `<workspace>/.claude/skills/` | Claude Code |
| `--client cursor` | `<workspace>/.cursor/skills/` | Cursor |
| `--client gemini` | `<workspace>/.gemini/skills/` | Gemini CLI |
| `--client all` | All unique client directories above | Multi-agent workspaces |

```bash
# Preview installation of all 11 skills across all clients (dry-run)
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills

# Apply symlink installation for one client or all clients
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client claude --all-skills --apply
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills --apply

# Standalone copy mode + drift check
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client cursor --all-skills --mode copy --apply
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills --check
```

## 3. Check host environment readiness

```bash
python3 engineer-anything/scripts/engineer.py doctor
python3 engineer-anything/scripts/engineer.py discover --capability cad --probe
```

## 4. Optional native engineering engines

### Python CAD, CGI & CNC environment

```bash
uv venv /tmp/hardware-engineering-venv
uv pip install --python /tmp/hardware-engineering-venv/bin/python \
  build123d==0.13.0 trimesh==5.2.2 pygltflib==1.16.5 ezdxf==1.4.5 matplotlib==3.11.2 scipy
```

> Export `HARDWARE_CAD_PYTHON=/path/to/venv/bin/python` if your venv lives elsewhere.

### Offline KiCad + PrusaSlicer container

```bash
docker build -t hardware-engineering-bench:debian13 engineer-anything/benchmarks
```

### Optional MCP templates

Starter MCP configurations for mechanical CAD, CGI/3D VFX (Blender), electronics/PCB (KiCad), full-stack engineering, and Codex live in [`engineer-anything/assets/mcp/`](../engineer-anything/assets/mcp/README.md).

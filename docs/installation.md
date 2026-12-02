# Installation and Client Synchronization

This repository maintains **one canonical implementation** of **EngineerAnything** (`engineer-anything`) and its 10 modular companion skills. Install only the native engines required by your active engineering disciplines.

## 1. Clone the repository

```bash
git clone https://github.com/vctrchappot/EngineerAnything.git
cd EngineerAnything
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

`doctor` checks Python packages **inside the resolved CAD interpreter** (see below), not only in the
interpreter running `engineer.py`, and reports which one it used under `cad_python`.

> On Windows use `python` instead of `python3` if the `python3` alias is not installed.

```bash
```

## 4. Optional native engineering engines

### Python CAD, CGI, CNC & simulation environment

`build123d`/OCP has no wheels for Python ≥ 3.13, so the stack lives in its own **Python 3.12** venv.
`setup` creates it with [`uv`](https://docs.astral.sh/uv/) (fallback: `venv` + `pip` with an existing
Python 3.12) and installs the pinned [`requirements-cad.txt`](../engineer-anything/requirements-cad.txt)
(build123d, trimesh, shapely, networkx, gmsh Python API, SciPy, ...). It is a dry-run until `--apply`.

```bash
# Windows (PowerShell or cmd), macOS and Linux alike
python engineer-anything/scripts/engineer.py setup                 # show the plan
python engineer-anything/scripts/engineer.py setup --apply         # create ~/.engineer-anything/venv
python engineer-anything/scripts/engineer.py setup --profile sim --apply   # FEM/mesh subset only
python engineer-anything/scripts/engineer.py doctor                # now reports mechanical-cad / simulation ready
```

Every tool finds the interpreter through `resolve_cad_python()` in
[`scripts/cad_env.py`](../engineer-anything/scripts/cad_env.py), in this order:

1. `HARDWARE_CAD_PYTHON` (explicit path),
2. `~/.engineer-anything/venv` (`Scripts\python.exe` on Windows, `bin/python` elsewhere),
3. legacy `/tmp/hardware-engineering-venv`,
4. the running interpreter.

To use another location, pass `--venv DIR` to `setup` and persist the variable it prints
(`setx HARDWARE_CAD_PYTHON "..."` on Windows, `export HARDWARE_CAD_PYTHON=...` in your shell profile elsewhere).
Run CAD scripts with that interpreter, for example
`~/.engineer-anything/venv/bin/python engineer-anything/scripts/drawing.py ...`
(Windows: `%USERPROFILE%\.engineer-anything\venv\Scripts\python.exe ...`).

> Linux only: the OpenCASCADE and gmsh wheels need `libgl1 libglib2.0-0 libglu1-mesa libxcursor1 libxinerama1 libxft2`.
> gmsh is used through its Python API; a `gmsh` executable on `PATH` is only a fallback.

### Native desktop tools (Windows / macOS / Linux)

`engineer.py discover --capability slice` lists the install command for your package managers. Verified IDs:

| Tool | Windows (winget) | Windows (scoop, `extras` bucket) | macOS |
| --- | --- | --- | --- |
| PrusaSlicer | `winget install Prusa3D.PrusaSlicer` | `scoop install extras/prusaslicer` | `brew install --cask prusaslicer` |
| OrcaSlicer | `winget install SoftFever.OrcaSlicer` | `scoop install extras/orcaslicer` | `brew install --cask orcaslicer` |
| Blender | `winget install BlenderFoundation.Blender` | `scoop install extras/blender` | `brew install --cask blender` |
| KiCad | `winget install KiCad.KiCad` | `scoop install extras/kicad` | `brew install --cask kicad` |
| gmsh (CLI) | `winget install gmsh.gmsh` | – | `brew install gmsh` |

`discover`/`doctor` also look in the default install folders (`C:/Program Files/...`, `/Applications/...`), so a
slicer installed outside `PATH` is still found. gmsh is normally used through its Python API from `setup`.

### Offline KiCad + PrusaSlicer container

```bash
docker build -t hardware-engineering-bench:debian13 engineer-anything/benchmarks
```

### Optional MCP templates

Starter MCP configurations for mechanical CAD, CGI/3D VFX (Blender), electronics/PCB (KiCad), full-stack engineering, and Codex live in [`engineer-anything/assets/mcp/`](../engineer-anything/assets/mcp/README.md).

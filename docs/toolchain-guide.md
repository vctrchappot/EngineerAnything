# Toolchain and Capability Registry Guide

The canonical tool registry is stored in [`hardware-engineering/assets/tools.json`](../hardware-engineering/assets/tools.json). It enables capability-based discovery (`engineering.py discover`) so agents select the strongest verified tool available on the host without hard-coding fragile toolchains.

## Registry schema (`schema_version: 1`)

Each entry under `tools[]` records:

| Field | Purpose |
| --- | --- |
| `id` | Unique lowercase tool identifier (e.g. `build123d`, `kicad`, `prusaslicer`) |
| `capabilities` | List of capability tags (`cad`, `step`, `fdm`, `resin`, `pcb`, `erc`, `drc`, `spice`, `firmware`, `mcp`, `quote`, ...) |
| `source` / `docs` | Official upstream repository and documentation URLs (`null` if identity is unresolved) |
| `license` | Verified upstream license or commercial terms |
| `platforms` | Supported operating systems (`Linux`, `macOS`, `Windows`, `Web`) |
| `installation` | Recommended pinned installation method |
| `interfaces` | Automation surfaces (`Python`, `CLI`, `IPC`, `MCP`, `REST`, `GUI`, etc.) |
| `probe` | Safe read-only command list for `engineering.py discover --probe` (e.g. `["kicad-cli", "version"]`), or `null` |
| `distribution` | Optional Python distribution name checked via `importlib.metadata` |
| `paths` | Optional platform-specific fallback executable paths (e.g. macOS `.app` bundle binaries) |
| `verification` | Concrete disposable fixture test required to confirm functional health |
| `dependencies` / `limitations` | ABI, library, runtime, or workflow constraints |
| `fallback` | Ordered list of fallback tool IDs (validated by `test_skill_spec.py` to exist in `tools.json`) |
| `rank` | Preference order among tools sharing a capability |
| `source_status` | Strictly one of `"verified"`, `"documented; function untested"`, or `"unresolved identity"` |
| `validated` | Array of dated validation records (`version`, `environment`, `date`, `command`, `checks`) |

## Verified vs. documented discipline

The test suite (`test_skill_spec.py`) enforces honesty in the registry:

- A tool **cannot** have `source_status: "verified"` unless `validated` contains at least one complete record with `version`, `environment`, `date`, `command`, and `checks`.
- A tool with an empty `validated` list must remain `"documented; function untested"` (or `"unresolved identity"` when no unique upstream exists, as with `hardware-kit`).

## Promoting a tool to `verified`

To validate and promote an untested tool (for example, `freecad`, `orcaslicer`, `ngspice`, or `platformio`):

1. Install a pinned version locally or in a reproducible container.
2. Execute the tool's `verification` command against a disposable fixture and assert deterministic outputs (bounds, ERC/DRC, simulation value, or clean binary build).
3. Add a record to `validated` in `hardware-engineering/assets/tools.json`:
   ```json
   {
     "version": "X.Y.Z",
     "environment": "macOS arm64 / Docker debian:13-slim",
     "date": "YYYY-MM-DD",
     "command": "exact verification command",
     "checks": ["list of deterministic checks passed"]
   }
   ```
4. Set `"source_status": "verified"` and update [`hardware-engineering/references/toolchain.md`](../hardware-engineering/references/toolchain.md).
5. Run `python3 -m unittest discover -s hardware-engineering/tests -v` to confirm schema and link integrity.

## Current verified baseline

| Tool | Verified version | Environment | Verified capabilities |
| --- | --- | --- | --- |
| `build123d` | `0.13.0` | macOS arm64 Python venv | B-rep solid modeling, STEP round-trip, STL export, boolean collision checks, image overlay |
| `trimesh` | `5.2.2` | macOS arm64 Python venv | Watertightness, single-shell check, bounds, volume agreement |
| `kicad` | `9.0.2+dfsg-1` | Docker `debian:13-slim` | `pcbnew` authoring, `kicad-cli` ERC/DRC/XML netlist, Gerbers, drills, CPL, SVG, STEP |
| `prusaslicer` | `2.9.2+dfsg-1` | Docker `debian:13-slim` | Pinned FDM `--export-gcode` + SLA `--export-sla` `.sl1` generation |

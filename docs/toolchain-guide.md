# Toolchain and Capability Registry Guide

The canonical tool registry lives in [`engineer-anything/assets/tools.json`](../engineer-anything/assets/tools.json) and currently catalogs **74 tools** across all 10 engineering disciplines.

## Verified vs. documented discipline

`test_skill_spec.py` strictly enforces registry integrity:
- A tool may only be marked `"source_status": "verified"` when its `validated[]` array contains at least one complete dated record (`version`, `environment`, `date`, `command`, `checks`).
- Unverified tools remain `"documented; function untested"` (or `"unresolved identity"` for `hardware-kit`).

## Current runtime-verified baseline (8 tools)

| Tool | Verified version | Environment | Verified capabilities |
| --- | --- | --- | --- |
| `build123d` | `0.13.0` | macOS arm64 Python venv | B-rep solid modeling, STEP round-trip, STL export, boolean collision checks, image overlay |
| `trimesh` | `5.2.2` | macOS arm64 Python venv | Watertightness, single-shell check, bounds, volume agreement, CGI mesh authoring |
| `pygltflib` | `1.16.5` | macOS arm64 Python venv | Multi-node, multi-material glTF 2.0 binary (`.glb`) export with normals & UVs |
| `ezdxf` | `1.4.5` | macOS arm64 Python venv | R2010 `mm` DXF contour/hole generation and closed-contour structural audit |
| `kicad` | `9.0.2+dfsg-1` | Docker `debian:13-slim` | `pcbnew` authoring, `kicad-cli` ERC/DRC/XML netlist, Gerbers, drills, CPL, SVG, STEP |
| `prusaslicer` | `2.9.2+dfsg-1` | Docker `debian:13-slim` | Pinned FDM `--export-gcode` + SLA `--export-sla` `.sl1` generation |
| `clang` | `Apple clang 17.0.0` | macOS arm64 host | C11 `-Wall -Wextra -Werror` embedded PID build + native host unit test execution |
| `nodejs` | `v24.11.0` | macOS arm64 host | `node --test` JSON telemetry ICD, command clamping, E-stop & heartbeat timeout tests |

## Promoting a documented tool to `verified`

1. Install a pinned version locally or in a reproducible container.
2. Execute its `verification` command against a disposable fixture and assert deterministic engineering outputs.
3. Add a dated entry to `validated[]` in [`engineer-anything/assets/tools.json`](../engineer-anything/assets/tools.json), set `"source_status": "verified"`, and update [`engineer-anything/references/toolchain.md`](../engineer-anything/references/toolchain.md).
4. Run `python3 -m unittest discover -s engineer-anything/tests -v`.

# Toolchain, Resources and Producers Guide

**EngineerAnything** ships five machine-queryable JSON catalogs under `engineer-anything/assets/`:

- [`capabilities.json`](../engineer-anything/assets/capabilities.json) — **65 standardized engineering capabilities** across all 10 disciplines with I/O contracts, 22-gate evidence mappings, acyclic fallback DAGs, trust tiers, side-effect boundaries, provenance, and progressive-disclosure refs.
- [`tools.json`](../engineer-anything/assets/tools.json) — **113 tools**, CLIs, libraries, MCP servers, official download portals (`download_url`), package-manager install commands (`package_managers`), verification fixtures, and strict runtime verification status (**18 runtime-verified**).
- [`ecosystem_evaluations.json`](../engineer-anything/assets/ecosystem_evaluations.json) — **39 evaluated external projects** scored on 9 dimensions with license policies, security gates, and integration strategies.
- [`resources.json`](../engineer-anything/assets/resources.json) — **22 curated libraries & handbooks** (McMaster-Carr, MISUMI, GrabCAD, TraceParts, Noctua 3D, Raspberry Pi STEPs, Adafruit CAD Parts, Ruthex/CNC Kitchen, KiCad 3D Packages, SnapMagic, Ultra Librarian, `easyeda2kicad`, Octopart/Nexar, Poly Haven, ambientCG, Kenney, Quaternius, Khronos glTF, Hunyuan3D/TRELLIS, Parker O-Ring Handbook, ISO 2768, MatWeb).
- [`producers.json`](../engineer-anything/assets/producers.json) — **15 manufacturing producers & distributors** (JLCPCB, PCBWay, Eurocircuits, AISLER, OSH Park, SendCutSend, JLC3DP/JLCNC, Xometry, Fractory, Craftcloud, CNCmadness/Armattan Carbon Fiber, DigiKey, Mouser, LCSC, Accu) with accepted formats, regions, MOQs, capabilities, and API links.

Query them on demand via `engineer.py capabilities`, `engineer.py route`, `engineer.py discover`, `engineer.py resources`, and `engineer.py producers`.

## Verified vs. documented discipline

`test_skill_spec.py` strictly enforces registry integrity:
- A tool may only be marked `"source_status": "verified"` when its `validated[]` array contains at least one complete dated record (`version`, `environment`, `date`, `command`, `checks`).
- Unverified tools remain `"documented; function untested"` (or `"unresolved identity"` for `hardware-kit`).

## Current runtime-verified baseline (13 tools)

| Tool | Verified version | Environment | Verified capabilities |
| --- | --- | --- | --- |
| `build123d` | `0.13.0` | macOS arm64 Python venv | B-rep solid modeling, STEP round-trip, STL export, boolean collision checks, OCCT HLR ISO drawings |
| `trimesh` | `5.2.2` | macOS arm64 Python venv | Watertightness, single-shell check, bounds, volume agreement, CGI mesh authoring, FDM overhang critique |
| `pygltflib` | `1.16.5` | macOS arm64 Python venv | Multi-node, multi-material glTF 2.0 binary (`.glb`) export with normals & UVs |
| `ezdxf` | `1.4.5` | macOS arm64 Python venv | R2010 `mm` DXF contour/hole generation and closed-contour structural audit |
| `kicad` | `9.0.2+dfsg-1` | Docker `engineer-anything-studio:debian13` | `pcbnew` authoring, `kicad-cli` ERC/DRC/XML netlist, Gerbers, drills, CPL, SVG, STEP |
| `prusaslicer` | `2.9.2+dfsg-1` | Docker `engineer-anything-studio:debian13` | Pinned FDM `--export-gcode` + SLA `--export-sla` `.sl1` generation |
| `gmsh` | `4.13.1+ds1-6` | Docker `engineer-anything-studio:debian13` | Real 3D STEP tetrahedral meshing (`msh2`) with multi-density refinement |
| `scipy` | `Debian 13 python3-scipy` | Docker `engineer-anything-studio:debian13` | 3D C3D4 linear-elasticity FEM sparse solve, von-Mises stress & force equilibrium |
| `ngspice` | `44.2+ds-1` | Docker `engineer-anything-studio:debian13` | Real DC operating point, AC -3 dB cutoff & transient SPICE batch simulation |
| `blender` | `4.3.2+dfsg-2` | Docker `engineer-anything-studio:debian13` | Headless Cycles 3-point studio PBR/clay renders, bmesh topology/UV audit & GLB export |
| `clang` | `Apple clang 17.0.0` | macOS arm64 host | C11 `-Wall -Wextra -Werror` embedded PID build + native host unit test execution |
| `nodejs` | `v24.11.0` | macOS arm64 host | `node --test` JSON telemetry ICD, command clamping, E-stop & heartbeat timeout tests |
| `rust-cargo` | `cargo 1.91.1` | macOS arm64 host | Zero-dependency Rust actuator safety supervisor (`cargo test --offline`, clamp, E-stop, watchdog & NaN latches) |

## Promoting a documented tool to `verified`

1. Install a pinned version locally or in a reproducible container.
2. Execute its `verification` command against a disposable fixture and assert deterministic engineering outputs.
3. Add a dated entry to `validated[]` in [`engineer-anything/assets/tools.json`](../engineer-anything/assets/tools.json), set `"source_status": "verified"`, and update [`engineer-anything/references/toolchain.md`](../engineer-anything/references/toolchain.md).
4. Run `python3 -m unittest discover -s engineer-anything/tests -v`.

# Toolchain selection and capability registry

The machine-readable registry lives in [`assets/tools.json`](../assets/tools.json). Discover available local tools before starting implementation:

```bash
python3 scripts/engineering.py doctor
python3 scripts/engineering.py discover --capability cad --probe
```

## Selection hierarchy

1. **Deterministic native tools over text improvisation.** Use Python B-rep libraries (`build123d`, `CadQuery`) or native CAD (`FreeCAD`) for solids, native KiCad APIs/CLI or code-EDA compilers (`atopile`, `tscircuit`) for schematics/PCBs, and native slicers (`PrusaSlicer`, `OrcaSlicer`) for print outputs. Never hand-edit STL triangles, Gerber coordinates, or arbitrary PCB S-expressions when native generators exist.
2. **Verified over merely documented.** Prefer tools with recorded local functional validation over untested integrations. Run a disposable fixture test and record exact versions whenever a tool is newly used on a host.
3. **Minimal host footprint.** Install only what the active project requires. Containerize heavy desktop/EDA toolchains (see [`benchmarks/Dockerfile`](../benchmarks/Dockerfile)) when reproducible offline builds are needed.
4. **Preserve controlling source and pin versions.** Always version-control the editable source, library tables, slicer profiles (`.ini`/`.3mf`), and tool versions. Treat exported STEP, STL, Gerber, and G-code files as build outputs derived from the source.

## Verification status summary

Distinguish **verified capabilities** (executed end-to-end against disposable fixtures with deterministic checks) from **documented candidates** (official source and license checked, runtime not verified on this host) and **unresolved identities**.

| Domain | Verified in benchmark suite | Documented candidates (verify locally before use) |
| --- | --- | --- |
| Mechanical & parametric CAD | `build123d` (0.13.0), `trimesh` (5.2.2) | `FreeCAD`, `CadQuery`, `OpenSCAD`, `OpenCASCADE`, `Blender`, `Gmsh`, `CalculiX`, `build123d-mcp`, `freecad-mcp`, `agentcad`, `Zoo / Zookeeper`, `Img2CAD`, `blender-mcp` |
| Additive manufacturing | `PrusaSlicer` (2.9.2, FDM G-code + SLA `.sl1`) | `OrcaSlicer`, `Bambu Studio`, `UVtools`, `Lychee Slicer`, `CHITUBOX`, `Moonraker`, `OctoPrint`, `PrusaLink`, `Bambu printer integration` |
| Electronics & PCB | `KiCad` (9.0.2, `pcbnew` + `kicad-cli` ERC/DRC/netlist/Gerber/drill/CPL/STEP/SVG) | `kicad-mcp-pro`, `KiCAD-MCP-Server`, `Konnect-EDA`, `atopile`, `tscircuit`, `kicad-happy`, `KiBot`, `KiKit`, `ngspice`, `openEMS`, `Freerouting` |
| Embedded firmware | None in container benchmark (host `cmake` observed only) | `PlatformIO`, `ESP-IDF`, `Zephyr`, `Pico SDK`, `STM32Cube`, `Wokwi`, `Renode`, `probe-rs` |
| Manufacturing & sourcing | Offline landed-cost engine (`engineering.py cost`) | `JLCPCB`, `LCSC`, `DigiKey`, `Mouser`, `PCBWay`, `JLC3DP` |

> **Unresolved candidate:** `hardware-kit` (listed in the initial candidate registry) does not resolve to a single canonical EDA integration repository; use `kicad` + `kicad-happy` instead until a specific publisher and source are supplied.

## Recommended primary + fallback chains by capability

| Capability | Primary | Fallbacks | Deterministic check |
| --- | --- | --- | --- |
| `cad` / `step` | `build123d` | `freecad`, `cadquery`, `openscad` | Solid validity, STEP round-trip bounds & volume, `trimesh` watertightness |
| `image-cad` | Calibrated datum script + `build123d` | `img2cad` (VLM/flow-matching) + `build123d` | Edge projection overlay with px & mm residuals |
| `fdm` / `slice` | `prusaslicer` / `orcaslicer` | `bambu-studio` | `checks.py gcode-audit` (layers, Z max, extrusion, filament) |
| `resin` / `resin-check` | `prusaslicer` (`.sl1`) + `checks.py sla-audit` | `uvtools`, `lychee`, `chitubox` | Layer count, 0 unsupported islands, 0 sealed suction cavities |
| `pcb` / `schematic` / `erc` / `drc` | `kicad` (`kicad-cli` + IPC/Python) | `atopile`, `tscircuit`, `kicad-mcp-pro`, `kicad-mcp-server` | `kicad-cli` ERC/DRC `--exit-code-violations` + `checks.py kicad-audit` |
| `spice` / `em` | `ngspice` | `openems` (RF/SI) | Analytic hand calculation comparison & corner sweeps |
| `firmware` | `platformio` / `esp-idf` / `zephyr` | `pico-sdk`, `stm32cube` | Clean locked build + host unit tests + simulator (`renode`/`wokwi`) |

## MCP server boundaries

Starter MCP configurations are provided in [`assets/mcp/`](../assets/mcp/README.md). Treat every MCP server as an untrusted execution bridge until verified:

- Verify `initialize`, `tools/list`, and a disposable fixture export before connecting to real project files.
- Keep secrets in environment variables or client secret stores — never in `.mcp.json` or `config.toml`.
- Always cross-check MCP-generated CAD/PCB outputs with deterministic native CLI checks (`kicad-cli`, `trimesh`, `checks.py`).

# Toolchain Selection & Capability Registry

The machine-readable registry lives in [`assets/tools.json`](../assets/tools.json) (**77 tools** across all 10 engineering disciplines; **13 runtime-verified**). Discover available local tools before starting implementation:

```bash
python3 scripts/engineer.py doctor
python3 scripts/engineer.py discover --capability cad --probe
```

## Selection principles

1. **Deterministic native engines over ad-hoc text edits.** Use Python B-rep CAD (`build123d`, `CadQuery`) or `FreeCAD` for solids, `Blender`/`pygltflib`/`OpenUSD`/`trimesh` for CGI/3D assets, `ezdxf`/`FreeCAD CAM` for CNC/laser, `KiCad` CLI/IPC or code-EDA (`atopile`, `tscircuit`) for PCBs, `PrusaSlicer`/`OrcaSlicer` for slicing, `clang`/`PlatformIO`/`Zephyr` for firmware, `Node.js`/`FastAPI` for software interfaces, and `CalculiX`/`ngspice`/`SciPy`/`MuJoCo` for simulation.
2. **Verified vs. documented honesty.** Never confuse a documented integration with a verified runtime capability. Run a disposable fixture test and record exact versions, commands, and checks before marking a tool `"verified"`.
3. **Minimal host footprint.** Install only what the active disciplines require. Containerize heavy desktop/EDA tools (`benchmarks/Dockerfile`) when offline reproducibility matters.
4. **Pin versions & preserve controlling sources.** Version-control editable source scripts, library tables, lockfiles, and slicer profiles alongside exported deliverables.

## Verification status matrix

| Discipline | Verified in benchmark suite (13 tools) | Documented candidates (verify locally before use) |
| --- | --- | --- |
| Mechanical & Parametric CAD | `build123d` (0.13.0), `trimesh` (5.2.2) | `FreeCAD`, `CadQuery`, `OpenSCAD`, `OpenCASCADE`, `AgentCAD`, `Zoo / Zookeeper`, `Img2CAD`, `build123d-mcp`, `freecad-mcp` |
| CGI, 3D Assets & VFX | `Blender` (4.3.2 Cycles), `pygltflib` (1.16.5), `trimesh` (5.2.2) | `blender-mcp`, `OpenUSD`, `gltf-transform`, `Three.js`, `FFmpeg` |
| Additive Manufacturing | `PrusaSlicer` (2.9.2, FDM + SLA `.sl1`) | `OrcaSlicer`, `Bambu Studio`, `UVtools`, `Lychee Slicer`, `CHITUBOX`, `Moonraker`, `OctoPrint`, `PrusaLink` |
| Subtractive & CNC | `ezdxf` (1.4.5), `build123d` (0.13.0) | `FreeCAD CAM`, `SendCutSend`, `JLC3DP`, `PCBWay` |
| Electronics & PCB | `KiCad` (9.0.2, `pcbnew` + `kicad-cli`), `ngspice` (44.2) | `kicad-mcp-pro`, `KiCAD-MCP-Server`, `Konnect-EDA`, `atopile`, `tscircuit`, `kicad-happy`, `KiBot`, `KiKit`, `openEMS`, `Freerouting` |
| Embedded Firmware | `clang` (Apple clang 17.0.0 C11), `rust-cargo` (`cargo 1.91.1`) | `PlatformIO`, `ESP-IDF`, `Zephyr`, `Pico SDK`, `STM32Cube`, `Wokwi`, `Renode`, `probe-rs` |
| Software & Web Interfaces | `Node.js` (v24.11.0 `--test`) | `FastAPI`, `Three.js`, `Playwright` |
| Simulation & Robotics | `Gmsh` (4.13.1), `SciPy` (3D C3D4 FEM), `ngspice` (44.2), `checks.py` (`structural`, `thermal`, `control-sim`, `circuit`, `tolerance`) | `SymPy`, `CalculiX`, `Elmer FEM`, `OpenFOAM`, `OpenModelica`, `MuJoCo`, `PyBullet`, `ROS 2`, `Gazebo` |
| Sourcing & Fabrication | Offline MOQ cost engine (`engineer.py cost`) + `adapters/quote_parts.py` | `JLCPCB`, `LCSC`, `DigiKey`, `Mouser`, `PCBWay`, `JLC3DP`, `SendCutSend` |

> **Unresolved candidate:** `hardware-kit` does not resolve to a unique canonical EDA repository; use `kicad` + `kicad-happy` instead.

## Optional MCP templates

Starter MCP templates for Claude Code, Cursor, Gemini CLI, Antigravity, and Codex live in [`assets/mcp/`](../assets/mcp/README.md). Always pin versions, keep secrets in environment variables, and cross-check MCP outputs with deterministic CLI validators.

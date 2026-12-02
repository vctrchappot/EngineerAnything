<img src="assets/icon.svg" width="64" height="64" alt="EngineerAnything">

# EngineerAnything — Universal Modular Engineering Master Skill

A provider-independent, [Agent Skills](https://agentskills.io/)-compliant engineering system that equips AI coding agents with **structured workflows, reusable parametric and drawing modules, machine-queryable catalogs, MCP templates, and deterministic verification pipelines**. The current roadmap covers editable engineering sources, digital verification, manufacturing packages, and instructions for assembly and testing. Physical verification is deferred.

## Documentation

- **[Documentation Hub](docs/README.md)** — Full index of guides, sub-skills, references, and catalogs
- **[Installation & Client Sync](docs/installation.md)** — Setup for Claude Code, Codex, Antigravity, Cursor, Gemini CLI, T3 Code, CAD/CGI venv, Docker, and MCP templates
- **[System Architecture](docs/architecture.md)** — 1 master + 10 domain skills topology, ICDs (`interfaces.json`), 22 quality gates, visual self-critique loop, and safety boundaries
- **[Engineering Workflows](docs/workflows.md)** — End-to-end playbooks across CGI/3D (After Effects/Blender), CAD, rugged packaging, lofted ducts, FDM/SLA, CNC/laser/carbon, PCBs, firmware, control software, simulation, and robotics
- **[CLI & Utilities Reference](docs/cli-reference.md)** — Full reference for `engineer.py`, `checks.py` (9 auditors), `fea_check.py`, `spice_check.py`, `critique.py`, `pcb_review.py`, `eval_skills.py`, `cad_features.py`, `drawing.py`, `blender_studio.py`, `adapters/`, and `benchmarks/run.py`
- **[Toolchain, Resources & Producers Guide](docs/toolchain-guide.md)** — Machine-queryable catalogs (`tools.json` · 77 tools / 13 runtime-verified, `resources.json` · 22 libraries/handbooks, `producers.json` · 15 fabs/suppliers)
- **[Phase 3 Delivery Report & Roadmap](docs/roadmap-phase3.md)** — Delivered in `v3.0.0`: Studio Container (`Gmsh`/`SciPy`/`ngspice`/`Blender`/`KiCad`/`PrusaSlicer`), automated critique & contact sheets, 3 read-only adapters, Maker-Checker review, 14/14 benchmarks, and skill eval harness
- **[Changelog](CHANGELOG.md)** — Release history (`v1.0.0` → `v3.0.0`)
- **[Contributing](CONTRIBUTING.md)** — Extending skills, catalogs, benchmarks, and running tests

## Ecosystem & Architecture

### 1 Master Orchestrator + 10 Modular Domain Skills

| Skill | Role / Discipline | Entry point |
| --- | --- | --- |
| **`engineer-anything`** | **Universal Master Orchestrator** — multi-discipline decomposition, ICDs, ecosystem discovery (`tools`/`resources`/`producers`), 22 quality gates, visual critique, costing & SHA-256 releases | [`engineer-anything/SKILL.md`](engineer-anything/SKILL.md) |
| `parametric-cad` | Parametric B-rep CAD, mechanical assemblies, tolerance stack-ups, image-guided reverse engineering | [`parametric-cad/SKILL.md`](parametric-cad/SKILL.md) |
| `cgi-3d-assets` | 3D modeling & CGI/VFX assets (After Effects, Blender, Unreal, Unity, Three.js), UVs, PBR, `.glb`/`.obj`/`.usd` | [`cgi-3d-assets/SKILL.md`](cgi-3d-assets/SKILL.md) |
| `additive-manufacturing` | FDM & SLA/MSLA orientation, pinned slicer profiles, G-code & `.sl1` island/suction-cavity audits | [`additive-manufacturing/SKILL.md`](additive-manufacturing/SKILL.md) |
| `subtractive-manufacturing` | CNC milling/turning, laser/waterjet/carbon cutting, sheet metal, DXF/CAM & ISO drawings | [`subtractive-manufacturing/SKILL.md`](subtractive-manufacturing/SKILL.md) |
| `pcb-electronics` | Circuit sizing, KiCad/code-EDA schematics & PCB layout, ERC/DRC/netlist, Gerbers/drill/CPL/BOM/STEP | [`pcb-electronics/SKILL.md`](pcb-electronics/SKILL.md) |
| `embedded-firmware` | Pinned MCU firmware (C/C++/Rust, PlatformIO, ESP-IDF, Zephyr, Pico SDK), host unit tests, bring-up | [`embedded-firmware/SKILL.md`](embedded-firmware/SKILL.md) |
| `software-interfaces` | Control software, CLI/web dashboards, Serial/BLE/MQTT/WebSocket/REST device bridges, contract tests | [`software-interfaces/SKILL.md`](software-interfaces/SKILL.md) |
| `engineering-simulation` | Structural FEA, thermal networks, CFD, SPICE/EM, closed-loop PID/control simulation & analytic sanity checks | [`engineering-simulation/SKILL.md`](engineering-simulation/SKILL.md) |
| `robotics-mechatronics` | Actuators, transmissions, URDF/SDF/MJCF kinematics, ROS 2, motion control & E-stop safety | [`robotics-mechatronics/SKILL.md`](robotics-mechatronics/SKILL.md) |
| `systems-industrial-design` | Systems engineering, trade studies, ICDs, FMEA, compliance (CE/FCC/UL/RoHS), ergonomics & CMF | [`systems-industrial-design/SKILL.md`](systems-industrial-design/SKILL.md) |

### Curated Machine-Queryable Knowledge & Resource Catalogs

- **[`tools.json`](engineer-anything/assets/tools.json) (77 tools):** CLIs, CAD/CGI/EDA/Sim/Firmware apps, libraries, MCP servers, official download URLs, package-manager commands (`brew`/`apt`/`winget`/`uv`/`npm`), verification fixtures, and strict verified-vs-untested status (**13 runtime-verified:** `build123d`, `trimesh`, `pygltflib`, `ezdxf`, `kicad`, `prusaslicer`, `gmsh`, `scipy`, `ngspice`, `blender`, `clang`, `nodejs`, `rust-cargo`).
- **[`resources.json`](engineer-anything/assets/resources.json) (22 libraries & handbooks):** McMaster-Carr, MISUMI, GrabCAD, TraceParts, Noctua 3D STEPs, Raspberry Pi STEPs, Adafruit CAD Parts, Ruthex/CNC Kitchen heat-set specs, KiCad 3D Packages, SnapMagic, Ultra Librarian, `easyeda2kicad`, Octopart/Nexar, Poly Haven, ambientCG, Kenney, Quaternius, Khronos glTF, Hunyuan3D/TRELLIS, Parker O-Ring Handbook, ISO 2768, MatWeb.
- **[`producers.json`](engineer-anything/assets/producers.json) (15 producers & distributors):** JLCPCB, PCBWay, Eurocircuits, AISLER, OSH Park, SendCutSend, JLC3DP/JLCNC, Xometry, Fractory, Craftcloud, CNCmadness/Armattan Carbon Fiber, DigiKey, Mouser, LCSC, Accu.
- **[`assets/circuits/`](engineer-anything/assets/circuits/README.md):** Verified reusable reference circuit blocks (1 kHz RC anti-aliasing filter verified in `ngspice`, USB-C 5V+ESD, 3.3V LDO, 1S LiPo charger/protection).

### Reusable Precision Modules (`engineer-anything/scripts/`)

- **`engineer.py`** — `doctor`, `discover`, `resources`, `producers`, `sync`/`install`, `init`, `validate` (22 gates), `cost` (MOQ/pack rounding), `manifest`, `verify`
- **`checks.py`** — 9 stdlib auditors: `tolerance`, `structural`, `thermal`, `control-sim`, `circuit`, `kicad-audit`, `gcode-audit`, `sla-audit`, `asset-audit` (`.glb`/`.obj`)
- **`fea_check.py`** — Real 3D linear-elasticity FEM (`Gmsh` STEP tetrahedral meshing + `SciPy` sparse solve + reaction equilibrium + mesh convergence)
- **`spice_check.py`** — Real `ngspice` DC/AC/transient batch simulator & assertion verifier
- **`critique.py`** — Automated FDM/CGI mesh DFM critic, 2×2 multi-view `contact-sheet` generator & adversarial [Maker-Checker](engineer-anything/references/maker-checker.md) JSON review-contract validator
- **`pcb_review.py`** — Pure-stdlib `.kicad_pcb` DFM auditor (trace width, drill/annular ring, copper-to-edge clearance, silkscreen-over-pad)
- **`eval_skills.py`** — Cross-client token-budget (~903 discovery tokens across 11 skills) & bilingual EN/DE prompt-routing evaluator
- **`cad_features.py`** — Reusable `build123d` feature primitives (Ruthex M2–M5 heat-set bosses, Parker ORD-5700 O-ring glands, swelled LiPo keepouts, USB-C/SMA cutouts, Noctua flanges, S-curve lofted ducts)
- **`drawing.py`** — True OCCT Hidden-Line-Removal (`HLR`) **ISO 2D multi-view technical SVG drawing generator** (ISO 5455 scales, first/third-angle, hatched sections, centerlines, hole callouts)
- **`dxf_audit.py`** — CNC/laser/waterjet DXF DFM auditor (closed contours, nesting, internal corners vs. cutter radius, hole limits, duplicates, units)
- **`blender_studio.py`** — Headless Blender 4.3 `bpy` Cycles 3-point studio render (`pbr` / `clay` / `clay-wireframe`), bmesh topology audit & `.glb`/`.usdc` export
- **`adapters/`** — 3 strictly read-only ecosystem adapters: `fetch_pbr.py` (Poly Haven CC0 API + SHA-256), `fetch_eda_part.py` (`easyeda2kicad` + `.kicad_mod` audit), `quote_parts.py` (BOM lifecycle/stock risk normalizer → `engineer.py cost`). Also `printer_link.py`, a gated OctoPrint / Moonraker / PrusaLink client: read-only by default; writes need `--authorize`, a G-code preflight, a ready printer and an audit log. Verified against real OctoPrint 2.0.2 (Virtual Printer) and Moonraker v0.9.3.

## Quickstart

```bash
git clone https://github.com/vctrchappot/EngineerAnything.git
cd EngineerAnything

# Sync all 11 skills into your agent workspace (Codex, Claude Code, Cursor, Gemini CLI, Antigravity, T3 Code)
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills --apply

# Query tools, download links, COTS STEP/EDA/CGI libraries, and manufacturing producers
python3 engineer-anything/scripts/engineer.py doctor
python3 engineer-anything/scripts/engineer.py resources --category cots-cad
python3 engineer-anything/scripts/engineer.py producers --process pcb --region EU

# Create the pinned Python 3.12 CAD/simulation venv (~/.engineer-anything/venv; dry-run without --apply)
python3 engineer-anything/scripts/engineer.py setup --apply
CAD_PY=~/.engineer-anything/venv/bin/python   # Windows: %USERPROFILE%\.engineer-anything\venv\Scripts\python.exe

# Generate an ISO 2D multi-view vector SVG drawing from any STEP model
$CAD_PY engineer-anything/scripts/drawing.py part.step drawing.svg --title "Bracket" --section Y=0

# Audit a CNC/laser DXF before upload (exit 2 = blocking defect)
$CAD_PY engineer-anything/scripts/dxf_audit.py part.dxf --process cnc --thickness 6 --min-tool-radius 3

# Run all 15 end-to-end benchmarks, the 58-test suite, and skill routing evals
python3 engineer-anything/benchmarks/run.py --output /tmp/ea-benchmarks-out
python3 -m unittest discover -s engineer-anything/tests -v
python3 engineer-anything/scripts/eval_skills.py
```

## Verified end-to-end benchmarks (15 / 15 passing · 58 / 58 tests OK)

See [`engineer-anything/benchmarks/README.md`](engineer-anything/benchmarks/README.md):

1. `fdm-bracket` · 2. `sla-relief` · 3. `image-plate` · 4. `pcb-divider` · 5. `hybrid-enclosure` · 6. `cgi-fighter-jet` (After Effects `.glb`/`.obj`) · 7. `cnc-mounting-plate` (`DXF` + `STEP` + structural SF) · 8. `embedded-control-system` (C11 `clang` + Node.js ICD + thermal/PID sim) · 9. `rugged-lora-enclosure` (heat-set inserts, Parker O-ring groove, swelled LiPo keepout, SMA/USB-C + ISO 2D SVG drawing) · 10. `aerodynamic-fan-duct` (120 mm Noctua flange → offset 70 mm S-curve lofted duct + ISO 2D SVG drawing) · 11. **`fea-3d-bracket`** (real 3D `Gmsh 4.13` + `SciPy` FEM with 2× mesh convergence + ISO drawing + Maker-Checker approval) · 12. **`studio-spice-blender`** (real `ngspice 44.2` DC/AC/transient filter verification + real headless `Blender 4.3.2` Cycles PBR studio render & topology audit) · 13. **`carbon-drone-chassis`** (135 mm 3K carbon multi-plate FPV quadcopter frame + TPU camera canopy + COTS prop/motor/FC keepouts + DXF + ISO SVG + FDM critique) · 14. **`rust-safety-actuator`** (zero-dependency Rust actuator safety supervisor via `cargo test --offline` + `quote_parts.py` BOM lifecycle/landed-cost audit) · 15. **`mcu-env-node`** (STM32F411 + SHT45 monitor: JSON design → KiCad schematic → Freerouting-routed board with DRC 0/0/0 parity → Gerber/drill/CPL/BOM/STEP; bare-metal firmware with sanitizer host tests + 5/5 Renode HIL scenarios; slot-isolated PETG enclosure from the board; identical editable layout and firmware binary across clean rebuilds, with copper-fill equivalence checked geometrically)

## Safety & authorization boundaries

- Never fabricate dimensions, specs, simulation data, stock, vendor quotes, or bench measurements.
- Explicit user authorization is required before purchases, fabrication orders, private design uploads, machine/printer operation, or hardware flashing.

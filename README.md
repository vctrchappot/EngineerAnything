<img src="assets/icon.svg" width="64" height="64" alt="EngineerAnything">

# EngineerAnything — Universal Modular Engineering Master Skill

A provider-independent, [Agent Skills](https://agentskills.io/)-compliant engineering system that equips AI coding agents with **structured workflows, reusable parametric and drawing modules, machine-queryable catalogs, MCP templates, and deterministic verification pipelines**. The current roadmap covers editable engineering sources, digital verification, manufacturing packages, and instructions for assembly and testing. Physical verification is deferred.

## Documentation

- **[Documentation Hub](docs/README.md)** — Full index of guides, sub-skills, references, and catalogs
- **[Installation & Client Sync](docs/installation.md)** — Setup for Claude Code, Codex, Antigravity, Cursor, Gemini CLI, T3 Code, CAD/CGI venv, Docker, and MCP templates
- **[System Architecture](docs/architecture.md)** — 1 master + 10 domain skills topology, ICDs (`interfaces.json`), 22 quality gates, visual self-critique loop, and safety boundaries
- **[Engineering Workflows](docs/workflows.md)** — End-to-end playbooks across CGI/3D (After Effects/Blender), CAD, rugged packaging, lofted ducts, FDM/SLA, CNC/laser/carbon, PCBs, firmware, control software, simulation, and robotics
- **[CLI & Utilities Reference](docs/cli-reference.md)** — Full reference for `engineer.py` (`capabilities`, `route`, `compose`, `optimize`), `capability_runtime.py`, `compose_runtime.py`, `mdo_optimizer.py`, `scripts/domains/` (power/battery, thermo-fluids, optics, metrology/SPC/ISO 286, RTL/HDL), `icd_check.py`, `eda/sch_audit.py`, `pcb_review.py` v2, `checks.py`, `fea_check.py`, `spice_check.py`, `critique.py`, `eval_skills.py`, `eval_ecosystem.py`, `eval_v5_independent.py`, `ecosystem_pipeline.py`, `adapters/`, and `benchmarks/run.py`
- **[Toolchain, Resources & Producers Guide](docs/toolchain-guide.md)** — Machine-queryable catalogs (`capabilities.json` · 65 standardized capabilities, `tools.json` · 113 tools / 18 runtime-verified, `resources.json` · 22 libraries/handbooks, `producers.json` · 15 fabs/suppliers, `ecosystem_evaluations.json` · 39 evaluated projects)
- **[v5 Engineering Depth & Ecosystem Absorption Report](docs/v5-absorption-report.md)** — Underserved-discipline absorption, cross-discipline composition & selective revalidation, MDO Pareto optimization, held-out independent benchmarks, and failed-experiment transparency
- **[v4 Ecosystem Expansion & Architecture Report](docs/ecosystem-report.md)** — Universal capability runtime, v3→v4 routing/token/defect benchmarks, license boundaries, and open gaps
- **[Phase 3 Delivery Report & Roadmap](docs/roadmap-phase3.md)** — Studio Container (`Gmsh`/`SciPy`/`ngspice`/`Blender`/`KiCad`/`PrusaSlicer`), automated critique & contact sheets, adapters, Maker-Checker review, 15 end-to-end benchmarks, and skill eval harness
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

### Curated Machine-Queryable Capability & Knowledge Catalogs

- **[`capabilities.json`](engineer-anything/assets/capabilities.json) (65 capabilities):** Unified machine-queryable Capability Registry mapping all 10 engineering disciplines (including power/battery, thermo-fluids, optics, metrology/SPC/ISO 286/GD&T, RTL/HDL, MDO, and cross-discipline composition) to standardized I/O contracts, 22-gate evidence links, acyclic fallback DAGs, trust tiers, side-effect levels, authorization flags, provenance, and progressive-disclosure references.
- **[`tools.json`](engineer-anything/assets/tools.json) (113 tools):** CLIs, CAD/CGI/EDA/Sim/Firmware/HIL/Optics/Power/Thermo/MDO/Metrology/Silicon apps, libraries, MCP servers, official download URLs, package-manager commands, verification fixtures, and strict verified-vs-untested status (**18 runtime-verified**).
- **[`ecosystem_evaluations.json`](engineer-anything/assets/ecosystem_evaluations.json) (39 evaluated projects):** Reusable competitive evaluation ledger with 9-dimension rubric scores, license policies, security gates, and integration strategies so future agents never duplicate research.
- **[`assets/compositions/`](engineer-anything/assets/compositions/electric_actuator_drive.json) (3 product compositions):** Reusable cross-disciplinary constraint graphs (`electric_actuator_drive.json`, `smart_vision_camera.json`, `autonomous_sensor_node.json`) supporting change-impact propagation and selective revalidation.
- **[`resources.json`](engineer-anything/assets/resources.json) (22 libraries & handbooks):** McMaster-Carr, MISUMI, GrabCAD, TraceParts, Noctua 3D STEPs, Raspberry Pi STEPs, Adafruit CAD Parts, Ruthex/CNC Kitchen heat-set specs, KiCad 3D Packages, SnapMagic, Ultra Librarian, `easyeda2kicad`, Octopart/Nexar, Poly Haven, ambientCG, Kenney, Quaternius, Khronos glTF, Hunyuan3D/TRELLIS, Parker O-Ring Handbook, ISO 2768, MatWeb.
- **[`producers.json`](engineer-anything/assets/producers.json) (15 producers & distributors):** JLCPCB, PCBWay, Eurocircuits, AISLER, OSH Park, SendCutSend, JLC3DP/JLCNC, Xometry, Fractory, Craftcloud, CNCmadness/Armattan Carbon Fiber, DigiKey, Mouser, LCSC, Accu.
- **[`assets/circuits/`](engineer-anything/assets/circuits/README.md):** Verified reusable reference circuit blocks (1 kHz RC anti-aliasing filter verified in `ngspice`, USB-C 5V+ESD, 3.3V LDO, 1S LiPo charger/protection).

### Reusable Precision Modules (`engineer-anything/scripts/`)

- **`engineer.py`** — `doctor` (host + CAD venv aware), `discover`, `capabilities`, `route`, `resources`, `producers`, `sync`/`install`, `init`, `validate` (22 gates), `cost` (MOQ/pack rounding), `manifest`, `verify`
- **`capability_runtime.py`** — Capability Registry validator, bilingual context-aware router (100% precision/recall/F1 across 26 EN/DE prompts, ~71.5% token savings), host-aware fallback DAG resolver, and `adapter-result-v1` contract
- **`icd_check.py`** — Cross-disciplinary `interfaces.json` contract validator (coordinate frames, 3D AABB keepout collisions, voltage-domain mismatches, I2C 7-bit address collisions, MCU pin-mux conflicts, watchdog/heartbeat ratios, design/layout parity, anti-placeholder gates)
- **`eda/sch_audit.py`** — Pure-stdlib semantic `.kicad_sch` (S-expression) & `design.json` analyzer (power rails, adjustable regulator feedback dividers, USB-C 5.1k CC pull-downs, I2C pull-ups, IC decoupling, RC filters, crystal load caps, BOM/MPN hygiene)
- **`pcb_review.py`** — Pure-stdlib multi-regime (`standard`, `high-current`, `high-speed`, `rf-lowpower`) & fab-profile (`jlcpcb-2l`, `jlcpcb-4l`, `pcbway-std`, `eurocircuits-std`, `oshpark-2l`) `.kicad_pcb` DFM auditor (trace width, annular ring, copper-to-edge clearance, IPC-2221 ampacity, ground plane/layer stack checks)
- **`ecosystem_pipeline.py`** — Continuous ecosystem expansion CLI (`audit`, `check-candidate`, `scan-untrusted` prompt-injection/secret/license scanner, `score`)
- **`checks.py`** — 9 stdlib auditors: `tolerance`, `structural`, `thermal`, `control-sim`, `circuit`, `kicad-audit`, `gcode-audit`, `sla-audit`, `asset-audit` (`.glb`/`.obj`)
- **`fea_check.py`** — Real 3D linear-elasticity FEM (`Gmsh` STEP tetrahedral meshing + `SciPy` sparse solve + reaction equilibrium + mesh convergence)
- **`spice_check.py`** — Real `ngspice` DC/AC/transient batch simulator & assertion verifier
- **`critique.py`** — Automated FDM/CGI mesh DFM critic, 2×2 multi-view `contact-sheet` generator & adversarial [Maker-Checker](engineer-anything/references/maker-checker.md) JSON review-contract validator
- **`eval_skills.py` & `eval_ecosystem.py`** — Cross-client token-budget (~903 discovery tokens across 11 skills), bilingual routing comparison (v3 vs v4), progressive-disclosure token savings, 14-case fault-injection defect-detection suite, and reproducibility benchmarks
- **`cad_features.py`**, **`drawing.py`**, **`dxf_audit.py`**, **`blender_studio.py`** — Reusable `build123d` packaging DFM primitives, OCCT HLR ISO 2D SVG drawings, CNC/laser DXF DFM auditing, and headless Blender Cycles rendering
- **`adapters/`** — `fetch_pbr.py` (Poly Haven CC0 + SHA-256), `fetch_eda_part.py` (`easyeda2kicad` + `.kicad_mod` audit), `quote_parts.py` (BOM lifecycle/stock risk normalizer), `printer_link.py` (gated OctoPrint/Moonraker/PrusaLink client), and `hil_link.py` (policy-gated Embedded HIL/simulator/logic-capture verifier requiring `--authorize` + preflight + JSONL audit log for physical flash/reset/erase)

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

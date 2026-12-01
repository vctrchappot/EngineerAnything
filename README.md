<img src="assets/icon.svg" width="64" height="64" alt="EngineerAnything">

# EngineerAnything — Universal Modular Engineering Master Skill

A provider-independent, [Agent Skills](https://agentskills.io/)-compliant, active engineering system that enables AI coding agents to autonomously conceive, design, simulate, validate, revise, and manufacture almost any **technical, digital, or physical project** — from 3D CGI/VFX assets (e.g., stealth fighter jets for After Effects) to parametric CAD, FDM/SLA 3D printing, CNC/laser fabrication, electronics & PCBs, embedded firmware, control software & web dashboards, robotics/mechatronics, and complete interdisciplinary products.

## Documentation

- **[Documentation Hub](docs/README.md)** — Full index of guides, sub-skills, and domain references
- **[Installation & Client Sync](docs/installation.md)** — Setup for Claude Code, Codex, Antigravity, Cursor, Gemini CLI, T3 Code, Python CAD/CGI venv, Docker, and MCP templates
- **[System Architecture](docs/architecture.md)** — Master + 10-skill topology, multi-discipline decomposition, Interface Control Documents (ICDs), 22 quality gates, release states, and safety boundaries
- **[Engineering Workflows](docs/workflows.md)** — End-to-end playbooks across CGI/3D, CAD, FDM/SLA, CNC/laser, PCBs, firmware, control software, simulation, robotics, and hybrid products
- **[CLI & Utilities Reference](docs/cli-reference.md)** — Commands, schemas, and exit codes for `engineer.py`, `checks.py` (9 auditors), and `benchmarks/run.py`
- **[Toolchain & Registry Guide](docs/toolchain-guide.md)** — 74-tool capability registry (`tools.json`) and promoting integrations from documented to verified
- **[Contributing](CONTRIBUTING.md)** — Extending skills, tools, benchmarks, and running tests

## Architecture — 1 Master Skill + 10 Modular Domain Skills

One canonical, tool-agnostic implementation with progressive disclosure:

| Skill | Role / Discipline | Entry point |
| --- | --- | --- |
| **`engineer-anything`** | **Universal Master Orchestrator** — decomposes any project into active disciplines, manages ICDs, toolchain discovery, costing, 22 quality gates, reproducibility, and SHA-256 releases | [`engineer-anything/SKILL.md`](engineer-anything/SKILL.md) |
| `parametric-cad` | Parametric B-rep CAD, mechanical assemblies, tolerance stack-ups, image-guided reverse engineering | [`parametric-cad/SKILL.md`](parametric-cad/SKILL.md) |
| `cgi-3d-assets` | High-craft 3D models & CGI/VFX assets (After Effects, Blender, Unreal, Unity, Three.js), UVs, PBR, `.glb`/`.obj`/`.usd` | [`cgi-3d-assets/SKILL.md`](cgi-3d-assets/SKILL.md) |
| `additive-manufacturing` | FDM & SLA/MSLA orientation, pinned slicer profiles, G-code & `.sl1` island/suction-cavity audits | [`additive-manufacturing/SKILL.md`](additive-manufacturing/SKILL.md) |
| `subtractive-manufacturing` | CNC milling/turning, laser/waterjet cutting, sheet metal, DXF/CAM, GD&T drawings | [`subtractive-manufacturing/SKILL.md`](subtractive-manufacturing/SKILL.md) |
| `pcb-electronics` | Circuit sizing, KiCad/code-EDA schematics & PCB layout, ERC/DRC/netlist, Gerbers/drill/CPL/BOM/STEP | [`pcb-electronics/SKILL.md`](pcb-electronics/SKILL.md) |
| `embedded-firmware` | Pinned MCU firmware (C/C++/Rust, PlatformIO, ESP-IDF, Zephyr, Pico SDK), host unit tests, simulation, bring-up | [`embedded-firmware/SKILL.md`](embedded-firmware/SKILL.md) |
| `software-interfaces` | Control software, CLI/desktop/web dashboards, Serial/BLE/MQTT/WebSocket/REST device bridges, contract tests | [`software-interfaces/SKILL.md`](software-interfaces/SKILL.md) |
| `engineering-simulation` | Structural FEA, thermal networks, CFD, SPICE/EM, closed-loop PID/control simulation & analytic sanity checks | [`engineering-simulation/SKILL.md`](engineering-simulation/SKILL.md) |
| `robotics-mechatronics` | Actuators, transmissions, kinematics/URDF/MJCF, ROS 2, motion control, E-stop & safety envelopes | [`robotics-mechatronics/SKILL.md`](robotics-mechatronics/SKILL.md) |
| `systems-industrial-design` | Systems engineering, trade studies, ICD management, FMEA, regulatory scope (CE/FCC/UL/RoHS), ergonomics & CMF | [`systems-industrial-design/SKILL.md`](systems-industrial-design/SKILL.md) |

## Quick installation

Supports **Claude Code**, **OpenAI Codex**, **Google Antigravity**, **Cursor**, **Gemini CLI**, and **T3 Code** (via its underlying providers).

```bash
git clone https://github.com/vctrchappot/engineeringskills.git
cd engineeringskills

# Preview synchronization of all 11 skills across all supported clients (dry-run by default)
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills

# Apply symlink installation (choose codex, claude, cursor, gemini, antigravity, t3-code, or all)
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills --apply

# Verify installation and detect drifted copies
python3 engineer-anything/scripts/engineer.py sync /path/to/workspace --client all --all-skills --check
```

## Quickstart CLI

```bash
# 1. Inspect host capabilities across all disciplines
python3 engineer-anything/scripts/engineer.py doctor
python3 engineer-anything/scripts/engineer.py discover --capability gltf --probe

# 2. Scaffold any single- or multi-discipline project
python3 engineer-anything/scripts/engineer.py init ./fighter-jet --disciplines cgi-3d-assets --digital-only
python3 engineer-anything/scripts/engineer.py init ./smart-device --domain full-product

# 3. Run pure-stdlib deterministic engineering auditors
python3 engineer-anything/scripts/checks.py asset-audit ./fighter-jet/exports/fighter-jet.glb --max-triangles 25000
python3 engineer-anything/scripts/checks.py structural ./bracket/reports/structural-spec.json
python3 engineer-anything/scripts/checks.py thermal ./ctrl/reports/thermal-spec.json
python3 engineer-anything/scripts/checks.py control-sim ./ctrl/reports/control-sim-spec.json
python3 engineer-anything/scripts/checks.py tolerance ./device/reports/tolerance-spec.json
python3 engineer-anything/scripts/checks.py circuit ./pcb/reports/circuit-spec.json
python3 engineer-anything/scripts/checks.py kicad-audit --erc erc.json --drc drc.json --netlist net.xml
python3 engineer-anything/scripts/checks.py gcode-audit ./part.gcode
python3 engineer-anything/scripts/checks.py sla-audit ./part.sl1

# 4. Compute landed MOQ costs, validate all 22 gates, and seal SHA-256 release manifests
python3 engineer-anything/scripts/engineer.py cost ./device/cost.json
python3 engineer-anything/scripts/engineer.py validate ./device
python3 engineer-anything/scripts/engineer.py manifest ./device --output ./device/manifest.json
python3 engineer-anything/scripts/engineer.py verify ./device ./device/manifest.json
```

## Verified end-to-end benchmarks (8 / 8 passing)

All 8 reference projects live in [`engineer-anything/benchmarks/`](engineer-anything/benchmarks/README.md):

1. **`fdm-bracket`** — Parametric PETG cable spacer (`build123d` + `trimesh` + `PrusaSlicer` `.gcode` + `gcode-audit`)
2. **`sla-relief`** — Stepped solid resin relief key (`build123d` + `PrusaSlicer` `.sl1` + `sla-audit` verifying 0 islands & 0 suction cavities)
3. **`image-plate`** — Calibrated orthographic image-to-CAD reconstruction (`0.0 px` max overlay residual)
4. **`pcb-divider`** — 10k/10k 2-layer PCB (`KiCad` `pcbnew` + `kicad-cli` 0 ERC/0 DRC/9 Gerbers + `checks.py circuit`)
5. **`hybrid-enclosure`** — Parametric PETG enclosure around actual KiCad `divider.step` (`0.0 mm³` collisions + `checks.py tolerance`)
6. **`cgi-fighter-jet`** — 5th-gen stealth fighter jet for After Effects (`pygltflib` `.glb` + `.obj`/`.mtl`, 15 nodes, 5 PBR materials, UVs/normals + `checks.py asset-audit`)
7. **`cnc-mounting-plate`** — 6061-T6 aluminum bracket (`ezdxf` R2010 `mm` DXF + `STEP` + `checks.py structural` `SF = 4.42`)
8. **`embedded-control-system`** — C11 PID thermal controller (`clang -Werror`, 3/3 native host tests) + Node.js JSON telemetry ICD contract tests + `checks.py control-sim` & `thermal`

```bash
# Run all 8 benchmarks (including clean-rebuild reproducibility)
python3 engineer-anything/benchmarks/run.py --output /tmp/ea-benchmarks-out

# Run the full automated unittest suite
python3 -m unittest discover -s engineer-anything/tests -v
```

## Safety and authorization boundaries

- Never fabricate dimensions, component specs, simulation results, stock, vendor quotes, or physical test observations.
- Passing ERC, DRC, or a visual render does not prove physical functionality.
- Explicit user authorization is required before purchases, fabrication orders, private design uploads, machine/printer operation, or hardware flashing.

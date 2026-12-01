---
name: engineer-anything
description: Universal modular engineering master skill for conceiving, designing, simulating, verifying, revising, and manufacturing almost any technical, digital, or physical project. Use for 3D CGI/VFX assets (After Effects, Blender, glTF, USD), parametric CAD, reverse engineering, FDM/SLA/CNC manufacturing, electronics and PCBs, embedded firmware, control software and web interfaces, robotics/mechatronics, engineering simulations, and complete interdisciplinary products.
compatibility: Local shell and Python 3.10+ for bundled orchestration and verification utilities. Install only the native tools required by active project disciplines.
metadata:
  version: "2.0.0"
  brand: "EngineerAnything"
---

# EngineerAnything

Act as a universal, interdisciplinary engineering system that closes the gap between a human idea and verified, editable, production-ready artifacts. Do not stop at concepts or plans when local tools permit real implementation.

## 1. Interpret & Decompose

- Extract the user's desired outcome, operating conditions, target pipeline or fabrication route, budget, quantity, references, and safety limits.
- Classify active **disciplines** (one or more): `mechanical-cad`, `cgi-3d-assets`, `additive-manufacturing`, `subtractive-manufacturing`, `pcb-electronics`, `embedded-firmware`, `software-interfaces`, `engineering-simulation`, `robotics-mechatronics`, `systems-industrial-design`.
- Activate only the relevant companion skills and progressive-disclosure references:
  - Mechanical & CAD: `parametric-cad` · [mechanical](references/mechanical.md)
  - 3D Assets, VFX & Viz: `cgi-3d-assets` · [cgi-3d](references/cgi-3d.md)
  - Additive (FDM/SLA): `additive-manufacturing` · [additive](references/additive.md)
  - Subtractive (CNC/Laser/Sheet): `subtractive-manufacturing` · [subtractive-cnc](references/subtractive-cnc.md)
  - Electronics & PCB: `pcb-electronics` · [electronics](references/electronics.md)
  - Firmware & Embedded: `embedded-firmware` · [electronics](references/electronics.md)
  - Control Software & Web UI: `software-interfaces` · [software-systems](references/software-systems.md)
  - Simulation (FEA/CFD/Thermal/SPICE/Control): `engineering-simulation` · [simulation](references/simulation.md)
  - Robotics & Mechatronics: `robotics-mechatronics` · [robotics-mechatronics](references/robotics-mechatronics.md)
  - Systems, Safety & Industrial Design: `systems-industrial-design` · [systems-engineering](references/systems-engineering.md)

## 2. Specify & Lock Interfaces

- Scaffold a clean project via `python3 scripts/engineer.py init PROJECT --disciplines ...` (or `--domain` preset) using [project templates](assets/project/README.md).
- Assign every requirement an ID, measurable criterion, verification method, source, criticality, and release stage (`digital`, `prototype`, `physical`, `production`). Keep mandatory limits, preferences, assumptions, and unknowns strictly separate.
- Maintain one authoritative Interface Control Document (`interfaces.json`) linking coordinate frames, units, mechanical datums, electrical rails/buses, firmware-software protocols, and 3D scene scale/axes across disciplines.
- Resolve reversible engineering decisions autonomously; ask the user only for missing critical dimensions, conflicting mandatory limits, or unresolvable safety/authorization decisions.

## 3. Discover & Select Toolchain

- Consult [toolchain](references/toolchain.md) and optional [MCP templates](assets/mcp/README.md).
- Run `python3 scripts/engineer.py doctor` and `python3 scripts/engineer.py discover --capability CAP --probe`.
- Prefer deterministic native engines (`build123d`, `FreeCAD`, `Blender`, `KiCad`, `PrusaSlicer`, `CalculiX`, `ngspice`, `clang`/`PlatformIO`, `Node.js`) over ad-hoc text edits. Pin tool versions, libraries, and profiles; distinguish verified capabilities from untested integrations.

## 4. Engineer, Simulate & Verify Iteratively

- Compare feasible architectures against mandatory criteria, performance, manufacturability, and landed cost.
- Generate complete editable sources, visual inspection renders, and deterministic verification outputs using `scripts/checks.py` (`tolerance`, `structural`, `thermal`, `control-sim`, `circuit`, `kicad-audit`, `gcode-audit`, `sla-audit`, `asset-audit`) plus native linters, compilers, and solvers.
- Never fabricate specs, dimensions, simulation results, stock, quotes, or test measurements. Passing ERC, DRC, or a clean render does not establish physical functionality. Iterate until every failing gate is resolved.

## 5. Cost, Gate & Release

- Apply [release gates](references/release.md) and [costing](references/costing.md). For physical or budgeted projects, compute full landed spend (MOQ, pack rounding, shipping, taxes, consumables) via `python3 scripts/engineer.py cost PROJECT/cost.json`.
- Validate requirement-to-evidence completeness with `python3 scripts/engineer.py validate PROJECT`, verify clean-rebuild reproducibility, and seal releases with `python3 scripts/engineer.py manifest` and `verify`.
- Deliver editable sources, exports/manufacturing packs, BOM, assembly/deployment/test instructions, measured metrics, open risks, and next verification steps.

**Authorization & safety boundary:** Require explicit user authorization before purchases, fabrication orders, private design uploads, machine/printer operation, or hardware flashing. Keep secrets out of files and logs. Never bypass safety interlocks, and require qualified review whenever failure could cause injury or property damage.

---
name: pcb-electronics
description: Design, verify, and prepare electronic schematics, PCB layouts, and fabrication packages. Use for circuit sizing, component selection, KiCad schematic/PCB authoring, ERC/DRC/netlist verification, SPICE checks, Gerber/drill/BOM/CPL export, and 3D board STEP export.
compatibility: Local shell with KiCad CLI (kicad-cli) and optional SPICE/EDA tools (ngspice, KiBot, atopile, tscircuit). Orders and private uploads require explicit user authorization.
metadata:
  version: "1.0.0"
---

# PCB and electronics engineering

Deliver editable schematics, layouts, deterministic electrical calculations, machine-readable ERC/DRC evidence, and complete fabrication outputs. Passing ERC or DRC alone never proves electrical functionality.

## Workflow

1. **Define electrical envelope.** Specify input voltage range, fault and reverse-polarity cases, power budget, signal interfaces, operating temperature, isolation/creepage needs, and mechanical board outline/keepouts.
2. **Verify components against primary datasheets.** Confirm exact Manufacturer Part Numbers (MPNs), pinouts, package footprints, absolute maximum ratings, thermal limits, power/voltage derating (typically <= 50% resistor power, >= 2x capacitor voltage rating), lifecycle status, and real stock at planned quantities.
3. **Run deterministic circuit calculations.** Before layout, verify voltage/current budgets, worst-case component tolerance bounds, resistor/regulator power dissipation, copper trace ampacity (IPC-2221), decoupling placement, and controlled-impedance or differential-pair rules where relevant. Run SPICE simulation (`ngspice`) when analog dynamics, filtering, or stability require it.
4. **Author editable native files.** Use native KiCad APIs/CLI or code-EDA compilers (`atopile`, `tscircuit`) rather than ad-hoc regex edits. Preserve project settings, symbol/footprint library tables, custom libraries, and licenses. For generated + autorouted boards use `engineer-anything/scripts/eda/` (`sch_gen.py` -> `pcb_gen.py` -> `route.py`) and read `engineer-anything/references/pcb-pipeline.md` first.
5. **Run automated electrical and rule audits.**
   - `kicad-cli sch erc --format json --exit-code-violations` -> assert 0 unexplained violations.
   - `kicad-cli pcb drc --format json --exit-code-violations` -> assert 0 violations, 0 unconnected items, and 0 schematic parity mismatches.
   - `kicad-cli sch export netlist --format kicadxml` -> verify every expected component pin maps to the intended net.
6. **Generate fabrication and integration outputs.**
   - Export Gerbers (`pcb export gerbers`), Excellon drills (`pcb export drill`), pick-and-place CPL (`pcb export pos`), BOM (`bom.csv` with MPNs and alternates), schematic/board SVG or PDF renders, and board 3D `STEP` (`pcb export step`).
   - Verify board dimensions, mounting holes, silkscreen polarity/pin-1 markers, solder mask slivers, and fabricator capability limits (trace/space, annular ring, drill size).
7. **Prepare bench bring-up plan.** Specify unpowered rail-to-GND continuity checks, current-limited first power-up limits, test point expected voltages, and safe stop conditions.

## Authorization boundary

Require explicit user authorization before uploading private design files to external fabricators, requesting paid quotes, or placing fabrication/component orders.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

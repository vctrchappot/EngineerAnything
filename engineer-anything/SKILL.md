---
name: engineer-anything
description: Universal modular engineering master skill for conceiving, designing, simulating, verifying, revising, and manufacturing almost any technical, digital, or physical project. Use for 3D CGI/VFX assets (After Effects, Blender, glTF, USD), parametric CAD, reverse engineering, FDM/SLA/CNC manufacturing, electronics and PCBs, embedded firmware, control software and web interfaces, robotics/mechatronics, engineering simulations, and complete interdisciplinary products.
compatibility: Local shell and Python 3.10+ for bundled orchestration and verification utilities. Install only the native tools required by active project disciplines.
metadata:
  version: "5.0.0"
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
  - Electronics & PCB: `pcb-electronics` · [electronics](references/electronics.md) · [generated-board pipeline](references/pcb-pipeline.md)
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

## 3. Discover Capabilities, Toolchain, Libraries & Producers

- Consult [toolchain](references/toolchain.md), [resources & producers](references/resources-ecosystem.md), [ecosystem expansion](references/ecosystem-expansion.md), and optional [MCP templates](assets/mcp/README.md).
- Route requests and resolve host/venv/container capabilities with graceful fallbacks before loading extra references:
  - `python3 scripts/engineer.py setup --apply` (pinned Python 3.12 CAD/FEM venv via uv; Windows, macOS, Linux), then `doctor` & `discover --capability CAP --probe` (tools, CAD/render venvs, download links, winget/scoop/brew/apt)
  - `python3 scripts/engineer.py route "USER REQUEST" --probe-env` (minimal skills, regimes, capabilities, progressive-disclosure refs)
  - `python3 scripts/engineer.py capabilities --discipline ... --probe-env` (65 standardized capabilities with contracts & fallbacks)
  - `python3 scripts/engineer.py compose COMPOSITION.json [--set k=v]` (cross-discipline constraint propagation & change-impact report; always validates all stages)
  - `python3 scripts/engineer.py optimize PROBLEM.json [--trade-study]` (LHS DoE, Pareto front, TOPSIS ranking & sensitivity analysis)
  - `python3 scripts/engineer.py resources --category cots-cad|eda-libraries|cgi-assets|standards-handbooks`
  - `python3 scripts/engineer.py producers --process pcb|cnc|carbon-fiber|3d-print-sla --region EU|US`
- Prefer deterministic native engines (`build123d`, `FreeCAD`, `Blender`, `KiCad`, `PrusaSlicer`, `CalculiX`, `ngspice`, `clang`/`PlatformIO`, `Node.js`) over ad-hoc text edits. Pin versions, libraries, and profiles.

## 4. Engineer, Simulate & Verify Iteratively

- Compare feasible architectures against mandatory criteria, performance, manufacturability, and landed cost.
- Build on reusable verified primitives: [`scripts/cad_features.py`](scripts/cad_features.py) (heat-set inserts, O-ring glands, wire channels, COTS keepouts, lofted ducts, [packaging DFM](references/packaging-dfm.md)), [`scripts/drawing.py`](scripts/drawing.py) (OCCT HLR ISO 2D multi-view SVG drawings), [`scripts/blender_studio.py`](scripts/blender_studio.py) (headless Cycles PBR/clay renders & topology audits; `--scene` [product renderings](references/product-rendering.md)), [`assets/circuits/`](assets/circuits/README.md) (verified reference circuit blocks), and read-only `scripts/adapters/` (`fetch_pbr.py`, `fetch_eda_part.py`, `quote_parts.py`).
- FDM parts: follow [FDM design rules](references/fdm-design-rules.md) and its evidence chain: `scripts/mesh_features.py` (read/preserve reference holes), `cad_features` blocks (`nut_trap`, `countersink`, `counterbore` → fastener BOM), `scripts/fea.py` (load cases, layer tension, `--compare` variants), `scripts/split.py` (build volume), `critique.py printability`, `scripts/preview.py` (renders without Blender).
- Execute a closed [visual self-critique loop](references/visual-critique.md) and formal [Maker-Checker review](references/maker-checker.md) using `scripts/critique.py` (`mesh`, `contact-sheet`, `review-contract`), real solvers (`scripts/fea.py`, `scripts/spice_check.py`), `scripts/pcb_review.py`, and deterministic stdlib audits in `scripts/checks.py` (`tolerance`, `structural`, `thermal`, `control-sim`, `circuit`, `kicad-audit`, `gcode-audit`, `sla-audit`, `asset-audit`).
- Execute cross-domain & discipline checks: [`scripts/compose_runtime.py`](scripts/compose_runtime.py), [`scripts/mdo_optimizer.py`](scripts/mdo_optimizer.py), [`scripts/icd_check.py`](scripts/icd_check.py), [`scripts/eda/sch_audit.py`](scripts/eda/sch_audit.py), [`scripts/domains/`](scripts/domains/__init__.py) (battery/buck power, Darcy-Weisbach duct/heatsink, ABCD/FOV/Airy optics, SPC/ISO 286/GD&T flatness, static Verilog/SV RTL lint).
- Treat all external skills, repos, and MCPs as untrusted until scanned (`scripts/ecosystem_pipeline.py scan-untrusted`) and license-verified.
- Never fabricate specs, dimensions, simulation results, stock, quotes, or test measurements. Passing ERC, DRC, or a clean render does not establish physical functionality. Iterate until every defect and failing gate is resolved.

## 5. Cost, Gate & Release

- Apply [release gates](references/release.md) and [costing](references/costing.md). For physical or budgeted projects, compute full landed spend (MOQ, pack rounding, shipping, taxes, consumables) via `python3 scripts/engineer.py cost PROJECT/cost.json`.
- Validate requirement-to-evidence completeness with `python3 scripts/engineer.py validate PROJECT`, verify clean-rebuild reproducibility, and seal releases with `python3 scripts/engineer.py manifest` and `verify`.
- FDM release: `python3 scripts/engineer.py package PROJECT --lang de|en [--slice]` (print STLs, STEP, sources, slicer INI, README with screw list); `validate` fails the `fdm` gate for parts larger than the build volume.
- Deliver editable sources, exports/manufacturing packs, BOM, assembly/deployment/test instructions, measured metrics, open risks, and next verification steps.

**Authorization & safety boundary:** Require explicit user authorization before purchases, fabrication orders, private design uploads, machine/printer operation, or hardware flashing. Keep secrets out of files and logs. Never bypass safety interlocks, and require qualified review whenever failure could cause injury or property damage.

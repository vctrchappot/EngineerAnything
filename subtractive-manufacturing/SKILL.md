---
name: subtractive-manufacturing
description: Design, verify, and prepare parts for CNC milling, turning, laser cutting, waterjet, plasma, and sheet-metal bending. Use for 2D DXF profile generation, CAM toolpath planning, internal corner relief, bend allowance/K-factor checks, GD&T engineering drawings, and outsourced CNC/laser fab packs.
compatibility: Local shell with Python 3.10+ and CAD/DXF/CAM tools (build123d, FreeCAD CAM, ezdxf, OpenCAMLib). Machine dispatch and vendor orders require explicit user authorization.
metadata:
  version: "1.0.0"
---

# Subtractive Manufacturing (CNC, Laser, Waterjet & Sheet Metal)

Deliver machinable or cut-ready geometry with realistic tool access, corner radii, sheet-metal bend compensation, documented tolerances, and clean neutral exchange packs (`STEP` + `DXF` + drawing).

## Workflow

1. **Select process and stock.** Match geometry and tolerances to 2D laser/waterjet cutting, sheet-metal forming, 3-axis CNC milling, 5-axis indexing, or CNC turning. Specify alloy/temper (e.g., 6061-T6, 5052-H32, 304 SS, POM/Delrin) and standard stock gauge/thickness.
2. **Apply process DFM rules before freezing CAD.**
   - **CNC milling:** Eliminate unreachable internal sharp corners; add internal fillet radii larger than the planned endmill radius (`R_corner >= 1.15 * R_tool`, e.g., `R >= 1.6 mm` for a 3 mm cutter). Keep pocket depth `<= 4x–6x` tool diameter. Minimize setups and undercuts. Use standard drill/tap sizes and specify thread callouts (`M4x0.7 - 6H`, depth, through vs. blind).
   - **Laser / waterjet:** Maintain minimum feature/web width `>= 1.0x–1.5x` sheet thickness and minimum hole diameter `>= 1.0x` thickness (laser) or `>= 1.5x` (waterjet). Account for kerf and pierce lead-ins on precision slots.
   - **Sheet metal:** Maintain bend radius `>= 1.0x` material thickness (alloy-dependent), keep holes/slots `>= 2.5x * t + R_bend` from bend lines, add bend reliefs at corners, and verify flat-pattern K-factor against fabricator specs.
3. **Generate authoritative 2D & 3D exports.**
   - Export analytic `STEP` (AP214) for 3D CNC/formed parts.
   - Export clean, single-layer or explicitly layered `DXF` (R2010/R2018, closed polylines/circles, explicit `mm` units, zero duplicate overlapping entities) for laser/waterjet/2.5D CAM.
   - Document critical tolerances, datums, threads, surface finish (`Ra`), and deburring/anodizing specs in a companion spec or GD&T drawing.
4. **Verify deterministically.**
   - Run structural stress/deflection checks (`scripts/checks.py structural`) and tolerance stack-ups (`scripts/checks.py tolerance`).
   - Audit every exported `DXF` with `python engineer-anything/scripts/dxf_audit.py part.dxf --process cnc|laser|waterjet --thickness T --min-tool-radius R` (units, closed contours, duplicates, profile/pocket nesting, unfilleted internal corners, arcs under cutter radius, hole limits). Exit `2` blocks release; fix `warn` findings or record why they are acceptable.
   - Derive the DXF from the B-rep (e.g. build123d `ExportDXF` of the cut face), not from a hand-maintained hole list, so it cannot drift from the STEP.
   - Generate the drawing with `scripts/drawing.py part.step out.svg --section Y=<pos> --projection first|third` and confirm its hole callouts match the DXF hole count.
   - Inspect simulated CAM toolpaths for rapid collisions, fixture clearance, and realistic chip loads before releasing G-code.

## Safety & authorization boundary

Require explicit user authorization before uploading private CAD/DXF files to fabrication portals (SendCutSend, JLCNC, PCBWay), requesting paid quotes, ordering parts, or executing G-code on any CNC/laser machine. Never bypass spindle, interlock, or soft-limit safeties.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

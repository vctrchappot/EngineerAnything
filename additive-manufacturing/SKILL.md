---
name: additive-manufacturing
description: Prepare, slice, inspect, and validate parts for FDM and SLA/MSLA 3D printing. Use for print orientation, wall/clearance/overhang checks, pinned slicer profiles, G-code and .sl1 slice auditing, unsupported island and suction-cup cavity detection, build-volume splits, and print packages with screw lists.
compatibility: Local shell and a supported slicer CLI (PrusaSlicer, OrcaSlicer, Bambu Studio, or UVtools). Machine dispatch requires explicit user authorization.
metadata:
  version: "1.0.0"
---

# Additive manufacturing

Translate verified 3D meshes into reproducible, machine-compatible slicer outputs and inspect actual sliced layers before releasing print jobs.

## Process selection and setup

1. **Confirm machine and material envelope.** Record printer model, build volume, material/resin type, nozzle diameter or LCD pixel pitch, layer height, and calibrated process profile.
2. **Preserve inputs and profiles.** Keep a watertight neutral mesh (`STL`/`3MF`) with explicit units (`mm`), a version-controlled slicer profile (`.ini`/`.3mf`), and the exact slicer version. Avoid undocumented default profiles.

## FDM workflow

- Orient parts for principal load paths (avoid tension across Z layer lines), minimal warp, clean bridging, reachable support removal, and cosmetic face quality.
- Verify minimum wall thickness carries at least 2–3 extrusion beads, holes/bosses include process-calibrated clearance (typically `+0.2` to `+0.4 mm` depending on nozzle and material), and first-layer bed contact area resists lifting.
- Slice with native CLI (`prusa-slicer --load profile.ini --export-gcode` or equivalent `orca-slicer`).
- Audit generated G-code for non-empty extrusion, expected layer count, Z height matching part height, nozzle/bed temperatures, filament mass/length, and estimated print duration.
- Recommend fit/clearance test coupons before committing long prints or tight mating interfaces.
- Printer/material profile lives in `interfaces.json → fabrication.fdm` (`engineer.py init --bed X Y Z --material PETG`); ask the user while `confirmed` is false.
- Prove printability per part: `critique.py printability PART.stl --profile PROJECT` (islands and floating cantilevers block; bridges, overhangs, thin walls warn). Oversize parts: `split.py`.
- Release with `engineer.py package PROJECT --lang de|en [--slice]`: numbered print STLs, STEP, sources, slicer INI, README with screw/nut list, weights, assumptions. Rules: `engineer-anything/references/fdm-design-rules.md`.

## SLA / MSLA resin workflow

- Confirm resin datasheet parameters: exposure time, bottom exposure, lift speed/height, wash solvent, post-cure schedule, PPE, and disposal guidance.
- Prefer solid geometry for small parts when peel forces and resin volume allow.
- For hollow parts, provide independent drain and air-vent holes positioned to avoid suction cups and trapped uncured resin.
- Slice with native CLI (`prusa-slicer --load profile.ini --export-sla`) and inspect actual slice layers (via UVtools or layer-mask analysis) to verify:
  - Expected layer count and resolution match the printer profile.
  - Zero unsupported islands (exposed pixels with no support from the prior layer).
  - Zero enclosed suction-cup cavities without drain/vent relief.
- Document support removal access, washing, UV post-curing, and resin handling safety.

## Safety boundary

Slicing and auditing files are offline digital actions. **Never connect to, heat, home, or dispatch a job to a physical printer without explicit user authorization**, and never disable thermal or motion safety interlocks. When a job is authorized, dispatch it only through `engineer-anything/scripts/adapters/printer_link.py`, which enforces `--authorize`, the G-code preflight, the ready-state check and the audit log (see `engineer-anything/references/additive.md`).

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

---
name: engineering-check
description: "Use when building or changing a physical part or device: CAD/STEP/STL, 3D-printed or CNC parts, enclosures (Gehäuse), brackets (Halterungen), fits, reverse engineering from STL, strength checks, circuits sized for a PCB. Measure the delivered files against the requirements before handing over: hole axes, clearances and collisions, wall thickness, printability, shape deviation, independent FEM."
---

# Engineering check

You already know the engineering. In blind benchmarks the failures were never missing knowledge. They were
reference and measuring slips that look fine in code:
- bores placed 1.35 mm off because `Face.center()` of a cylinder returns a point on the surface, not the axis;
- a cable bore of exactly the nominal size, with no allowance;
- a split joint with zero gap, so it would not assemble.

So the job is: **numbers first, build, then measure the files you deliver, and report the measured values.**

## Workflow

1. **Requirements as numbers.** Before modelling, list the acceptance criteria: interfaces, clearances, loads,
   limits and fits. Take workshop values from the project `CLAUDE.md`, such as printer, material, measured
   tolerances and insert bores. If the project has none, use the defaults in `templates/CLAUDE.md`, say that
   they are uncalibrated, and offer to copy the template into the project.
2. **Build parametrically.** Prefer build123d. Keep the generating script with the deliverables. Take positions of
   existing parts from the input files with `check.py holes`. Never use `Face.center()` or a bounding box for a
   cylinder.
3. **Measure the delivered files** with `scripts/check.py`, not your model variables. Run the checks that match a
   requirement, and skip the rest: `fem` only when loads, stiffness or strength are asked for.
4. **Fix and re-measure** until every criterion passes, or say plainly which one does not.
5. **Report** a table with the columns criterion | required | measured | pass. Put the measured values in
   `result.json` when the user asks for one. Claimed values must be the measured ones.

## check.py

Run it with a Python that has build123d, trimesh, gmsh, scipy and rtree, in this order:
1. `$ENGCHECK_PYTHON`;
2. `~/.engineer-anything/venv/Scripts/python.exe` on Windows, or `.../venv/bin/python` elsewhere;
3. otherwise create a venv and `pip install build123d trimesh gmsh scipy rtree`.

All output is JSON.

| Requirement | Command |
|---|---|
| Solid valid, one body, volume, size, fits the bed, STL watertight and on the bed | `check.py info FILE --bed 180x180x180` |
| Positions and diameters of holes and bosses (true axis, depth) | `check.py holes FILE [--min-d 2 --max-d 6] [--all]` |
| Screw, insert or pin axes line up across parts (board holes vs bores) | `check.py align A.step B.step --tol 0.1` |
| No collision, minimum clearance to bought parts and PCBs, base vs lid | `check.py clearance PART.step... --against REF.step --min 0.5` |
| Wall thickness | `check.py wall FILE --min 2` (inspect the `thinnest` points: edges can read thin) |
| Reverse engineering: model vs scan or STL in any pose | `check.py diff INPUT.stl MODEL.step --register` |
| Strength, stiffness, stress across print layers | `check.py fem PART.step --E 2000 --nu 0.38 --fix "x<=0.001" --load "(x>=90)&(abs(z)<0.001)" --force 0,0,-150 --layer-normal 0,0,1` |

Notes:
- **fem:** `--fix` and `--load` are numpy expressions in `x, y, z` (mm). The load is spread evenly over the
  boundary faces whose nodes all match. Judge stress by p99, because peaks at clamps and corners are singular.
  Start with `--mesh` at about half the thinnest wall, then repeat at 0.7× and expect less than 5 % change. Above
  80 000 nodes it stops and asks for a coarser mesh: a finer one takes minutes and adds nothing.
- **Print layers:** `--layer-normal` is the build direction. For FDM parts, compare `layer_tension_p99_mpa`
  with about a third of the material strength.
- **clearance:** the input parts appear as `#index` with their bbox. Contact you intend, such as dome tops
  under a PCB, shows as distance 0 with zero interference.
- **Calibration:** `scripts/coupon.py OUTDIR` writes a hole and fit test piece and a measuring sheet. Print it
  once per printer and material, then enter the values in the project `CLAUDE.md`.

## Design allowances that are easy to forget

- Size openings for the real mating part plus the measured allowance, never exactly to the nominal size. Cables,
  plugs (USB-C overmold about 12.5 × 7 mm), screw heads and tool access all need it.
- Every joint between printed parts needs the gap from `CLAUDE.md`, or 0.2 mm uncalibrated. Measure it in the
  assembled STEP files.
- Heat-set inserts: the bore and depth come from the insert datasheet or `CLAUDE.md`. Leave at least 1.5–2 mm
  of wall around them.
- FDM parts are weakest across layers. Choose the build direction so the main tension runs within the layers.
- Circuits: compute worst-case corners in a short script, covering tolerances, temperature and the E-series
  value you actually chose. If KiCad is used, run `kicad-cli sch erc` and `kicad-cli pcb drc`.

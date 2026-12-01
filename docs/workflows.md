# Engineering Workflows

Playbooks showing how **EngineerAnything** orchestrates projects across digital, physical, and interdisciplinary domains.

## 1. CGI & 3D Assets (e.g., Stealth Fighter Jet for After Effects)

1. `python3 engineer-anything/scripts/engineer.py init ./jet --disciplines cgi-3d-assets --digital-only`
2. Lock target host (`After Effects Advanced 3D` `.glb` / `Element 3D` `.obj`+`.mtl`), Y-up right-handed meters, and pivot in `interfaces.json`.
3. Generate clean multi-node geometry (`fuselage`, `canopy_glass`, `wings`, `vstabs`, `nozzles`, `afterburners`) with normals, `TEXCOORD_0` UVs, and named PBR metallic-roughness materials (`pygltflib` / `trimesh` / `Blender`).
4. Audit programmatically via `checks.py asset-audit exports/fighter-jet.glb --max-triangles 25000 --min-materials 5` and inspect a 4-view studio sheet (3/4 hero, top, side, front).

## 2. Mechanical CAD & Additive Manufacturing (FDM / SLA / MSLA)

1. `python3 engineer-anything/scripts/engineer.py init ./part --disciplines mechanical-cad,additive-manufacturing`
2. Author editable B-rep CAD (`build123d` / `FreeCAD`), verify STEP round-trip bounds/volume, watertight `STL`, and 3D boolean fastener/mating clearances.
3. Slice with a version-controlled `.ini`/`.3mf` profile via `PrusaSlicer` or `OrcaSlicer`.
4. Audit outputs with `checks.py gcode-audit` (FDM) or `checks.py sla-audit` (SLA `.sl1` verifying 0 unsupported islands and 0 enclosed suction cavities).

## 3. Image-Guided Parametric Reconstruction

1. Record orthographic/perspective assumptions, calibrated `pixels_per_mm` scale datum, and unobservable external dimensions (e.g., thickness) separately.
2. Build parametric B-rep geometry and project CAD edges back onto the source image, verifying pixel/mm residuals (`<= 0.5 px`).

## 4. Subtractive Manufacturing (CNC, Laser, Waterjet & Sheet Metal)

1. `python3 engineer-anything/scripts/engineer.py init ./bracket --disciplines mechanical-cad,subtractive-manufacturing,engineering-simulation`
2. Enforce CNC/laser DFM (`R_corner >= 1.15 * R_endmill`, standard hole sizes, bend relief, kerf).
3. Export R2010 `mm` `DXF` (`ezdxf`) with closed contours + matching `STEP`, and verify load margins with `checks.py structural`.

## 5. Electronics & PCB Engineering

1. `python3 engineer-anything/scripts/engineer.py init ./board --disciplines pcb-electronics`
2. Run deterministic DC/derating/IPC-2221 checks (`checks.py circuit`) and SPICE (`ngspice`) before routing.
3. Author native KiCad schematics/PCBs, assert 0 ERC, 0 DRC, 0 unconnected items, and exact pin-to-net parity via `kicad-cli` + `checks.py kicad-audit`, and export Gerbers, drills, CPL, SVGs, BOM, and 3D board `STEP`.

## 6. Embedded Firmware, Control Software & Simulation

1. `python3 engineer-anything/scripts/engineer.py init ./ctrl --disciplines embedded-firmware,software-interfaces,engineering-simulation`
2. Lock the hardware-software protocol ICD (`interfaces.json`) including units, command bounds, fault codes, and heartbeat timeouts.
3. Build hardware-independent C/C++/Rust control cores (`clang -Wall -Wextra -Werror` / `PlatformIO` / `Zephyr`) with automated host unit tests verifying nominal behavior and latched safety cutoffs.
4. Run closed-loop control & thermal sanity checks (`checks.py control-sim` + `checks.py thermal`) and automated Node.js/Python protocol contract tests (`node --test`).

## 7. Complete Interdisciplinary & Robotic Products

1. `python3 engineer-anything/scripts/engineer.py init ./product --domain full-product` (or `--domain robotics`)
2. Couple PCB `STEP` + mechanical CAD enclosures/mechanisms + actuator/kinematic sizing + firmware + companion UI through one versioned `interfaces.json`.
3. Verify 3D B-rep assembly collisions (`0.0 mm³`), worst-case tolerance stack-ups (`checks.py tolerance`), landed MOQ total spend (`engineer.py cost`), clean-rebuild reproducibility, and seal with `engineer.py manifest` + `verify`.

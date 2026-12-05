# CLI and Utilities Reference

`engineer.py`, `cad_env.py` and `checks.py` rely strictly on the **Python 3.10+ standard library**. CAD,
mesh and FEM scripts need the pinned venv from `engineer.py setup --apply`.

---

## `engineer-anything/scripts/engineer.py`

Project scaffolding, capability discovery, diagnostics, multi-client skill synchronization, landed cost accounting, 22-gate validation, and SHA-256 release manifests.

### `doctor`

```bash
python3 engineer-anything/scripts/engineer.py doctor [--probe]
```

Inspects OS/Python/runtimes (`python3`, `python`, `uv`, `docker`, `git`, `cmake`, `clang`, `node`, `cargo`, `gmsh`), Docker benchmark image availability, detected tools, verified registry tools, and readiness across all disciplines.

Python packages are read **inside the CAD interpreter** returned by `cad_env.resolve_cad_python()`
(`HARDWARE_CAD_PYTHON` → `~/.engineer-anything/venv` → legacy `/tmp/hardware-engineering-venv` → running
interpreter) through one subprocess, so a separate Python 3.12 venv is detected even when `engineer.py` runs
under another Python. `cad_python` in the output names the interpreter, its version and every candidate checked.

### `setup`

```bash
python3 engineer-anything/scripts/engineer.py setup [--profile cad|sim|all] [--venv DIR] [--python-version 3.12] [--no-uv] [--apply]
```

Plans (default) or creates the pinned Python 3.12 CAD/simulation venv from `requirements-cad.txt`
(`uv venv` + `uv pip install`; fallback `python3.12 -m venv` / `py -3.12 -m venv` + `pip`). Default location
`~/.engineer-anything/venv`. With `--apply` it verifies every import and prints the installed versions and the
command that persists `HARDWARE_CAD_PYTHON` (`setx` on Windows, `export` elsewhere). Exit `2` when a step or the
import check fails.

Profiles: `cad` (build123d, trimesh, shapely, ezdxf, ...), `sim` (gmsh, SciPy, trimesh, shapely), `all`.
`render` is a separate environment: Python 3.11 + `bpy==4.5.*` (Blender as a Python module, no system install)
in `~/.engineer-anything/render-venv`; `EA_RENDER_PYTHON` overrides it. `doctor` reports it under `render_python`
(interpreter and `bpy` version) and recommends the command when it is missing.

### `discover`

```bash
python3 engineer-anything/scripts/engineer.py discover [--capability CAP] [--probe]
```

Queries [`assets/tools.json`](../engineer-anything/assets/tools.json) by capability (`cad`, `gltf`, `cgi`, `dxf`, `slice`, `pcb`, `erc`, `drc`, `c-compiler`, `javascript`, `simulation`, `robotics`, `mcp`, `quote`, ...).

### `capabilities`, `route`, `compose`, and `optimize`

Query the unified Capability Registry, route EN/DE engineering requests, run cross-discipline constraint propagation with a change-impact report, or execute MDO Pareto optimization & weighted TOPSIS trade studies:

```bash
python3 engineer-anything/scripts/engineer.py capabilities [--discipline ...] [--kind ...] [--trust ...] [--gate ...] [--probe-env] [--available-only]
python3 engineer-anything/scripts/engineer.py route "Design a 4-layer USB-C KiCad PCB with waterproof PETG enclosure" [--probe-env] [--budget-tokens 5000]
python3 engineer-anything/scripts/engineer.py compose engineer-anything/assets/compositions/electric_actuator_drive.json [--set motor.continuous_power_w=95.0] [--impact-only]
python3 engineer-anything/scripts/engineer.py optimize mdo_problem.json [--trade-study]
```

### `resources` and `producers`

Query curated COTS CAD/EDA/CGI/AI-3D/standards libraries and manufacturing producers/distributors directly without cluttering agent context:

```bash
python3 engineer-anything/scripts/engineer.py resources [--category cots-cad|eda-libraries|cgi-assets|ai-3d-generation|standards-handbooks] [--discipline ...] [--format STEP|KiCad|glTF] [--search keyword]
python3 engineer-anything/scripts/engineer.py producers [--process pcb|pcba|cnc|laser-cut|sheet-metal|carbon-fiber|3d-print-sla|components|hardware-fasteners] [--region EU|US|Global] [--api-only]
```

### `install` / `sync`

```bash
python3 engineer-anything/scripts/engineer.py sync WORKSPACE \
  [--client codex|claude|cursor|gemini|antigravity|t3-code|compatible|all] \
  [--mode symlink|copy] \
  [--all-skills] \
  [--check] \
  [--apply]
```

Dry-run by default. With `--all-skills`, installs or audits `engineer-anything` plus all 10 companion skills.

### `init`

```bash
# By explicit multi-discipline list
python3 engineer-anything/scripts/engineer.py init PROJECT --disciplines cgi-3d-assets --digital-only
python3 engineer-anything/scripts/engineer.py init PROJECT --disciplines mechanical-cad,pcb-electronics,embedded-firmware

# Or by preset domain
python3 engineer-anything/scripts/engineer.py init PROJECT --domain mechanical|electronic|hybrid|cgi|subtractive|software|simulation|robotics|full-product
```

FDM profile (written to `interfaces.json` → `fabrication.fdm` whenever `additive-manufacturing` is active or an
option below is given; read by `fea.py --profile`, `critique.py printability --profile`, `split.py --profile`
and `package`):

```bash
python3 engineer-anything/scripts/engineer.py init PROJECT --disciplines mechanical-cad,additive-manufacturing   --bed 180 180 180 [--nozzle 0.4] [--line-width 0.45] [--layer 0.2] [--material PETG] [--max-bridge 10] [--overhang-deg 45]
```

Without `--bed` the defaults are written with `"confirmed": false` and a note to ask the user for the printer and
material. Optional `"parts": ["exports/**/*.stl"]` overrides which STLs the build-volume gate checks.

### `validate`

```bash
python3 engineer-anything/scripts/engineer.py validate PROJECT
```

Enforces revision parity, unique requirement-to-evidence mapping, dynamic gate activation across all 22 quality gates, non-empty artifact checks, and rejects path traversal (`..`), absolute paths, and symlinks.

With a `fabrication.fdm` profile it also runs the **build-volume gate** (stdlib STL reader): every print part
(`exports/**/*.stl`, `1_print_STL/**/*.stl` or `fabrication.fdm.parts`) must fit the bed, rotation about Z
allowed. Results appear under `fdm`; a part that does not fit is reported in `gate_failures` and the command exits
`2`, also when `validation.json` claims the `fdm` gate passed.

### `package`

```bash
python3 engineer-anything/scripts/engineer.py package PROJECT [--lang de|en] [--out DIR] [--part GLOB ...]     [--step GLOB ...] [--source GLOB ...] [--walls N] [--infill 0.25] [--assumption TEXT ...] [--slice]
```

Builds `deliverables/<name>-v<revision>/` (stdlib only, `scripts/package.py`):

- `1_print_STL/NN_<part>.stl`: numbered and in print orientation, with `z = 0`. Parts keep their designed
  orientation when it has a flat bed face (≥ 20 mm²). Otherwise the axis rotation with the largest flat face that
  fits is used. Build-volume fit is checked against `fabrication.fdm.bed_mm`.
- `2_CAD_STEP/`: the `exports/**/*.step` files.
- `3_source/`: `cad/`, `src/`, `requirements/`, `interfaces.json`, fastener BOMs and `*-report.json` evidence.
- `print-settings.ini`: PrusaSlicer INI from the printer profile and the `slicer` hints in `materials.json`.
- `README.md` in German or English, containing:
  - the part table;
  - slicer settings;
  - the screw/nut/insert list, merged from every `bom-fasteners.json` (WP3 blocks, `split.py`);
  - an assembly-order scaffold (inserts, nuts, split joints, screws);
  - solid and estimated print weight per part;
  - open assumptions from `product.json`, an unconfirmed profile, open screw lengths and evidence JSON.
- `package.json`: the same data as evidence, plus the sha256 of every file.

`--slice` runs PrusaSlicer (found via `discover --capability slice`) with `print-settings.ini` and audits each
G-code with `checks.py gcode-audit` (`4_gcode/`). OrcaSlicer is detected but not driven, because its CLI needs
fork-specific JSON profiles.

Exit `2` with `gate_failures` if:
- a part does not fit (`build-volume`; split it with `split.py`);
- a part has no flat bed face (`bed-face`);
- `--slice` cannot run or a G-code audit fails (`slice`).

### `cost`, `manifest`, and `verify`

```bash
python3 engineer-anything/scripts/engineer.py cost PROJECT/cost.json
python3 engineer-anything/scripts/engineer.py manifest PROJECT --output PROJECT/manifest.json
python3 engineer-anything/scripts/engineer.py verify PROJECT PROJECT/manifest.json
```

---

## `engineer-anything/scripts/fea.py`

General linear-elastic 3D FEM (gmsh Tet10/Tet4 + SciPy). Exit `0` pass, `2` criterion failed, `1` input/mesh error.

```bash
fea.py MODEL.step|MODEL.stl --loads loads.json [--material PETG] [--mesh-size-mm 3] [--order 2|1] \
       [--convergence] [--mesh-timeout-s 300] [--min-sf 3] [--output report.json]
fea.py --compare a.step b.step c.stl --loads loads.json [--material PETG]
fea.py --list-materials
```

- **Load file** (JSON, or YAML with PyYAML): `material`, `layer_axis`, `mesh_size_mm`, `element_order`, `supports`
  (`selector` + `fix` directions), `load_cases` (each a list of `force_n` / `moment_nm` on a selector, optional
  `max_displacement_mm`), `criteria` (`min_safety_factor`, `max_equilibrium_error`). Template:
  [`assets/fea/bracket-two-patterns.loads.json`](../engineer-anything/assets/fea/bracket-two-patterns.loads.json).
- **Selectors:** `cylinder_wall(center|centers, r, tol, axis, range)`, `annulus(center|centers, r_in, r_out, z, tol)`,
  `face_x|face_y|face_z(value|"min"|"max", tol)`, `box(min, max)`, `nodes_near_point(point, radius|count)`; a list is
  a union, `exclude` subtracts. A selector that matches nothing is an error, never a silent zero load.
- **Materials:** presets in [`assets/materials.json`](../engineer-anything/assets/materials.json) (PLA, PETG, ASA, ABS,
  PA-CF, Al-6061-T6, Steel-S235) with E, ν, strength, layer-adhesion factor, glass transition, density and source.
- **Per load case:** max/mean displacement at the load nodes, von Mises p99.5/max, tension across layers p99.5,
  safety factors (material and layer adhesion; the lower one governs), reactions and equilibrium error; plus mesh
  size, mass and the list of modelling assumptions.
- **Meshing:** gmsh Python API in a child process (killed after `--mesh-timeout-s` with "Mesh not meshable ...
  a closed volume model is needed"); `gmsh` executable as fallback. STL input goes through `classifySurfaces`.
- **Solver:** one sparse LU for all load cases; above 150k free DOFs AMG-preconditioned CG if `pyamg` is installed.

`fea_check.py` keeps its CLI and JSON contract as a thin wrapper (cantilever load file, Tet4 by default, `--order 2`).

## Python building blocks: `scripts/cad_features.py` + `scripts/fdm_rules.py`

Fastener and FDM features for build123d models (metric M2–M6, catalogue in
[`assets/fasteners.json`](../engineer-anything/assets/fasteners.json): ISO 273 clearance, ISO 4762 / DIN 7991 /
ISO 7380 heads, DIN 934/985 nuts, Ruthex inserts, standard lengths). All return **cutting solids** and take
their tolerances as parameters.

| Function | Purpose |
| --- | --- |
| `clearance_hole(size, x, y, z_top, depth, fit="medium", extra=0)` | ISO 273 fine/medium hole |
| `nut_trap(size, x, y, z, slot_dir=None, kind="din934", clearance=0.2, max_bridge_mm=None)` | hex pocket, optional side slot (`+x/-x/+y/-y`); slot roof bridge checked |
| `countersink(size, x, y, z_top, depth, clamp_mm=None, nut=True)` | 90° DIN 7991 seat + hole, head flush |
| `counterbore(size, x, y, z_top, depth, standard="iso4762")` | cylindrical head seat + hole |
| `heat_set_boss(x, y, z, height, size)` | boss + pilot hole for a heat-set insert |
| `screw_length(size, clamp_mm, nut=True, engagement_mm=None)` | shortest standard length with reasoning (nut fully engaged + 2 pitches, or ≥ 1×d) |
| `rounded_union(faces, r, gap_policy="error")` | 2D union with inner radius r; names shapes that do not touch or would be bridged |
| `fdm_rules.wall_thickness / snap_wall / snap_layers / chamfer_for_overhang / bridge_ok` | walls as n × line width, Z on layers, 45° chamfers, bridge limits |

Every block records its hardware in `cad_features.BOM`; `BOM.write_json("exports/bom-fasteners.json")` produces
the list that `engineer.py package` puts into the README. Example:
[`assets/examples/plate_nut_traps.py`](../engineer-anything/assets/examples/plate_nut_traps.py) (4 nut traps +
4 countersinks → STEP, STL, BOM).

## `critique.py printability` (`scripts/printability.py`)

```bash
critique.py printability PART.stl [--profile PROJECT_DIR|profile.json] [--bed X Y Z] [--layer 0.2]     [--line-width 0.45] [--max-bridge 10] [--max-cantilever 2] [--overhang-deg 45] [--material PETG]     [--png findings.png] [--output report.json]
```

STL in print orientation (Z up). Slices every layer (trimesh + shapely) and reports, with location:

| Finding | Severity | Rule |
| --- | --- | --- |
| `island` | block | polygon with no overlap with the layer below |
| `cantilever` | block above `--max-cantilever` | unsupported region anchored on one side (e.g. a floating half-lap) |
| `bridge` | warn above `--max-bridge` | anchored on several sides; span = 2 × largest distance to the anchors (a rib across a window reports the window width) |
| `overhang` | warn | sloped faces steeper than `--overhang-deg` from vertical (horizontal ceilings are judged as bridges) |
| `thin-wall` | warn | narrower than `min_wall_lines` × line width |
| `build-volume` | block | does not fit the bed even when rotated about Z (`bed_fit.rotation_deg` says how to place it) |
| `bed-contact` | warn | first layer < 25 mm² |
| `mesh` | block | not watertight |

Metrics: extents, bodies, bed contact, volume, solid mass (material preset), every bridge/cantilever/island.
The profile comes from `interfaces.json` → `fabrication.fdm` (WP7) when `--profile` points to a project. Exit `2` on
any blocking finding. `--png` marks findings on iso/top views.

## `engineer-anything/scripts/mesh_features.py`

Reads features from STL/3MF/OBJ meshes (trimesh + shapely) and proves that a redesign keeps them.

```bash
mesh_features.py analyse part.stl [--axis x|y|z] [--section 2.5 10] [--min-circularity 0.97] [--max-hole-d 20] [--output f.json]
mesh_features.py preserve --reference orig.stl --candidate new.stl [--features holes,patterns,outline]     [--tol 0.05] [--tol-d 0.05] [--offset DX DY DZ] [--output f.json]
```

- `analyse`: bodies, Z levels of horizontal faces (area up/down), steps between levels, **holes** (centre and
  diameter from a circle fit through the outermost section points, so the tessellation does not bias them; z range,
  depth, through/blind/open side), **patterns** (grouped by diameter, axis-aligned rectangles with pitch, remaining
  holes as a set; centre-to-centre distances; mirror symmetry), outer contour (size, rotated size, corner-radius
  estimate), extra sections. Holes run along `--axis`.
- `preserve`: every reference hole needs a candidate hole within `--tol` (position) and `--tol-d` (diameter);
  patterns compare count, diameter and centre-to-centre distances; outline compares size. Exit `2` = a required
  feature is missing or moved.

## `engineer-anything/scripts/split.py`

```bash
split.py part.step [--bed 180 180 180 | --profile PROJECT] [--joint tab|dovetail|pins] [--axis auto|x|y]     [--at MM] [--splice-zone MIN MAX] [--gap 0.2] [--size M3] [--tab-thickness 4] [--tab-length 16] [--out DIR]
```

Splits a part (print orientation, Z up) that exceeds the build volume with one vertical cut. Feasible positions
keep every piece plus the joint inside the bed; positions whose cut **or joint** would hit a vertical hole are
rejected; the rest are ranked by `--splice-zone` (where another part bridges the joint), smallest cross-section,
then balance. Each rail of the cross-section gets a support-free joint:

- `tab`: vertical tab into a through-slot, horizontal cross screw in a 45° teardrop hole, flat-top hex nut pocket;
- `dovetail`: in-plane dovetail key over the rail height;
- `pins`: horizontal dowel holes (teardrop), ISO 2338 pins in the BOM.

Rule: never a half-lap whose upper layer floats above the bed. Outputs per piece STEP, STL and a printability
report (WP4), plus `bom-fasteners.json` and `split-report.json` (overlap must be 0 mm³, minimum distance between
pieces = `--gap`, at least one rail carries a joint (`rails_joined`; `--allow-butt` accepts butt joints only)). Exit `2` if a check fails. Python API: `split.split_part(part, bed, joint=..., ...)`.

## `scripts/preview.py` (lightweight renderer)

```bash
preview.py OUT.png A.stl [B.step ...] [--views iso,top,front,right] [--size 900 700] [--explode 0.6] [--dims]     [--colors "#4c78a8,#f58518"] [--separate] [--title TEXT]
critique.py contact-sheet OUT.png --mesh A.stl --mesh B.stl [--views iso,top,front,right] [--explode 0.5]
```

numpy z-buffer renderer with edges; no Blender, OpenGL or GPU. One sheet (2 columns) or one PNG per view
(`--separate`). Prints JSON: files, renderer and per view `frame`, `pixels_covered`, `visible_pixels_per_part`
and, with `--dims`, `dimensions_mm`. A part with 0 visible pixels in a view is fully hidden there. Python API:
`preview.render(meshes, view, size, explode=, dims=, face_colors=)` returns `(PIL image, info)`;
`preview.project(points, preview.camera(view), info["frame"])` maps world points to pixels for overlays.
`contact-sheet` with `--mesh` uses this renderer when Blender is not involved; positional images are optional.

## `scripts/blender_studio.py --scene` (product renderings)

```bash
blender_studio.py --scene scene.json --output-dir DIR [--quality draft|final] [--shots hero,open,...]
                  [--width PX] [--samples N] [--device auto|cpu|gpu] [--checks-only] [--skip-draft-check]
render_scene.py scene.json        # validate a scene without Blender, print fastener counts
```

Presentation renderings in Cycles from a scene file (parts, material presets, explosion offsets, helper bodies,
labels, shots `hero`, `open`, `exploded`, `detail`, `print-beds`). Screws, nuts and inserts are built from
`assets/fasteners.json` at the placements that `cad_features` recorded with the holes (`BOM.write_json` →
`placements`). Runs from any Python: without `bpy` it re-launches in the render venv (`setup --profile render`).
`draft` (default): 700 px, 12 samples, `DIR/draft/contact_sheet.png`; `final`: 2200 px, 128 samples, refused
unless `DIR/draft/render_report.json` passed for the identical scene (hash of scene and input files).
`render_report.json`: fastener counts vs BOM, per-fastener hole-axis/seating check, per shot crop margin,
focus visibility, floating parts, interpenetrations, clipped fraction, background colour cast, estimated bodies,
disclaimer. Exit `0` pass, `2` a check failed (images still written), `1` usage/scene error. The legacy
`--input model.glb --mode pbr|clay|clay-wireframe` path is unchanged. Guide: `references/product-rendering.md`.

## `engineer-anything/scripts/checks.py`

Deterministic engineering calculators and artifact auditors (`0` = pass, `2` = engineering check failed, `1` = input/IO error).

| Subcommand | Purpose | Example |
| --- | --- | --- |
| `tolerance` | 1D worst-case & RSS tolerance stack-up | `checks.py tolerance tol.json` |
| `structural` | Euler-Bernoulli cantilever/simply-supported beam stress, shear, deflection & yield SF | `checks.py structural beam.json` |
| `thermal` | Steady-state thermal resistance stack ($T_j$, $T_{case}$, $T_{sink}$, margin) | `checks.py thermal therm.json` |
| `control-sim` | Discrete-time PID + plant closed-loop step-response simulator (overshoot, settling, steady-state error, anti-windup) | `checks.py control-sim pid.json` |
| `circuit` | Worst-case DC voltage divider, resistor power derating & IPC-2221 trace ampacity | `checks.py circuit cir.json` |
| `kicad-audit` | KiCad JSON ERC/DRC & XML netlist pin-parity verifier | `checks.py kicad-audit --erc e.json --drc d.json --netlist n.xml` |
| `gcode-audit` | FDM G-code layer count, Z max, extrusion moves & slicer metadata check | `checks.py gcode-audit part.gcode --min-layers 20` |
| `sla-audit` | Pure-stdlib `.sl1` ZIP+PNG decoder checking layer count, unsupported islands & sealed suction cavities | `checks.py sla-audit part.sl1` |
| `asset-audit` | Pure-stdlib `.glb` (glTF 2.0) & `.obj` auditor verifying poly budget, scale/pivot, normals, UVs & PBR materials | `checks.py asset-audit jet.glb --max-triangles 25000 --min-materials 5` |

---

## `engineer-anything/benchmarks/run.py`

```bash
python3 engineer-anything/benchmarks/run.py --output /tmp/ea-benchmarks-out
python3 engineer-anything/benchmarks/run.py --no-docker --output /tmp/ea-local
python3 engineer-anything/benchmarks/run.py --bench fea-3d-bracket --output /tmp/ea-fea
python3 engineer-anything/benchmarks/run.py --bench studio-spice-blender --output /tmp/ea-studio
python3 engineer-anything/benchmarks/run.py --bench carbon-drone-chassis --output /tmp/ea-drone
python3 engineer-anything/benchmarks/run.py --bench rust-safety-actuator --output /tmp/ea-rust
python3 engineer-anything/benchmarks/run.py --bench fdm-lid-display-mount --output /tmp/ea-lid
```

`fdm-lid-display-mount` (no Docker) runs the whole v3.1 FDM chain on synthetic data:

reference STL → `mesh_features` → parametric redesign with WP3 blocks → `preserve` → `fea.py` (SF ≥ 3) →
`split.py` (180³) → printability → `engineer.py package` → `validate`/`manifest`.

See `engineer-anything/benchmarks/fdm-lid-display-mount/README.md`.

---

## Phase-3 Solvers, Critique, PCB DFM, Evals & Read-Only Adapters

- **`scripts/fea_check.py`** — Real 3D linear-elasticity FEM (`Gmsh` STEP meshing + `SciPy` sparse solve + reaction equilibrium + `--convergence` 2× mesh refinement)
- **`scripts/spice_check.py`** — Real `ngspice` DC/AC/transient batch simulator & JSON assertion verifier
- **`scripts/critique.py`** — Automated FDM/CGI mesh DFM critic (`mesh`), 2×2 labeled multi-view image stitcher (`contact-sheet`, renders meshes itself with `--mesh`), and adversarial Maker-Checker JSON review-contract validator (`review-contract`)
- **`scripts/pcb_review.py`** — Pure-stdlib `.kicad_pcb` manufacturing DFM auditor (minimum trace width, via/THT drill & annular ring, board-edge copper clearance, silkscreen-over-pad)
- **`scripts/eval_skills.py`** — Cross-client Agent-Skills frontmatter token-budget audit (~903 discovery tokens across 11 skills), progressive-disclosure body line limits, and bilingual EN/DE prompt-routing evaluator
- **`scripts/cad_features.py`** — Reusable parametric `build123d` feature & COTS keepout primitives
- **`scripts/drawing.py`** — Deterministic OCCT HLR ISO 2D multi-view SVG technical drawing generator (v2: true bbox-centred orthographic views, ISO 5455 scale on A3, first/third-angle layouts, hatched `--section AXIS=POS`, centerlines, hole callouts that exclude bosses, `--date`/`SOURCE_DATE_EPOCH` for byte-identical rebuilds)
- **`scripts/dxf_audit.py`** — CNC/laser/waterjet DXF DFM auditor (`--process`, `--thickness`, `--min-tool-radius`, `--min-drill`, `--min-hole-ratio`): units, closed LINE/ARC/polyline contours, duplicates, nesting, internal corners, cutter-radius arcs, hole limits. Exit `0` pass/warn, `2` block, `1` unreadable
- **`scripts/blender_studio.py`** — Headless Blender `bpy` Cycles 3-point studio render (`pbr`/`clay`/`clay-wireframe`), bmesh topology audit & `.glb`/`.usdc` export; `--scene` product renderings (see above)
- **`scripts/adapters/fetch_pbr.py`** — Read-only Poly Haven CC0 API search & SHA-256 verified downloader
- **`scripts/adapters/fetch_eda_part.py`** — Read-only `easyeda2kicad` wrapper & `.kicad_mod` footprint geometry/courtyard/silkscreen sanity auditor
- **`scripts/adapters/quote_parts.py`** — Read-only BOM lifecycle (`NRND`/`EOL`) & stock risk normalizer emitting `engineer.py cost`-ready JSON

---

## Phase-5 Universal Runtime, Semantic EDA, ICD, HIL & Continuous Expansion Modules

- **`scripts/capability_runtime.py`** — Unified Capability Registry validator (`validate-registry`), capability query (`list`), bilingual context-aware prompt router (`route`), host/venv/container environment & DAG fallback resolver (`env`), and `adapter-result-v1` contract helper
- **`scripts/eda/sch_audit.py`** — Pure-stdlib semantic `.kicad_sch` (S-expression) and `design.json` analyzer (power rails, adjustable regulator feedback dividers, USB-C 5.1k CC pull-downs, I2C pull-ups, IC decoupling, RC filters, crystal load caps, BOM/MPN hygiene)
- **`scripts/icd_check.py`** — Cross-disciplinary `interfaces.json` validator (`--stage`, `--design`, `--layout`, `--pcb-interface`): coordinate frames, 3D AABB keepout collisions, voltage-domain mismatches, I2C 7-bit address collisions, MCU pin-mux conflicts, watchdog/heartbeat ratios, and anti-placeholder gates
- **`scripts/adapters/hil_link.py`** — Policy-gated Embedded HIL/simulator/logic-capture adapter (`discover`, `preflight`, `verify-log`, `verify-capture`, and `--authorize`-gated `flash`/`reset`/`erase` with JSONL audit log, exit `3` on refusal)
- **`scripts/ecosystem_pipeline.py`** — Continuous ecosystem expansion CLI (`audit`, `check-candidate`, `scan-untrusted`, `score`)
- **`scripts/eval_ecosystem.py`** — End-to-end comparative benchmark measuring routing accuracy (v3 vs v4), progressive-disclosure token savings, host fallback coverage, 14-case defect detection (TPR/FPR), and deterministic latency

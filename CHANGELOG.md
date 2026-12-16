# Changelog

All notable changes to **EngineerAnything** are documented in this file.

## [6.0.0] — unreleased (lean rewrite)

A blind A/B benchmark (`benchmark/`) found no measurable quality gain from the 11-skill system over a plain agent,
at 30–100 % more cost. The failures that did occur were measuring slips, not knowledge gaps. v6 keeps only what
targets them.

### Added
- `engineering-check` skill: a short workflow (requirements as numbers, build, measure the delivered files, report)
  and `scripts/check.py` with `info`, `holes`, `align`, `clearance`, `wall`, `diff --register` and `fem`.
  `scripts/coupon.py` writes a printer calibration piece. `templates/CLAUDE.md` holds the project's workshop values.
- `benchmark/`: the A/B harness (`ab_run.py`, `trigger_probe.py`), six graded tasks with reference and broken
  solutions, `validate_graders.py`, and the v5 reports.
- CI runs the `check.py` tests and validates every grader.

### Removed
- All v5 skills (`engineer-anything` and its 10 companion skills), their scripts, catalogs, benchmarks, container
  workflow and docs. They stay available at tag `v5-final`.

## [5.0.0 follow-up fixes] — merged after 5.0.0, included in `v5-final`

### Fixed
- `compose` could report `pass` while a stage was failing: after `--set` or `--changed`, stages outside the change-impact
  cone were skipped and counted as passed, although no earlier result is stored. Every run now validates all stages.
  `impact.affected_stages` stays as information; `skipped_stages`, `stages_skipped`, `selective_savings_pct` and the
  `selective-revalidation` mode are removed.

### Removed
- The bracket, heatsink and battery/buck "improvement" percentages published with 5.0.0. Their baselines were
  hand-written starting points in `eval_v5_independent.py`, not results of an agent, a person or an earlier version.
  The evaluation now reports only the optimum found (`mdo_benchmarks`, formerly `three_way_mdo_benchmarks`).

## [5.0.0] — 2026-12-04 (Engineering Depth, Cross-Discipline Composition & MDO Optimization)

The skill version in `engineer-anything/SKILL.md` goes from `3.1.0` to `5.0.0`. This release is built on top of
everything merged through PR #15 (WP1–WP10, `fdm-lid-display-mount` benchmark, product renderings below).

### Added
- **Absorbed Underserved Engineering Domain Solvers (`scripts/domains/`):**
  - `power_battery.py`: `Ns x Np` battery pack sizing (C-rate, ESR peak voltage sag, Peukert runtime, $I^2R$ heat, Wh/kg) and synchronous DC-DC buck converter sizing (inductor saturation margin, C+ESR ripple, loss breakdown, efficiency, $T_j$).
  - `thermo_fluids.py`: Exact Churchill Darcy-Weisbach pipe/duct flow pressure drop & shaft power, plus finned heatsink natural/forced convection + radiation solver ($R_{sa}$, fin efficiency, $T_j$ margin, $\Delta P$, mass).
  - `optics_imaging.py`: Multi-element paraxial ABCD ray-transfer matrix tracer (EFL, BFL) and camera/sensor imaging budget (FOV, mm/px, Nyquist vs. Rayleigh Airy diffraction limit, Depth of Field).
  - `metrology_qa.py`: SPC capability ($C_p$, $C_{pk}$, DPMO, Western Electric run rules), ISO 286-1/-2 hole/shaft fit calculator (`H5–H11` × `f/g/h/js/k/m/n/p`), and pure-stdlib Jacobi PCA 3D GD&T flatness auditor.
  - `hdl_audit.py`: Pure-stdlib static Verilog/SystemVerilog synthesis linter (blocking in sequential, non-blocking in combinational, inferred latches, multi-driven signals, non-synthesizable delays, optional `--verilator`).
- **Cross-Discipline Composition (`scripts/compose_runtime.py` + `assets/compositions/`):**
  - AST-whitelisted safe constraint propagation across coupled disciplines, transitive artifact/discipline impact cones, and 3 reusable product compositions (`electric_actuator_drive.json`, `smart_vision_camera.json`, `autonomous_sensor_node.json`).
- **Multidisciplinary Design Optimization & Sensitivity (`scripts/mdo_optimizer.py`):**
  - Seeded Latin Hypercube DoE, constraint filtering with honest infeasibility reporting, exact non-dominated Pareto front extraction, TOPSIS compromise ranking, local pattern refinement, normalized OAT sensitivity elasticities, and weighted TOPSIS trade studies.
- **Unified CLI Integration (`engineer.py`):** Added `compose` and `optimize` subcommands.
- **Light default design language** (`references/design-language.md`): one calm volume, one radius family,
  intentional seams, uniform visible fasteners, functional texture, one accent colour, sparse technical labels,
  translated into FDM/CNC limits. Applies only without a style brief; linked from `systems-industrial-design`,
  `parametric-cad` and the product-rendering look. New render materials `aluminium-blasted` and `powder-coat`.
- **Deep Ecosystem Intelligence & Independent Held-Out Benchmarks:**
  - Expanded `ecosystem_evaluations.json` (21 → **39** projects), `tools.json` (97 → **113** tools), and `capabilities.json` (45 → **58** capabilities, 38 verified-stdlib, 96.55% effective host coverage).
  - Added `scripts/eval_v5_independent.py` (20 unseen held-out prompts: 100% recall / 90.62% precision / 95.08% F1 / 100% capability recall / 68.59% token savings; MDO runs on three sizing problems; 12/12 composition/domain defect checks; honest infeasible-problem experiment).
  - Added `tests/test_v5_absorption.py` and `docs/v5-absorption-report.md`.

---

## [4.0.0] — 2026-12-04 (Universal Capability Architecture & Ecosystem Consolidation)

### Added
- **Universal Capability Registry & Runtime:** `assets/capabilities.json`, `scripts/capability_runtime.py` (`adapter-result-v1`, word-boundary bilingual routing, acyclic fallback DAGs, progressive disclosure), and `engineer.py capabilities` / `route` subcommands.
- **Consolidated High-Value Capabilities:** `scripts/eda/sch_audit.py` (semantic `.kicad_sch` / `design.json` power-tree, USB-C CC, I2C pull-up, decoupling, RC/crystal & BOM auditor), `scripts/pcb_review.py` v2 (fab profiles & multi-regime DFM), `scripts/icd_check.py` (cross-disciplinary `interfaces.json` validator), `scripts/adapters/hil_link.py` (policy-gated Embedded HIL/simulator/capture adapter), and optional MCP templates (`embedded-hil.mcp.json`, `code-eda.mcp.json`).
- **Continuous Ecosystem Expansion Pipeline:** `scripts/ecosystem_pipeline.py` (`audit`, `check-candidate`, `scan-untrusted`, `score`), `assets/ecosystem_evaluations.json`, `references/ecosystem-expansion.md`, `scripts/eval_ecosystem.py`, `tests/test_phase5_ecosystem.py`, and `docs/ecosystem-report.md`.

### Changed
- The capability router (`capability_runtime.route_request`) also carries the v3.1 FDM and product-rendering
  signals (STL/mount/printer/build volume, renderings/exploded view/product image); `eval_skills.py` keeps the
  FDM + render prompts and the 993-token discovery budget and additionally requires precision ≥ 0.95.
- `engineer.py doctor`/`discover` merge both environment views: the resolved CAD/render venvs from `cad_env`
  and the capability runtime's host/venv package scan.

### Fixed
- Added `timeout=5` to `docker image inspect` in `benchmarks/run.py` and `tests/test_benchmarks.py` to prevent hangs when Docker is installed but stopped.
- Eliminated v3 router substring false positives (`"ble"` in `"blender"`/`"cable"`, `"cad"` in `"kicad"`).

---

## Product renderings (PR #15, shipped with 5.0.0)

### Added
- **`blender_studio.py --scene scene.json`:** product renderings from a scene file (parts with material preset,
  colour per group, position, explosion offset; helper bodies; labels; shots with view angle, focal length,
  focus, margin). Shot presets `hero`, `open` (without cover parts and their screws), `exploded`, `detail`,
  `print-beds`. Tested look (Cycles, `Standard`, exposure −0.4, 3 suns, matte floor under the lowest part,
  85–110 mm, `camera_fit_coords`, sharp edges from 32°) in `scripts/render_scene.py` (stdlib: schema, presets,
  fastener data, BOM count check) and `scripts/product_render.py` (bpy).
- **Fasteners from the CAD:** screws, nuts and heat-set inserts are generated from `assets/fasteners.json`
  (new `key_af` socket sizes) at the positions recorded by `cad_features` (`BOM.placements`,
  `BOM.part(name, offset)`, `place=`; `countersink`/`counterbore` take `axis="+z"` for screws from below;
  `record_screw(at=...)`). Checks per fastener: axis free of material, hole wall around it, head/nut seated.
- **Binding draft → final workflow:** draft (700 px, 12 samples) with contact sheet and `render_report.json`
  (crop, focus visibility, floating, interpenetration, clipping, background colour cast, fastener count vs BOM,
  estimated bodies, disclaimer); `--quality final` (2200 px, 128 samples) only after a passing draft of the
  identical scene; `--checks-only`; scene `look` overrides (exposure, world, suns, floor).
- **`engineer.py setup --profile render`:** separate venv with Python 3.11 + `bpy==4.5.*` (no system Blender);
  `cad_env.resolve_render_python()` (`EA_RENDER_PYTHON` → `~/.engineer-anything/render-venv`); `doctor` reports
  `render_python`.
- `assets/examples/render-demo/` (invented 3-part assembly, 8 fasteners, one command for all five shots),
  `references/product-rendering.md`, routing evals ("bessere Renderings", "Explosionsansicht",
  "Produktbild vom Bauteil"), `tests/test_product_render.py` (bpy tests skip without the render venv).

### Changed
- `cgi-3d-assets` and `parametric-cad`: diagnosis → `preview.py`, presentation → studio.
- Fastener BOM JSON gains `placements`. `blender_studio.py --samples` defaults to the quality preset for `--scene`
  (still 32 for `--input`).

## [Skill 3.1.0] — 2026-12-02 — universal, cross-platform, FDM-ready

The skill version in `engineer-anything/SKILL.md` goes from `3.0.0` to `3.1.0`. The repository headings
`[3.1.0]`–`[3.4.0]` below are earlier phase releases that did not change the skill metadata version.

### Added
- **WP1 – cross-platform setup:** `scripts/cad_env.py` (stdlib) with `resolve_cad_python()`:
  `HARDWARE_CAD_PYTHON` → `~/.engineer-anything/venv` → legacy `/tmp/hardware-engineering-venv` → `sys.executable`,
  with `Scripts\python.exe` on Windows and `bin/python` elsewhere.
- **`engineer.py setup [--profile cad|sim|all] [--apply]`:** creates a Python 3.12 venv with `uv` (fallback `venv` + `pip`),
  installs the pinned `requirements-cad.txt`, verifies every import, and prints the `setx`/`export` command for
  `HARDWARE_CAD_PYTHON`. Dry-run by default.
- `requirements-cad.txt`: `shapely`, `networkx`, `gmsh` (Python API) and `pillow` pinned.
- **WP2 – general linear FEM `scripts/fea.py`:** STEP (gmsh OCC) or STL (`classifySurfaces`) input; meshing in a
  child process with a timeout and a clear "closed volume model needed" error; supports and loads through selectors
  (`cylinder_wall`, `annulus`, `face_x|y|z`, `box`, `nodes_near_point`, unions, `exclude`) in a JSON/YAML load file;
  force and moment load cases solved with one factorisation; quadratic Tet10 by default (Euler–Bernoulli cantilever
  within 0.2 %), Tet4 on request; outputs per case displacement, von Mises p99.5/max, tension across layers p99.5,
  safety factors against material and layer adhesion, reactions, equilibrium error; `--convergence`,
  `--compare a.step b.step ...` (variant table with mass), `--output`.
- **`assets/materials.json`:** PLA, PETG, ASA, ABS, PA-CF, Al-6061-T6, Steel-S235 with E, ν, strength, layer-adhesion
  factor, glass transition, density, slicer hints and source. Template load file `assets/fea/bracket-two-patterns.loads.json`.
- `tests/test_fea.py` (9 tests): cantilever vs Euler–Bernoulli < 5 %, 3-case plate with holes (~40k Tet4) < 30 s,
  equilibrium < 1e-6, selectors, presets, variants, singular supports, Tet10 MSH parser, wrapper contract, STL input.
- **WP3 – fastener and FDM building blocks:** `assets/fasteners.json` (ISO 273, ISO 4762, DIN 7991/965, ISO 7380,
  DIN 934/985, Ruthex, standard lengths, M2–M6); `scripts/fdm_rules.py` (stdlib: walls as n × line width, layer
  snapping, 45° chamfer, bridge/overhang limits, `screw_length` with reasoning); `cad_features.py` gains
  `clearance_hole`, `nut_trap` (side slot, bridge check), `countersink`, `counterbore`, `rounded_union` (pre-checks
  islands and gaps < 2r) and a `FastenerBOM` that every block fills. Example `assets/examples/plate_nut_traps.py`,
  STL fixtures + `tests/test_cad_blocks.py` (11 tests; measured diameters vs catalogue).
- **WP4 – `critique.py printability`** (`scripts/printability.py`): per-layer islands (blocking), one-sided floating
  overhangs (blocking above 2 mm), bridges with span measured between anchors (warning above 10 mm), steep sloped
  overhangs, thin walls < 2 lines, bed contact, build-volume fit with rotation about Z, volume and solid mass; JSON
  plus optional PNG; profile from `interfaces.json`. Fixtures (floating half-lap, 4×36 mm rib over a window,
  nut trap, 45° ledge) and `tests/test_printability.py` (5 tests).
- **WP5 – `scripts/mesh_features.py`:** `analyse` (bodies, Z levels, steps, round holes with chord-bias-free circle
  fit, depth/through/blind, rectangular and free hole patterns with pitch, c-c distances and symmetry, outline and
  corner radius, sections) and `preserve --reference --candidate --features holes,patterns,outline` (exit 2 on a
  missing/moved feature). Fixtures with design truth; `tests/test_mesh_features.py` (holes within ±0.02 mm, a 0.2 mm
  shift fails).
- **WP6 – `scripts/split.py`:** splits oversized parts with one vertical cut. The cut position avoids holes in the
  cut and joint zone and prefers a splice zone, then the smallest section. Every rail gets a support-free joint
  (vertical tab + cross screw in a teardrop hole + flat-top nut pocket, in-plane dovetail, or dowel pins), then
  both pieces run through WP4, overlap = 0 and gap = `--gap` are verified, and the hardware goes into
  `bom-fasteners.json`. A 240×170 mm frame splits for a 180³ printer with both pieces passing (`tests/test_split.py`).
- **WP7 – machine and material profile:** `interfaces.json` → `fabrication.fdm` (`bed_mm`, `nozzle_mm`,
  `line_width_mm`, `layer_mm`, `material`, `max_bridge_mm`, `overhang_deg`, `confirmed`). `engineer.py init` writes it
  for additive projects (`--bed/--nozzle/--line-width/--layer/--material/...`; defaults are marked unconfirmed) and
  `validate` runs a stdlib build-volume gate over the print STLs (exit 2 + `gate_failures`). `fea.py --profile`,
  `printability` and `split.py` read the same profile. `tools.json`: verified winget IDs for PrusaSlicer,
  OrcaSlicer, Blender, KiCad and gmsh, scoop `extras/` names, default Windows/macOS install paths (globs).
  `tests/test_fdm_profile.py`.
- **WP8 – `scripts/preview.py`:** lightweight renderer without Blender or a GPU (numpy z-buffer, vectorised
  barycentric rasterizer, image-space silhouette/crease/depth-step edges, 2× supersampling). Views
  `iso/top/bottom/front/back/right/left`, exploded view (`--explode`), overall dimension overlay (`--dims`),
  per-part colours and per-face colours, JSON with visible pixels per part. `critique.py contact-sheet --mesh A.stl
  --mesh B.stl` renders through it (no Blender needed), and the `printability --png` evidence now uses it (orange
  overhang faces, projected finding markers). `tests/test_preview.py`: 4 parts on a large base plate render
  without occlusion errors (hidden from below, rear parts hidden in the front view).
- **WP9 – `engineer.py package`** (`scripts/package.py`, stdlib): one command builds
  `deliverables/<name>-v<rev>/` with:
  - `1_print_STL` (numbered, print-oriented, bed face and build volume checked), `2_CAD_STEP` and `3_source`;
  - `print-settings.ini` from the printer/material profile;
  - a README in `--lang de|en` with the slicer settings, a screw/nut/insert list merged from every
    `bom-fasteners.json`, an assembly-order scaffold, weight per part (solid and estimated print) and open
    assumptions;
  - `package.json` evidence with hashes.

  `--slice` runs PrusaSlicer and `gcode-audit`; gate failures exit 2. Covered by `tests/test_package.py`.
- **WP10 – skill texts and routing:** new `engineer-anything/references/fdm-design-rules.md`, covering:
  - load-path thinking;
  - screws along Z so preload compresses the layers;
  - wall = n × line width, 45° chamfers, teardrops, bridge limits;
  - printable split joints (no floating half-laps);
  - when to ask (e.g. installation depth for "flush");
  - required features proven with `mesh_features preserve`;
  - the full evidence chain from `setup` to `package`.

  Related changes:
  - Short rules were added to `parametric-cad` and `additive-manufacturing`, and the FEM entry point to
    `engineering-simulation`.
  - Every domain skill ends with a pointer to the master gates (`validate`, `manifest`).
  - `eval_skills.py` has 8 new DE/EN prompts ("STL verbessern", "Halterung zu groß für den Drucker", "Monitor im
    Kofferdeckel", "FEM-Vergleich von Varianten") that must route to parametric-cad + additive-manufacturing
    (+ engineering-simulation for FEM).
  - The discovery budget is now a hard check (≤ 993 tokens = v3.0 baseline 903 + 10 %; currently 932).
  - `tests/test_skill_texts.py`.
- **Benchmark `fdm-lid-display-mount`** (no Docker, synthetic dimensions) runs the whole chain on a reference
  plate with two hole patterns:
  1. features are read (WP5);
  2. the part is rebuilt parametrically with nut traps and counterbores (WP3);
  3. the hole patterns are proven preserved;
  4. FEM is run on 4 load cases, with SF ≥ 3 (min 10.8; WP2);
  5. the part is split with dovetails for a 180³ printer (WP6);
  6. both pieces get 0 blocking printability findings (WP4);
  7. the package is built with the screw list (WP9);
  8. `validate` passes with the `fdm` gate, and `manifest` is checked.
- `split.py` now fails (`rails_joined`) when every rail falls back to a butt joint, so the pieces are not left
  unconnected. `--allow-butt` accepts that case on purpose.
- `tests/test_cad_env.py`: path resolution on `win32`/`darwin`/`linux` (mocked `sys.platform`), setup planning, doctor.

### Changed
- `doctor`/`discover` read package versions **in the resolved CAD interpreter** (subprocess), so a separate venv is
  no longer reported as missing. `doctor` adds `cad_python` and warns when the interpreter is Python ≥ 3.13 without build123d.
- Readiness: `additive-manufacturing` needs `mesh-check` + `slice`; `engineering-simulation` needs `scientific-python` + `fea`.
- `tools.json`: `gmsh` is detected via its `gmsh` Python distribution.
- `fea_check.py` meshes through the gmsh Python API and only falls back to the `gmsh` executable; it is now a thin
  wrapper over `fea.py` (same CLI and JSON keys, Tet4 by default).
- `requirements-cad.txt` pins `pyamg` (optional AMG solver for large FEM models).
- `benchmarks/run.py` and the tests use `cad_env` instead of `/tmp/.../bin/python`.
- `sync`/`install` fall back to a directory junction on Windows when symlinks need admin rights.
- CI installs the extra X/GLU libraries the gmsh wheel needs on Linux.
- `embedded-control-system` benchmark names its host test binary `test_pid.exe` on Windows, so the no-Docker
  benchmarks run on Windows too (the Rust benchmark still needs the MSVC Build Tools linker there).

---

## [3.4.0] — 2026-12-01 (Phase 4D: Gated printer-host integration)

### Added
- **`scripts/adapters/printer_link.py`:** stdlib client for OctoPrint, Moonraker (Klipper) and PrusaLink.
  - Read-only actions: `status`, `files`, `preflight`. Preflight is gcode-audit plus a bed-envelope check and rejects relative XYZ moves.
  - Write actions (`upload [--start]`, `cancel`) send nothing unless all gates pass: `--authorize`, a passing preflight, a ready printer for starts, and a verified host write path.
  - Every write is appended to a JSONL audit log with the file sha256 and the authorization text. API keys come only from environment variables and are never logged.
- **`benchmarks/Dockerfile.printers` + `benchmarks/printers/`:** real OctoPrint 2.0.2 with its bundled Virtual Printer, and real Moonraker v0.9.3 without Klipper. Both run as a non-root user, with throwaway state and localhost-only ports.
- **`benchmarks/printers/verify_printers.py`:** 12 end-to-end checks against those services:
  - OctoPrint: authorized upload + start reaches Printing; start is refused while busy; cancel works.
  - Moonraker: a wrong key gets 401; Moonraker parses PrusaSlicer metadata; start is refused while Klipper is not ready.
  - The audit log never contains a key.
  - It runs in `containers.yml` on the #15 enclosure G-code.
- **`tests/test_phase4d_printers.py`** (8 tests, local fake host): no request is sent when a gate refuses; multipart wire format; key header; the Klipper interlock; bed/relative-move preflight.

### Changed
- `tools.json`: `octoprint` and `moonraker` are now **verified**, with explicit limits: Virtual Printer only, and no live Klipper. `prusa-link` stays untested. Runtime-verified tools: **18 / 77**.
- `additive-manufacturing` skill: authorized jobs are dispatched only through `printer_link.py`.
- Test suite: **58 / 58**.

---

## [3.3.0] — 2026-12-01 (Phase 4C: CI with CAD environment and container benchmarks)

### Added
- **`engineer-anything/requirements-cad.txt`:** pinned CAD/CGI Python stack (build123d 0.13.0 / OCCT, trimesh, matplotlib, pygltflib, ezdxf, NumPy, SciPy). Verified to install and run the suite on `linux/amd64` Python 3.12.
- **`ci.yml` job `cad`:** installs the pinned stack plus the OCCT runtime libraries. It then runs the full unittest suite, so the drawing/DXF tests no longer skip in CI and the 10 no-Docker benchmarks run end to end (Node.js, clang and cargo come from the runner). Benchmark evidence is uploaded as an artifact.
- **`containers.yml`:** builds the Studio and Firmware/EDA images on x86_64 and runs all 15 benchmarks with clean-rebuild reproducibility checks. It runs on manual dispatch, weekly, and on changes to the Dockerfiles, `scripts/eda` or `benchmarks/mcu_node`. Fab/hardware/enclosure evidence is uploaded.
- `tests/test_benchmarks.py` honours `EA_BENCH_OUTPUT` so CI can keep the generated evidence.

### Changed
- PR CI now triggers for any base branch, so stacked phase PRs are tested.

---

## [3.2.0] — 2026-12-01 (Phase 4B: MCU Hybrid Device, Schematic-to-Fab Pipeline, Firmware HIL)

### Added
- **Generated-board pipeline (`engineer-anything/scripts/eda/`):**
  - `sch_gen.py`: JSON design → editable KiCad 9 schematic, with power symbols, PWR_FLAGs and explicit no-connects.
  - `pcb_gen.py`: netlist + layout JSON → board. Covers outline/slots, keepout bands, netclasses, KIID-linked footprints, pin/pad and edge-connector checks, and locked pad-escape stubs.
  - `route.py`: Freerouting DSN/SES round trip in separate pcbnew processes. Neck-down tracks are widened, GND is poured (SMD solid, THT thermal) and DRC-reported debris is removed. Each attempt is scored by KiCad DRC.
  - `pcb_text.py`: text-level edits plus `canonicalize()` and `permute_dsn()`, which make the board deterministic.
  - Guide: `references/pcb-pipeline.md`.
- **`benchmarks/Dockerfile.firmware`:** KiCad 9.0.2, Freerouting 2.5.0 JAR on OpenJDK 25, PlatformIO 6.2 (ststm32@20.0.0, pinned GCC 12.3.1), Renode 1.17.0 with a warmed SVD cache. All offline.
- **Benchmark `#15 mcu-env-node` (EA-ENV-01).** An STM32F411CEU6 + SHT45 environmental monitor with USB-C 5 V in, a PTC fuse, a SMAJ5.0A TVS and an AP2112K LDO:
  - Board: 32 parts on 50×32 mm, with the sensor on a slot-isolated tongue. ERC 0; DRC 0 violations / 0 unconnected / 0 schematic parity.
  - Fab package: Gerbers, drill, CPL, BOM and STEP.
  - Firmware: bare-metal (3716 B flash). Host tests run plain and under ASan/UBSan. A Renode Robot suite passes 5/5, using a byte-accurate, fault-injecting SHT4x model (`EA_SHT4x.cs`).
  - Enclosure: PETG, generated from the routed board's `interface.json` (`enclosure.py`). It has a clamp-screw stack, a baffled vented sensor chamber and a flexure key. 0 mm³ collisions, sliced.
  - Reproducibility: a clean rebuild must reproduce the `.kicad_pcb` and the firmware `.bin` byte for byte.
- **`tests/test_phase4b_eda.py`** (10 tests): canonicalization, DSN permutation, track width/uuid edits, the s-expression round trip, design/layout contracts, and the firmware host suite.

### Changed
- `tools.json`: `freerouting`, `platformio` and `renode` are now **verified**, each with recorded limitations. `kicad` has a second validated environment. Runtime-verified tools: **16 / 77**.
- `benchmarks/run.py`: `docker_run(..., hostname=)` (Java/log4j under `--network none`). The end-to-end test includes #15 when the firmware image exists.
- Test suite: **50 / 50**. Benchmarks: **15 / 15** passing.

### Honesty notes
- #15 procurement carries real MPNs from the KiCad BOM and **no prices**. The `cost`/`availability` gates, REQ-006 (landed cost) and REQ-007 (±0.5 °C bench accuracy) stay **pending** until a live quote and a physical test exist.
- Enclosure clearances are checked against **assumed** component height envelopes (`layout.json`), because the image has no KiCad 3D models.

---

## [3.1.0] — 2026-12-01 (Phase 4A: Manufacturing Drawings & DXF DFM Audit)

### Added
- **`engineer-anything/scripts/dxf_audit.py`:** CNC / laser / waterjet DXF auditor (`ezdxf`). Checks units, closed contours (LWPOLYLINE and chained LINE/ARC/open polylines via endpoint graph), duplicate stacked contours, profile/pocket nesting, unfilleted internal corners (orientation-independent), arcs under the cutter radius, process-specific hole limits (CNC drill vs. laser 1.0× / waterjet 1.5× thickness), and unaudited entities (SPLINE/ELLIPSE). Exit codes: `0` pass/warn, `2` block, `1` unreadable.
- **`drawing.py` v2:** hatched `--section AXIS=POS` view with cutting-plane line, ISO centerlines, grouped hole callouts with arrowed leaders, ISO 5455 scale snapping on A3, ISO zone border, true first-angle layout, `--date` / `SOURCE_DATE_EPOCH` for byte-identical rebuilds.
- **`tests/test_phase4_modules.py`:** 15 tests on fixtures with known ground truth (corner counts per winding, chained contours, open/unitless/duplicate files, laser vs. CNC rules, boss-vs-hole detection, section views, projection layouts, reproducibility). CI now installs `ezdxf` so the DXF tests actually run.

### Fixed
- **Oblique "orthographic" views:** build123d `project_to_viewport` aims at the centre of mass by default, which tilted every view of an asymmetric part and drew spurious side-wall edges (mounting plate: 101 → 66 visible edges). Views now aim at the bbox centre.
- **Missing hole callouts and centerlines:** OCCT HLR returns projected circles as split ELLIPSE fragments, so the v2 detector found none. Fragments are now circle-fitted and clustered, and convex pads/bosses are excluded by probing the solid.
- **Non-standard scales:** labels such as "1:1.24", computed with a 72 dpi constant instead of the real sheet ratio, are replaced by ISO 5455 scales, and orthographic views are drawn true to that scale.
- **Cutting-plane position:** the A-A line was drawn in model coordinates on a camera-centred view (Y=30 landed on the plate edge).
- **`carbon-drone-chassis` DXF:** it held only the 28 drill circles (no outer profile, so it could not be cut). It is now exported from the B-rep top face, and arm/body/motor-pad junctions have R1.5 fillets (≥ the R1.0 router bit).

### Changed
- Benchmarks `#7 cnc-mounting-plate`, `#11 fea-3d-bracket`, and `#13 carbon-drone-chassis` run `dxf_audit.py` and fail on any non-`pass` verdict. #11 adds a Section A-A drawing; #13 cross-checks the DXF hole count against the drawing hole count.
- Test suite: **40 / 40** (was 25). Benchmarks: **14 / 14** passing.

---

## [3.0.0] — 2026-12-01 (Phase 3 Complete: Studio Physics, Closed-Loop Critique, Read-Only Adapters & Evals)

### Added
- **Unified Studio Container (`engineer-anything/benchmarks/Dockerfile.studio`):** Reproducible Debian 13 container bundling pinned `KiCad 9.0.2`, `PrusaSlicer 2.9.2`, `Gmsh 4.13.1`, `ngspice 44.2`, `Blender 4.3.2`, `NumPy`, and `SciPy`.
- **Real Multi-Physics Solvers:**
  - `engineer-anything/scripts/fea_check.py`: True 3D linear-elasticity FEM (`Gmsh` STEP tetrahedral meshing + `SciPy` sparse solver + reaction equilibrium + automatic 2× mesh-convergence verification).
  - `engineer-anything/scripts/spice_check.py`: Real `ngspice` DC/AC/transient batch simulator and JSON assertion verifier.
- **Closed-Loop Critique & Maker-Checker Protocol:**
  - `engineer-anything/scripts/critique.py`: Automated FDM/CGI mesh DFM critic (`mesh`), 2×2 multi-view inspection contact-sheet generator (`contact-sheet`), and adversarial Maker-Checker JSON review-contract validator (`review-contract`).
  - `engineer-anything/references/maker-checker.md`: Provider-independent Maker-Checker defect schema and handoff workflow across Claude Code, Codex, Antigravity, Cursor, Gemini CLI, and T3 Code.
  - `engineer-anything/scripts/pcb_review.py`: Pure-stdlib `.kicad_pcb` manufacturing DFM auditor (trace width, drill/annular ring, board-edge copper clearance, silkscreen-over-pad).
- **3 Active Read-Only Ecosystem Adapters (`engineer-anything/scripts/adapters/`):**
  - `fetch_pbr.py`: Poly Haven CC0 public API search & SHA-256 verified HDRI/PBR downloader.
  - `fetch_eda_part.py`: `easyeda2kicad` wrapper & `.kicad_mod` footprint sanity auditor (pads, courtyard, silkscreen clearance).
  - `quote_parts.py`: BOM lifecycle (`NRND`/`EOL`) & stock risk normalizer emitting `engineer.py cost`-ready JSON.
- **Verified Reference Circuit Blocks (`engineer-anything/assets/circuits/`):** 1 kHz RC anti-aliasing filter (`ngspice`-verified `.cir` + `.spec.json`), USB-C 5V + ESD block, 3.3V LDO regulator block, and 1S LiPo charger/protection block.
- **4 Flagship Phase-3 Benchmarks (Benchmarks #11–#14, bringing total to 14 / 14 passing):**
  - `#11 fea-3d-bracket` (`Gmsh` + `SciPy` 3D FEM + 2× convergence + ISO 2D SVG + Maker-Checker)
  - `#12 studio-spice-blender` (headless `Blender 4.3.2` Cycles PBR studio render + `ngspice 44.2` filter verification)
  - `#13 carbon-drone-chassis` (135 mm 3K carbon multi-plate FPV quadcopter frame + TPU canopy + COTS motor/prop/FC keepouts + DXF + ISO SVG + FDM critique)
  - `#14 rust-safety-actuator` (zero-dependency Rust robotics actuator safety supervisor via `cargo test --offline` + `quote_parts.py` lifecycle/landed-cost audit)
- **Cross-Client Skill Eval Harness (`engineer-anything/scripts/eval_skills.py`):** Verifies Agent Skills frontmatter token budgets (~903 total discovery tokens across all 11 skills), progressive-disclosure line caps, and 100% bilingual (EN/DE) prompt routing recall — now executed in GitHub Actions CI.

### Changed
- Upgraded runtime-verified tool count in `engineer-anything/assets/tools.json` from **8 → 13 / 77** (adding `gmsh`, `scipy`, `ngspice`, `blender`, and `rust-cargo`), while strictly keeping untested integrations labeled `"documented; function untested"`.
- Fixed headless `Blender 4.3.2` Cycles rendering on arm64 Linux (`scene.cycles.use_denoising = False` when OpenImageDenoise is absent).
- Expanded automated test suite to **25 / 25 tests** covering specs, CLI, 9 stdlib auditors, Phase-3 modules, evals, and all 14 end-to-end benchmarks.

---

## [2.1.0] — Phase 2: Curated Ecosystem, Packaging DFM, ISO 2D Drawings & Blender Studio

### Added
- Machine-queryable ecosystem catalogs: `assets/resources.json` (22 COTS CAD, EDA, CGI, AI-3D & handbook libraries) and `assets/producers.json` (15 PCB/CNC/laser/carbon/3D-print fabs & distributors), queried via `engineer.py resources` and `engineer.py producers`.
- Enriched `assets/tools.json` (77 tools) with official `download_url` portals and `package_managers` commands (`brew`/`apt`/`winget`/`uv`/`npm`).
- Reusable CAD & visualization precision modules: `scripts/cad_features.py`, `scripts/drawing.py` (OCCT HLR ISO 2D multi-view vector SVG generator), and `scripts/blender_studio.py`.
- Packaging & critique references: `references/packaging-dfm.md`, `references/visual-critique.md`, `references/resources-ecosystem.md`.
- Benchmarks `#9 rugged-lora-enclosure` and `#10 aerodynamic-fan-duct` (10 / 10 passing).

---

## [2.0.0] — EngineerAnything Universal Modular Architecture

### Added
- Rebranded and generalized into **EngineerAnything**: 1 master orchestrator skill (`engineer-anything`) + 10 modular Agent-Skills-compliant domain skills (`parametric-cad`, `cgi-3d-assets`, `additive-manufacturing`, `subtractive-manufacturing`, `pcb-electronics`, `embedded-firmware`, `software-interfaces`, `engineering-simulation`, `robotics-mechatronics`, `systems-industrial-design`).
- Unified CLI `scripts/engineer.py` (`doctor`, `discover`, `sync`/`install`, `init`, `validate` with 22 quality gates, MOQ landed `cost`, SHA-256 `manifest`/`verify`).
- 9 pure-stdlib deterministic engineering auditors in `scripts/checks.py` (`tolerance`, `structural`, `thermal`, `control-sim`, `circuit`, `kicad-audit`, `gcode-audit`, `sla-audit`, `asset-audit`).
- Multi-client workspace sync supporting Codex, Claude Code, Cursor, Gemini CLI, Antigravity, and T3 Code plus starter MCP templates (`assets/mcp/`).
- Benchmarks `#6 cgi-fighter-jet`, `#7 cnc-mounting-plate`, and `#8 embedded-control-system` (8 / 8 passing).

---

## [1.0.0] — Initial Hardware Engineering Skill Baseline

### Added
- Initial `hardware-engineering` skill foundation, `build123d` + `KiCad` + `PrusaSlicer` workflows, and core Benchmarks `#1 fdm-bracket` through `#5 hybrid-enclosure`.

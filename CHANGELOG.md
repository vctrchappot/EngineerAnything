# Changelog

All notable changes to **EngineerAnything** are documented in this file.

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

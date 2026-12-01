# Phase 3 Roadmap — Autonomous Closed-Loop Mastery, Real Physics & Active Ecosystem

## Where we stand after Phase 1 & Phase 2

- **Phase 1 (Foundation & Universal Architecture):** 1 master skill (`engineer-anything`) + 10 modular domain skills, 22 quality gates, `interfaces.json` ICDs, 9 stdlib engineering auditors (`checks.py`), MOQ landed costing, SHA-256 release manifests, multi-client sync.
- **Phase 2 (Curated Ecosystem & Precision Modules):** Machine-queryable registries (`tools.json` · 77 tools, `resources.json` · 22 libraries/handbooks, `producers.json` · 15 fabs/distributors), reusable `cad_features.py` (heat-set inserts, Parker O-rings, swelled LiPo keepouts, USB-C/SMA cutouts, Noctua flanges, S-curve lofted ducts), OCCT HLR ISO 2D multi-view SVG generator (`drawing.py`), headless `blender_studio.py`, and **10 / 10 passing benchmarks** (8 runtime-verified tools).

## Remaining bottlenecks limiting production fidelity

1. **Passive catalogs vs. active read-only data adapters:** Agents can query URLs for Poly Haven, `easyeda2kicad`, DigiKey/Mouser/Octopart, and COTS STEPs, but cannot yet invoke standardized read-only fetchers with automatic sanity checks.
2. **8 / 77 runtime-verified tools:** Heavy solvers and DCC engines (`Blender`, `Gmsh`, `CalculiX`, `ngspice`, `kicad-packages3d`, `Freerouting`, `PlatformIO`/`Renode`) are documented, not yet unified in one reproducible studio container and verified against real multi-physics benchmarks.
3. **Manual visual critique vs. automated closed-loop evaluation:** Visual review catches real flaws (swapped camera projections, awkward silhouettes, seam glitches), but lacks an automated multi-view contact-sheet + quantitative DFM/topology scoring harness (`PASS / WARN / BLOCK`).
4. **Single-agent pass vs. adversarial Maker-Checker review:** One agent designing and self-approving systematically misses blind spots in DFM, EMC/SI, thermal margins, and topology.
5. **Toy circuits vs. verified modular hardware sub-circuits:** Complex electronics (USB-C PD, buck/LDO power trees, LiPo chargers, MCU cores, RF frontends) should be composed from pre-verified schematic/layout blocks rather than wired from zero every time.

---

## Phase 3 Optimization Pillars

```mermaid
flowchart LR
    P3A["3A: Unified Studio Container (Blender + Gmsh/CalculiX + ngspice + KiCad 3D + Freerouting)"] --> P3B["3B: Automated Visual & DFM Critique Harness (critique.py)"]
    P3B --> P3C["3C: Active Read-Only Ecosystem Adapters & Verified Circuit Blocks"]
    P3C --> P3D["3D: Adversarial Maker-Checker Review & 4 Flagship Benchmarks"]
    P3D --> P3E["3E: Cross-Client E2E Eval Matrix & CI Release Automation"]
```

### Pillar 3A (Immediate Next Step): Reproducible Studio Container & Real Physics Verification
- Build `engineer-anything/benchmarks/Dockerfile.studio` bundling pinned versions of **Blender (headless Cycles/EEVEE)**, **Gmsh + CalculiX (`ccx`)**, **ngspice**, **KiCad + `kicad-packages3d`**, and **Freerouting**.
- Upgrade the registry from **8 → 15+ runtime-verified tools** with reproducible fixture scripts:
  - **3D FEA (`scripts/fea_check.py`):** STEP → `Gmsh` tetrahedral mesh → `CalculiX` von-Mises stress & deflection → automatic 2× mesh-convergence check vs. analytic Euler-Bernoulli baseline.
  - **Real SPICE (`scripts/spice_check.py`):** Netlist → `ngspice` DC/AC/transient corner sweep → quantitative pass/fail report.
  - **Populated 3D PCBA STEP:** Export KiCad boards *with actual 3D component models* (`--subst-models`) so enclosures verify clearances against real USB-C connectors, capacitors, encoders, and displays.

### Pillar 3B: Automated Quantitative + Visual Critique Harness (`scripts/critique.py`)
- Automatically assemble a standardized **multi-modal inspection contact sheet** (4-view shaded + wireframe + cutaway + ISO HLR drawing) and run pre-visual deterministic DFM/topology probes:
  - **Mechanical/Additive:** Raycast minimum wall thickness check (`trimesh`), overhang angle percentage (> 45° area fraction), sharp internal CNC corner detector in DXF, and tolerance-stack margin check.
  - **CGI/3D:** Quad/N-gon ratio, non-manifold edges, UV overlap & texel density spread, silhouette bounding ratios.
  - **Electronics:** Decoupling capacitor proximity, board-edge copper clearance, unrouted nets, silkscreen-over-pad checks.
- Emit a structured `critique-report.json` (`PASS / WARN / BLOCK`) that drives bounded `Build → Inspect → Patch` iterations (max 3–4 cycles) before promotion.

### Pillar 3C: Active Read-Only Ecosystem Adapters & Verified Hardware Sub-Circuits
- **`scripts/adapters/` (strictly read-only, zero automatic purchases or private uploads):**
  - `fetch_pbr.py` — Query & download CC0 HDRIs and PBR texture sets from Poly Haven / ambientCG APIs with SHA-256 pinning for Blender / After Effects scenes.
  - `fetch_eda_part.py` — Wrap `easyeda2kicad` / KiCad library lookup by LCSC C-number or MPN + automatic pad/pinout sanity audit.
  - `quote_parts.py` — Read-only DigiKey / Mouser / Nexar live stock, lifecycle (`NRND`/`EOL` warning), and quantity tier pricing into `cost.json` (API keys strictly via environment variables / secret managers).
- **`assets/circuits/` (Verified Reference Circuit Blocks):** Pre-audited KiCad/atopile schematic & layout modules (USB-C 5V/PD + ESD, 3.3 V buck/LDO, single-cell LiPo charger + protection, ESP32-S3/RP2040/STM32 minimal cores, LoRa/BLE RF keepout templates).

### Pillar 3D: Adversarial Maker-Checker Protocol & 4 Flagship Phase-3 Benchmarks
- Formalize a provider-independent **Maker-Checker review handoff** (Claude Code subagents, Codex agents, Antigravity subagents, T3 Code `delegate_task`) where an isolated Reviewer receives only requirements, `interfaces.json`, and generated artifacts to issue blocking JSON defects.
- Implement **4 Flagship Real-World Benchmarks** (Benchmarks #11–#14):
  1. **45° Cast/Machined Flange + CalculiX 3D FEA + Mesh Convergence + ISO Drawing** (precision mechanical & FEA tier)
  2. **Populated Multi-IC Sensor/Display PCB (`kicad-packages3d` + `ngspice` + `Freerouting`) + Precision Enclosure** (full electromechanical product tier)
  3. **Blender Headless Quad-Mesh Stylized Asset & Vehicle Turnaround** (Clay+Wireframe + Cycles PBR + UV/Texel audit, CGI/game tier)
  4. **CNC Carbon-Fiber Multi-Plate Drone/Robot Frame + TPU Canopy + COTS Motor/FC Packaging** (multi-material robotics/mechatronics tier)

### Pillar 3E: Cross-Client Trigger & Execution Evals + Release Automation
- Measure real skill discovery, progressive-disclosure token overhead, and task completion quality across **Claude Code, OpenAI Codex, Google Antigravity, Cursor, Gemini CLI, and T3 Code**.
- Expand GitHub Actions CI with scheduled containerized benchmark runs and tagged semantic releases (`v2.1.0`, `v3.0.0`).

---

## Measurable Phase-3 Exit Criteria

| Metric | Phase 2 Baseline | Phase 3 Target |
| --- | --- | --- |
| Runtime-verified tools in `tools.json` | 8 / 77 | >= 15 / 80+ (adding Blender, Gmsh, CalculiX, ngspice, KiCad 3D, Freerouting, PlatformIO/Renode) |
| End-to-end verified benchmarks | 10 / 10 | 14 / 14 (including 3D FEA, populated 3D PCBA, Blender quad-mesh PBR, CNC carbon multi-plate) |
| Active read-only ecosystem adapters | 0 (query-only catalogs) | 3+ (`fetch_pbr`, `fetch_eda_part`, `quote_parts`) |
| Automated critique & DFM harness | Manual rubric | Deterministic `critique.py` emitting `PASS/WARN/BLOCK` + contact sheets |
| Multi-agent review protocol | Single-agent loop | Formal Maker-Checker JSON defect contract across all supported clients |

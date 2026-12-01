<img src="assets/icon.svg" width="64" height="64" alt="EngineeringSkills">

# Hardware Engineering — Universal Agent Skills System

A provider-independent, [Agent Skills](https://agentskills.io/)-compliant engineering system enabling AI coding agents to autonomously design, verify, cost, revise, and prepare physical products across mechanical CAD, FDM/SLA additive manufacturing, electronics/PCB engineering, embedded firmware, and hybrid electromechanical assemblies.

## Documentation

- **[Documentation Hub](docs/README.md)** — Complete index of guides and references
- **[Installation & Client Sync](docs/installation.md)** — Setup for Claude Code, Codex, Antigravity, Cursor, Gemini CLI, T3 Code, CAD venv, Docker, and MCP templates
- **[System Architecture](docs/architecture.md)** — Skill topology, progressive disclosure, 17 quality gates, release states, and safety boundaries
- **[Engineering Workflows](docs/workflows.md)** — End-to-end playbooks for FDM, SLA/MSLA, image-to-CAD, PCBs, firmware, and hybrid assemblies
- **[CLI & Utilities Reference](docs/cli-reference.md)** — Every subcommand, schema, and exit code for `engineering.py`, `checks.py`, and `benchmarks/run.py`
- **[Toolchain & Registry Guide](docs/toolchain-guide.md)** — Capability registry (`tools.json`) schema and promoting tools from documented to verified
- **[Contributing](CONTRIBUTING.md)** — Extending skills, tools, benchmarks, and running tests

## Architecture

One canonical implementation with progressive disclosure and independently reusable domain skills:

| Skill | Responsibility | Entry point |
| --- | --- | --- |
| `hardware-engineering` | **Master orchestrator** — classifies mechanical/electronic/hybrid projects, manages requirements, toolchain discovery, landed costing, quality gates, reproducibility, and releases | [`hardware-engineering/SKILL.md`](hardware-engineering/SKILL.md) |
| `parametric-cad` | Editable B-rep CAD (`build123d`/`FreeCAD`), image-guided reconstruction, STEP round-trip, mesh checks, collision audits | [`parametric-cad/SKILL.md`](parametric-cad/SKILL.md) |
| `additive-manufacturing` | FDM & SLA/MSLA orientation, pinned slicer profiles, G-code & `.sl1` island/suction-cavity audits | [`additive-manufacturing/SKILL.md`](additive-manufacturing/SKILL.md) |
| `pcb-electronics` | Circuit sizing, KiCad schematics/PCBs, ERC/DRC/netlist verification, Gerbers/drills/CPL/BOM/STEP | [`pcb-electronics/SKILL.md`](pcb-electronics/SKILL.md) |
| `embedded-firmware` | Pinned MCU builds (PlatformIO/ESP-IDF/Zephyr/Pico SDK), host unit tests, simulation, safe bring-up | [`embedded-firmware/SKILL.md`](embedded-firmware/SKILL.md) |

### Repository layout

```text
engineeringskills/
├── docs/                     # Guides: installation, architecture, workflows, CLI, toolchain
├── hardware-engineering/     # Master orchestration skill
│   ├── SKILL.md              # Concise operational workflow
│   ├── references/           # Progressive-disclosure domain & toolchain references
│   ├── assets/
│   │   ├── tools.json        # Capability registry (52 tools: verified vs. documented)
│   │   ├── mcp/              # Optional MCP templates (Claude, Cursor, Gemini, Codex)
│   │   └── project/          # Project scaffold templates (product, validation, cost, BOM, etc.)
│   ├── scripts/              # Stdlib CLIs: engineering.py & checks.py
│   ├── benchmarks/           # 5 reproducible end-to-end reference projects + Dockerfile
│   └── tests/                # Automated unittest suite
├── parametric-cad/           # Supporting skill: parametric B-rep CAD & reverse engineering
├── additive-manufacturing/   # Supporting skill: FDM & SLA/MSLA slicing and slice audits
├── pcb-electronics/          # Supporting skill: schematics, PCB layout, ERC/DRC, Gerbers
├── embedded-firmware/        # Supporting skill: embedded builds, tests, simulation, bring-up
├── CONTRIBUTING.md
└── .github/workflows/ci.yml
```

## Quick installation

Supports **Claude Code**, **OpenAI Codex**, **Google Antigravity**, **Cursor**, **Gemini CLI**, and **T3 Code** (via its underlying providers).

```bash
git clone https://github.com/vctrchappot/engineeringskills.git
cd engineeringskills

# Preview installation across all clients (dry-run by default)
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client all --all-skills

# Apply symlink installation into a workspace (choose codex, claude, cursor, gemini, antigravity, t3-code, or all)
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client all --all-skills --apply

# Verify installation and detect drift
python3 hardware-engineering/scripts/engineering.py sync /path/to/workspace --client all --all-skills --check
```

See [docs/installation.md](docs/installation.md) for CAD Python venv setup, Docker benchmark image setup, copy mode, and MCP configuration.

## Quickstart CLI

```bash
# 1. Inspect host environment and capability readiness
python3 hardware-engineering/scripts/engineering.py doctor
python3 hardware-engineering/scripts/engineering.py discover --capability cad --probe

# 2. Scaffold a new mechanical, electronic, or hybrid hardware project
python3 hardware-engineering/scripts/engineering.py init ./my-device --domain hybrid

# 3. Run deterministic checks (zero external dependencies)
python3 hardware-engineering/scripts/checks.py tolerance ./my-device/reports/tolerance-spec.json
python3 hardware-engineering/scripts/checks.py circuit ./my-device/reports/circuit-spec.json
python3 hardware-engineering/scripts/checks.py kicad-audit --erc erc.json --drc drc.json --netlist net.xml
python3 hardware-engineering/scripts/checks.py gcode-audit ./part.gcode
python3 hardware-engineering/scripts/checks.py sla-audit ./part.sl1

# 4. Compute landed MOQ/pack-rounded costs and validate release gates
python3 hardware-engineering/scripts/engineering.py cost ./my-device/cost.json
python3 hardware-engineering/scripts/engineering.py validate ./my-device

# 5. Seal and verify an immutable SHA-256 release manifest
python3 hardware-engineering/scripts/engineering.py manifest ./my-device --output ./my-device/manifest.json
python3 hardware-engineering/scripts/engineering.py verify ./my-device ./my-device/manifest.json
```

## End-to-end benchmarks & tests

Five representative reference projects live in [`hardware-engineering/benchmarks/`](hardware-engineering/benchmarks/README.md):

1. **`fdm-bracket`** — Slotted cable spacer (`build123d` + `trimesh` + `PrusaSlicer` FDM `.gcode` + `gcode-audit`)
2. **`sla-relief`** — Stepped solid relief key (`build123d` + `trimesh` + `PrusaSlicer` SLA `.sl1` + `sla-audit`)
3. **`image-plate`** — Calibrated orthographic image-to-CAD reconstruction (`build123d` + edge overlay `0.0 px` residual)
4. **`pcb-divider`** — 10k/10k low-voltage PCB (`KiCad` `pcbnew` + `kicad-cli` ERC/DRC/netlist/Gerbers/drill/CPL/SVG/STEP + `checks.py`)
5. **`hybrid-enclosure`** — Parametric PETG enclosure base & lid around actual `divider.step` (`build123d` 3D collision audit + `checks.py tolerance` + `PrusaSlicer`)

```bash
# Run all 5 end-to-end benchmarks
python3 hardware-engineering/benchmarks/run.py --output /tmp/hw-benchmarks-out

# Run the automated test suite (spec, links, registry, MCP, CLI, checks, benchmarks)
python3 -m unittest discover -s hardware-engineering/tests -v
```

## Safety and authorization boundaries

- Never fabricate dimensions, component specs, simulation data, vendor quotes, or physical test results.
- Passing ERC, DRC, or visual rendering does not establish physical functionality.
- Explicit user authorization is required before purchases, fabrication orders, private design uploads, printer operation, or firmware flashing.

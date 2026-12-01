# End-to-end hardware engineering benchmarks

This suite executes five representative reference projects from editable native sources through deterministic verification, landed-cost accounting, clean-rebuild reproducibility checks, release-gate validation, and SHA-256 manifest verification.

## Benchmark projects

| # | Name | Domain | Tools exercised | Verified artifacts & checks |
| --- | --- | --- | --- | --- |
| 1 | `fdm-bracket` | Mechanical (FDM) | `build123d`, `trimesh`, `PrusaSlicer` | Slotted cable spacer (42×22×8 mm): STEP round-trip, boolean bundle/M4 clearances, watertight STL, 3D PNG, 40-layer PETG `.gcode` (`gcode-audit`), MOQ landed cost ($25.50), clean-rebuild reproducibility |
| 2 | `sla-relief` | Mechanical (SLA/MSLA) | `build123d`, `trimesh`, `PrusaSlicer` | Stepped solid relief key (20×20×5 mm, 931.23 mm³): analytic volume match, STEP round-trip, 100-layer 50 µm `.sl1` (0.93087 mL, 0 unsupported islands, 0 sealed suction cavities via `sla-audit`), landed cost ($42.00) |
| 3 | `image-plate` | Reverse engineering | `build123d`, `trimesh`, `matplotlib` | Calibrated orthographic reconstruction from `fixtures/plate.png` + `plate.json` (10 px/mm): 48×30×4 mm plate, 4 holes, 0.0 px max overlay residual (`<= 0.5 px`), visual overlay PNG, STEP/STL, landed cost ($46.00) |
| 4 | `pcb-divider` | Electronics (PCB) | `KiCad` (`pcbnew`, `kicad-cli`), `checks.py` | 10k/10k 32×22×1.6 mm 2-layer PCB: 0 ERC violations, 0 DRC violations, 0 unconnected items, exact 3-net pin map, 9 Gerber/Excellon drill files, CPL CSV, schematic/PCB SVGs, board STEP, DC/derating/IPC-2221 audit, MOQ landed cost ($25.24) |
| 5 | `hybrid-enclosure` | Hybrid (PCB + FDM) | `KiCad` STEP + `build123d` + `PrusaSlicer` | Parametric PETG enclosure base (38×28×18 mm) & lid (38×28×2 mm) built from actual `divider.step`: 0.0 mm³ B-rep collisions across 4 pairs, worst-case X clearance [1.60, 2.40] mm `>= 0.40 mm`, assembly PNG, base (90L) & lid (10L) G-code, landed cost ($50.24) |

> **Honest release states:** All five benchmarks validate at `state: "digital"`. Live supplier stock confirmation (`availability`), vendor factory preflight (`manufacturing`), and bench measurements (`physical`) intentionally remain `pending` because digital benchmarks do not fabricate physical parts or live vendor quotes.

## Running the suite

### Prerequisites

1. Python 3.10+ venv with pinned CAD/mesh packages:
   ```bash
   uv venv /tmp/hardware-engineering-venv
   uv pip install --python /tmp/hardware-engineering-venv/bin/python build123d==0.13.0 trimesh==5.2.2 matplotlib==3.11.2
   ```
2. Offline benchmark container providing KiCad 9.0.2 and PrusaSlicer 2.9.2:
   ```bash
   docker build -t hardware-engineering-bench:debian13 hardware-engineering/benchmarks
   ```

### Commands

```bash
# Run all 5 end-to-end benchmarks (including clean-rebuild reproducibility)
python3 hardware-engineering/benchmarks/run.py --output /tmp/hw-benchmarks-out

# Run CAD-only benchmarks without Docker
python3 hardware-engineering/benchmarks/run.py --cad-only --output /tmp/hw-benchmarks-cad

# Run a single benchmark
python3 hardware-engineering/benchmarks/run.py --bench pcb-divider --output /tmp/hw-pcb
```

## Latest verified run (2026-12-01)

- **Host:** macOS arm64 (`build123d==0.13.0`, `trimesh==5.2.2`, `matplotlib==3.11.2`)
- **Container:** `hardware-engineering-bench:debian13` (`kicad-cli 9.0.2`, `PrusaSlicer 2.9.2`)
- **Result:** 5 / 5 benchmarks passed (`fdm-bracket`, `sla-relief`, `image-plate`, `pcb-divider`, `hybrid-enclosure`), each passing `engineering.py validate`, `engineering.py cost`, clean-rebuild reproducibility comparison, and `engineering.py manifest` + `verify`.

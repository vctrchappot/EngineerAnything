# End-to-end EngineerAnything benchmarks

This suite executes **10 cross-disciplinary reference projects** from editable native sources through deterministic engineering verification, ISO 2D vector drawings, landed-cost accounting, clean-rebuild reproducibility checks, 22-gate release validation, and SHA-256 manifest verification.

## Benchmark projects

| # | Name | Disciplines | Tools exercised | Verified artifacts & checks |
| --- | --- | --- | --- | --- |
| 1 | `fdm-bracket` | Mechanical CAD, Additive (FDM) | `build123d`, `trimesh`, `PrusaSlicer` | Slotted cable spacer (42×22×8 mm): STEP round-trip, boolean clearances, watertight STL, 40-layer PETG `.gcode` (`gcode-audit`), MOQ landed cost ($25.50) |
| 2 | `sla-relief` | Mechanical CAD, Additive (SLA) | `build123d`, `trimesh`, `PrusaSlicer` | Stepped solid relief key (20×20×5 mm, 931.23 mm³): analytic volume match, 100-layer 50 µm `.sl1` (0.93087 mL, 0 islands, 0 suction cavities via `sla-audit`), cost ($42.00) |
| 3 | `image-plate` | Mechanical CAD (Reverse Eng.) | `build123d`, `trimesh`, `matplotlib` | Calibrated orthographic reconstruction from `plate.png` + `plate.json` (10 px/mm): 48×30×4 mm plate, 4 holes, 0.0 px max overlay residual, cost ($46.00) |
| 4 | `pcb-divider` | Electronics / PCB | `KiCad` (`pcbnew`, `kicad-cli`), `checks.py` | 10k/10k 32×22×1.6 mm 2L PCB: 0 ERC, 0 DRC, 0 unconnected, exact 3-net pin map, 9 Gerber/drill files, CPL CSV, SVGs, STEP, DC/derating/IPC-2221 audit, MOQ cost ($25.24) |
| 5 | `hybrid-enclosure` | Mechanical, Additive, PCB | `KiCad` STEP + `build123d` + `PrusaSlicer` | Parametric PETG base & lid around actual `divider.step`: 0.0 mm³ collisions across 4 pairs, X clearance [1.60, 2.40] mm, base (90L) & lid (10L) G-code, cost ($50.24) |
| 6 | `cgi-fighter-jet` | CGI & 3D Assets (After Effects) | `trimesh`, `pygltflib`, `matplotlib`, `checks.py` | 5th-gen stealth fighter jet (15.5 m × 10.8 m, Y-up meters): 15 named sub-mesh nodes, 5 PBR metallic-roughness materials, UVs & normals, `.glb` + `.obj`/`.mtl` + 4-view studio sheet, `asset-audit` pass |
| 7 | `cnc-mounting-plate` | Mechanical, Subtractive CNC, Simulation | `ezdxf`, `build123d`, `trimesh`, `checks.py` | 120×60×6 mm 6061-T6 bracket: audited R2010 `mm` DXF (2 closed contours, 6 holes, `R_min=4.0 mm`), STEP round-trip, Euler-Bernoulli cantilever check (`SF = 4.42`, deflection `0.65 mm`), cost ($53.00) |
| 8 | `embedded-control-system` | Firmware, Software Interfaces, Simulation | `clang`, `Node.js`, `checks.py` | C11 PID thermal controller (`-Wall -Wextra -Werror`, 3/3 native host tests, latched over-temp/NaN fault cutoffs, SHA-256 binary hash) + Node.js JSON telemetry ICD contract tests + `checks.py control-sim` & `thermal` |
| 9 | `rugged-lora-enclosure` | Mechanical, Additive, Systems Packaging | `cad_features.py`, `drawing.py`, `build123d`, `trimesh` | 68×118×24 mm rugged housing: 4× M2.5 heat-set bosses, Parker 1.5 mm O-ring groove, SMA bulkhead, USB-C boot cutout, swelled LiPo & PCB keepouts (`0.0 mm³` collisions), OCCT HLR ISO 2D multi-view SVG drawing, cost ($52.00) |
| 10 | `aerodynamic-fan-duct` | Mechanical CAD, Simulation | `cad_features.py`, `drawing.py`, `build123d`, `trimesh` | 120 mm Noctua-standard square flange → 28 mm offset 70 mm circular S-curve lofted duct (`2.4 mm` wall, watertight STEP/STL, flow continuity check, OCCT HLR ISO 2D multi-view SVG drawing), cost ($25.50) |

## Running the suite

```bash
# Run all 10 end-to-end benchmarks (with clean-rebuild reproducibility checks)
python3 engineer-anything/benchmarks/run.py --output /tmp/ea-benchmarks-out

# Run all non-Docker benchmarks (CAD, CGI, CNC, Embedded/Software)
python3 engineer-anything/benchmarks/run.py --no-docker --output /tmp/ea-benchmarks-local

# Run a targeted benchmark
python3 engineer-anything/benchmarks/run.py --bench cgi-fighter-jet --output /tmp/ea-jet
```

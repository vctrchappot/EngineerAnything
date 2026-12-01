# End-to-end EngineerAnything benchmarks

This suite executes **15 cross-disciplinary reference projects** from editable native sources through deterministic engineering verification, real 3D FEA (`Gmsh` + `SciPy`), real SPICE (`ngspice`), real headless `Blender` Cycles rendering, Rust `cargo test --offline`, ISO 2D vector drawings, landed-cost accounting, clean-rebuild reproducibility checks, 22-gate release validation, and SHA-256 manifest verification.

## Benchmark projects

| # | Name | Disciplines | Tools exercised | Verified artifacts & checks |
| --- | --- | --- | --- | --- |
| 1 | `fdm-bracket` | Mechanical CAD, Additive (FDM) | `build123d`, `trimesh`, `PrusaSlicer` | Slotted cable spacer (42×22×8 mm): STEP round-trip, boolean clearances, watertight STL, 40-layer PETG `.gcode` (`gcode-audit`), MOQ landed cost ($25.50) |
| 2 | `sla-relief` | Mechanical CAD, Additive (SLA) | `build123d`, `trimesh`, `PrusaSlicer` | Stepped solid relief key (20×20×5 mm, 931.23 mm³): analytic volume match, 100-layer 50 µm `.sl1` (0.93087 mL, 0 islands, 0 suction cavities via `sla-audit`), cost ($42.00) |
| 3 | `image-plate` | Mechanical CAD (Reverse Eng.) | `build123d`, `trimesh`, `matplotlib` | Calibrated orthographic reconstruction from `plate.png` + `plate.json` (10 px/mm): 48×30×4 mm plate, 4 holes, 0.0 px max overlay residual, cost ($46.00) |
| 4 | `pcb-divider` | Electronics / PCB | `KiCad` (`pcbnew`, `kicad-cli`), `checks.py` | 10k/10k 32×22×1.6 mm 2L PCB: 0 ERC, 0 DRC, 0 unconnected, exact 3-net pin map, 9 Gerber/drill files, CPL CSV, SVGs, STEP, DC/derating/IPC-2221 audit, MOQ cost ($25.24) |
| 5 | `hybrid-enclosure` | Mechanical, Additive, PCB | `KiCad` STEP + `build123d` + `PrusaSlicer` | Parametric PETG base & lid around actual `divider.step`: 0.0 mm³ collisions across 4 pairs, X clearance [1.60, 2.40] mm, base (90L) & lid (10L) G-code, cost ($50.24) |
| 6 | `cgi-fighter-jet` | CGI & 3D Assets (After Effects) | `trimesh`, `pygltflib`, `matplotlib`, `checks.py` | 5th-gen stealth fighter jet (15.5 m × 10.8 m, Y-up meters): 15 named sub-mesh nodes, 5 PBR metallic-roughness materials, UVs & normals, `.glb` + `.obj`/`.mtl` + 4-view studio sheet, `asset-audit` pass |
| 7 | `cnc-mounting-plate` | Mechanical, Subtractive CNC, Simulation | `ezdxf`, `dxf_audit.py`, `build123d`, `trimesh`, `checks.py` | 120×60×6 mm 6061-T6 bracket: R2010 `mm` DXF passing `dxf_audit.py` for a Ø6 mm cutter (1 profile + 1 pocket, 0 sharp internal corners, 6 holes, 2 flagged as drill ops, `R_min=4.0 mm`), STEP round-trip, Euler-Bernoulli cantilever check (`SF = 4.42`, deflection `0.65 mm`), cost ($53.00) |
| 8 | `embedded-control-system` | Firmware, Software Interfaces, Simulation | `clang`, `Node.js`, `checks.py` | C11 PID thermal controller (`-Wall -Wextra -Werror`, 3/3 native host tests, latched over-temp/NaN fault cutoffs, SHA-256 binary hash) + Node.js JSON telemetry ICD contract tests + `checks.py control-sim` & `thermal` |
| 9 | `rugged-lora-enclosure` | Mechanical, Additive, Systems Packaging | `cad_features.py`, `drawing.py`, `build123d`, `trimesh` | 68×118×24 mm rugged housing: 4× M2.5 heat-set bosses, Parker 1.5 mm O-ring groove, SMA bulkhead, USB-C boot cutout, swelled LiPo & PCB keepouts (`0.0 mm³` collisions), OCCT HLR ISO 2D multi-view SVG drawing, cost ($52.00) |
| 10 | `aerodynamic-fan-duct` | Mechanical CAD, Simulation | `cad_features.py`, `drawing.py`, `build123d`, `trimesh` | 120 mm Noctua-standard square flange → 28 mm offset 70 mm circular S-curve lofted duct (`2.4 mm` wall, watertight STEP/STL, flow continuity check, OCCT HLR ISO 2D multi-view SVG drawing), cost ($25.50) |
| 11 | `fea-3d-bracket` | Mechanical, Subtractive CNC, Simulation | `Gmsh 4.13.1`, `SciPy`, `ezdxf`, `dxf_audit.py`, `drawing.py`, `critique.py` | Real 3D linear-elasticity FEM (6,319 tets, 2× mesh convergence, 0.0 reaction equilibrium error, tip deflection `0.687 mm` vs `0.645 mm` analytic, `SF_p99 = 7.51`) + ISO 2D SVG at 1:2 with hatched Section A-A through the pocket and 6 hole callouts + `dxf_audit.py` pass + Maker-Checker review contract |
| 12 | `studio-spice-blender` | CGI/3D Assets, Electronics, Simulation | `Blender 4.3.2` Cycles, `ngspice 44.2`, `critique.py` | Real headless Blender Cycles 4-view PBR render + bmesh audit (0 non-manifold, 0 missing UVs) + normalized GLB + real `ngspice` 1 kHz RC filter DC/AC/transient verification (`f_3db = 1000.98 Hz`, 5/5 pass) |
| 13 | `carbon-drone-chassis` | Mechanical, CNC Carbon, Additive TPU, Simulation | `build123d`, `ezdxf`, `dxf_audit.py`, `drawing.py`, `critique.py` | 135 mm 3K carbon multi-plate FPV quadcopter chassis + 95A TPU camera canopy (`30.63 g`, B-rep-derived DXF with R1.5 arm fillets: 1 profile + 28 holes, `dxf_audit.py` pass for a Ø2 mm router bit, drawing hole count 28 == DXF, `0.0 mm³` collision across 5 prop/motor/FC/canopy pairs, ISO 2D HLR SVG, FDM critique `pass`, cost `$73.00`) |
| 14 | `rust-safety-actuator` | Embedded Firmware, Software Interfaces, Systems | `cargo 1.91.1` (`rust-cargo`), `adapters/quote_parts.py`, `engineer.py cost` | Zero-dependency Rust actuator safety supervisor crate (`cargo test --offline` 3/3 pass: torque clamping, latched over-current & E-stop, watchdog & NaN guards) + read-only BOM lifecycle/stock audit (`0` blockers, `$15.34 <= $25`) |
| 15 | `mcu-env-node` | PCB, Firmware, Mechanical, Additive | `KiCad 9.0.2` (`sch_gen`/`pcb_gen`/`route.py`), `Freerouting 2.5.0`, `PlatformIO 6.2`, `Renode 1.17`, `build123d`, `PrusaSlicer` | EA-ENV-01 STM32F411 + SHT45 monitor (32 parts, 50×32 mm 2L, sensor on a slot-isolated tongue): ERC 0, DRC 0 violations / 0 unconnected / 0 schematic parity, 9 Gerbers + PTH/NPTH drill + CPL + BOM (real MPNs) + STEP, `pcb_review` pass; firmware 3716 B flash with `-Werror`, 24 host checks with 0 failures (plain + ASan/UBSan), Renode 5/5 (telemetry, 30.00/29.00 °C hysteresis, sensor-loss latch until ACK, CRC rejection, IWDG reset); 55×37×20.4 mm PETG enclosure (4× M2×16 clamp, baffled vented sensor chamber, USB-C boot opening, LED windows, flexure key), 0 mm³ collisions, sliced; byte-identical `.kicad_pcb` and firmware `.bin` on clean rebuild. **Cost/availability pending:** no prices are invented, so a dated live quote is needed (`reports/quote-request.json`). |

## Running the suite

```bash
# Build the unified Phase-3 Studio Container (KiCad, PrusaSlicer, Gmsh, ngspice, Blender, SciPy)
docker build -t engineer-anything-studio:debian13 -f engineer-anything/benchmarks/Dockerfile.studio engineer-anything/benchmarks

# Firmware/EDA container for #15 (KiCad 9 + Freerouting JAR/Java 25 + PlatformIO + Renode 1.17)
docker build -t engineer-anything-firmware:debian13 -f engineer-anything/benchmarks/Dockerfile.firmware engineer-anything/benchmarks

# Run all 15 end-to-end benchmarks (with clean-rebuild reproducibility checks)
python3 engineer-anything/benchmarks/run.py --output /tmp/ea-benchmarks-out

# Run all non-Docker benchmarks (CAD, CGI, CNC, Drone, Embedded/Rust/Software)
python3 engineer-anything/benchmarks/run.py --no-docker --output /tmp/ea-benchmarks-local

# Run a targeted benchmark
python3 engineer-anything/benchmarks/run.py --bench carbon-drone-chassis --output /tmp/ea-drone
```

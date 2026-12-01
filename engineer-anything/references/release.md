# Evidence, Quality Gates & Releases

Use one record per requirement and one gate per applicable engineering discipline/concern. Record command, tool/version, inputs, measured result, tolerance, and dated evidence. Record who signed off on any deviation and its scope; waivers retain the original failing or missing evidence. An unverified critical requirement blocks promotion.

| Gate | Applicable when | Minimum basis for a pass |
| --- | --- | --- |
| `requirements` | Always | Measurable limits, operating conditions, and traceable critical inputs |
| `architecture` | Always | Interface Control Document (`interfaces.json`), trade rationale, and sizing against envelope/budget |
| `geometry` | Mechanical, CGI/3D, Additive, Subtractive, Robotics | Valid native B-rep or mesh geometry, export round-trip, and reviewed multi-angle renders |
| `dimensions` | Mechanical, Additive, Subtractive, Robotics | Measured dimensions, tolerances, and stack-up checks against spec |
| `assembly` | Mechanical, Robotics | 3D collision, clearance, fastener/connector insertion, and service-access checks |
| `material` | Mechanical, Additive, Subtractive | Material/process datasheet compatibility and environmental/thermal suitability |
| `asset` | CGI/3D Assets | `checks.py asset-audit` (`.glb`/`.obj`): poly budget, scale/pivot, normals, UVs, PBR materials, target-host pipeline notes |
| `fdm` / `resin` | Active additive process | Native slice (`.gcode` / `.sl1`) with pinned profile, audited layers (islands/cavities for SLA), and coupon/validation plan |
| `subtractive` | Subtractive / CNC / Laser | Machinability DFM (internal radii, wall thickness, bend relief), audited `DXF`/`STEP`, and drawing/tolerance spec |
| `electrical` | Electronics / PCB / Robotics | Pin map, zero unexplained ERC/DRC violations, connectivity parity, and layout review |
| `integrity` | Electronics / PCB | Deterministic power/voltage derating, IPC-2221 ampacity, SI/PI, and applicable SPICE/EM checks |
| `firmware` | Firmware / Robotics | Pinned clean build, automated host unit tests, binary SHA-256 hashes, and safe bring-up plan |
| `software` | Software / Web Interfaces | Locked dependencies, ICD schema/contract tests, mock/SIL integration tests, and localhost-by-default security |
| `simulation` | Simulation / Robotics | Analytic baseline check, documented units/BCs, solver convergence/stability check, and explicit safety margin |
| `safety` | Always | Hazard/FMEA review, authorization boundaries respected, interlocks intact, and regulatory scope noted |
| `manufacturing` | Physical deliverables (`prototype`+) | Fabricator capability match, complete fab pack (Gerber/drill/STEP/DXF/G-code) |
| `availability` | Physical deliverables (`prototype`+) | Live supplier stock, lifecycle status, MOQ, and alternates verified |
| `cost` | Physical deliverables (`prototype`+) | Landed total spend (MOQ, pack rounding, shipping, taxes, consumables) within budget via `engineer.py cost` |
| `reproducibility` | Always | Clean rebuild in fresh directory produces equivalent verified engineering metrics |
| `physical` | Physical deliverables (`physical`+) | Dated physical inspection measurements, bench waveforms, and test observations |
| `production` | All (`production`) | Repeatable production/release qualification and ECO/maintenance handoff |

## Release states

The current roadmap covers digital verification and prototype preparation. Prepare assembly and physical test instructions for prototype handoff. For any claimed `physical` or `production` release, record actual inspection, bench, or qualification evidence supplied by the project team.

- **`draft`**: Requirements and scaffold exist; engineering in progress.
- **`digital`**: All active engineering, geometry/asset, electrical, firmware, software, simulation, safety, and reproducibility gates pass with dated artifacts. Pure digital deliverables (`physical_deliverable: false`, such as CGI assets or software packages) may mark `manufacturing`, `availability`, `cost`, and `physical` as `na` with a written rationale.
- **`prototype`**: Adds confirmed `manufacturing`, `availability`, `cost`, and a non-empty `physical_test_plan`.
- **`physical`**: Adds completed physical bench/inspection evidence (`physical` gate).
- **`production`**: Adds full repeatable production qualification (`production` gate).

## Sealing & revisions

Use `python3 scripts/engineer.py manifest PROJECT --output PROJECT/manifest.json` on a curated release directory and `python3 scripts/engineer.py verify PROJECT PROJECT/manifest.json` to detect tampering. On any change, log affected requirements and interfaces in `changelog.md`, rerun downstream gates, bump `revision`, and generate a fresh immutable manifest.

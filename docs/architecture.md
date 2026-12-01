# System Architecture

**EngineerAnything** follows the [Agent Skills specification](https://agentskills.io/) using a modular, interdisciplinary hub-and-spoke architecture.

## Universal skill topology

```mermaid
flowchart TD
    User["User Idea / Constraints / References"] --> Master["engineer-anything (Master Orchestrator)"]
    Master -->|"Decompose Disciplines & Lock ICD"| Workspace["Project Workspace (product.json, interfaces.json, cost.json, validation.json)"]
    Master --> CAD["parametric-cad"]
    Master --> CGI["cgi-3d-assets"]
    Master --> AM["additive-manufacturing"]
    Master --> CNC["subtractive-manufacturing"]
    Master --> PCB["pcb-electronics"]
    Master --> FW["embedded-firmware"]
    Master --> SW["software-interfaces"]
    Master --> SIM["engineering-simulation"]
    Master --> ROB["robotics-mechatronics"]
    Master --> SYS["systems-industrial-design"]
    CAD & CGI & AM & CNC & PCB & FW & SW & SIM & ROB & SYS --> Checks["Deterministic Auditors (scripts/checks.py + Native Tools)"]
    Checks --> Release["22 Quality Gates, Landed Cost & SHA-256 Manifest (scripts/engineer.py)"]
```

## Multi-discipline decomposition & shared ICD

Rather than forcing every project into a rigid single-domain box, `requirements/product.json` declares an array of active `disciplines[]` plus `physical_deliverable` (`true` for hardware/hybrid products, `false` for pure digital CGI assets, simulations, or software packages).

All coupled disciplines share a single **Interface Control Document** (`interfaces.json`) covering:
- **`mechanical`**: origin, right-handed coordinate frame, mounting points, keepouts, KiCad/CAD transforms
- **`electrical`**: power rails, connectors, communication buses
- **`software`**: wire protocols, endpoints, telemetry schemas, heartbeat timeouts
- **`cgi_pipeline`**: target host (e.g., After Effects Advanced 3D / Element 3D / Blender / Unreal), unit scale, up-axis, color space

## 22 Quality gates & release states

Enforced deterministically by [`engineer.py validate`](cli-reference.md#validate):

| State | Guarantees | Required passing gates |
| --- | --- | --- |
| `draft` | Requirements and scaffold exist | Revision & schema consistency |
| `digital` | Complete digital design, simulation, asset, firmware/software, and reproducibility checks with dated artifacts | `requirements`, `architecture`, `safety`, `reproducibility`, plus all active discipline/process gates (`geometry`, `dimensions`, `assembly`, `material`, `asset`, `fdm`, `resin`, `subtractive`, `electrical`, `integrity`, `firmware`, `software`, `simulation`) |
| `prototype` | Ready for physical fabrication & procurement | All `digital` gates + `manufacturing`, `availability`, `cost`, and `physical_test_plan` (physical deliverables) |
| `physical` | Physical units fabricated, inspected, and bench-tested | All `prototype` gates + `physical` |
| `production` | Qualified for repeatable release / production | All `physical` gates + `production` |

Pure digital projects (`physical_deliverable: false`) may explicitly mark `manufacturing`, `availability`, `cost`, and `physical` as `na` with a written rationale.

## Safety & authorization boundaries

1. **Zero fabricated evidence:** Never invent dimensions, datasheet specs, simulation outputs, supplier stock, quotes, or bench measurements.
2. **Digital != Physical:** Passing ERC/DRC or a clean visual render never proves physical reliability on its own.
3. **Explicit user authorization required before:** purchases, fabrication orders, private design uploads, running printers/CNC machines, energizing actuators, or flashing hardware firmware.
4. **Safety interlocks:** Never bypass thermal, motion, electrical, or watchdog safeguards.

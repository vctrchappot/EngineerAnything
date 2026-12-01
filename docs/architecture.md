# System Architecture

The **EngineeringSkills** repository follows the [Agent Skills specification](https://agentskills.io/) using a hub-and-spoke progressive-disclosure model.

## Skill topology

```mermaid
flowchart TD
    User["User Brief / Sketches / Images / Constraints"] --> Master["hardware-engineering (Master Skill)"]
    Master -->|"Classify & Specify"| Project["Project Workspace (product.json, interfaces.json, cost.json, validation.json)"]
    Master -->|"Mechanical / Reverse Eng."| CAD["parametric-cad + references/mechanical.md"]
    Master -->|"FDM / SLA / MSLA"| AM["additive-manufacturing + references/additive.md"]
    Master -->|"Circuits / PCB"| PCB["pcb-electronics + references/electronics.md"]
    Master -->|"MCU Firmware"| FW["embedded-firmware + references/electronics.md"]
    CAD & AM & PCB & FW --> Checks["Deterministic Verification (scripts/checks.py + Native CLIs)"]
    Checks --> Gate["Release Gates, Landed Cost & SHA-256 Manifest (scripts/engineering.py)"]
```

### Progressive disclosure design

- **`SKILL.md` stays concise and operational.** Agents load only the YAML frontmatter (`name`, `description`, `compatibility`) at discovery time, and read `SKILL.md` only when activated.
- **Deep domain rules live in `references/`.** Mechanical, additive, electronics, costing, release, and toolchain documents are loaded on demand based on project classification (`mechanical`, `electronic`, or `hybrid`).
- **Deterministic logic lives in `scripts/`.** Structural validation, cost rounding, tolerance stack-ups, circuit derating, KiCad audits, G-code checks, and SLA layer analysis execute as pure Python CLI commands rather than error-prone LLM prose math.
- **Reusable templates live in `assets/`.** Every new project starts from standardized, schema-checked JSON/CSV/Markdown files.

## Project directory structure

Running `engineering.py init <project> --domain <domain>` creates a clean baseline:

```text
<project>/
├── requirements/
│   └── product.json      # Revision, domain, processes, firmware flag, measurable REQs
├── interfaces.json       # Shared coordinate frame, mounting points, connector keepouts
├── cost.json             # Payable cost lines with MOQ, pack size, tiers, shipping, tax
├── bom.csv               # Canonical Bill of Materials (Manufacturer, MPN, alternates)
├── assembly.md           # Step-by-step mechanical assembly and electrical bring-up
├── test-plan.md          # Physical inspection & bench verification plan + stop conditions
├── changelog.md          # Revision history & engineering change order (ECO) log
├── validation.json       # Requirement-to-evidence mapping and 17 quality gates
├── src/                  # Editable native CAD scripts, KiCad files, slicer profiles, firmware
├── exports/              # Derived STEP, STL, Gerbers, drills, CPL, G-code, SL1, renders
├── reports/              # Machine-readable JSON verification reports
└── manifest.json         # Immutable SHA-256 tree seal for release verification
```

## Quality gates and release states

Every project progresses through five strict release states enforced by [`engineering.py validate`](cli-reference.md#validate):

| State | What it guarantees | Gates required to pass |
| --- | --- | --- |
| `draft` | Requirements and scaffold exist; work in progress | None mandatory yet (structure and revision parity still checked) |
| `digital` | Complete digital engineering, geometry, electrical, and slice checks verified against dated artifacts | `requirements`, `architecture`, domain gates (`geometry`/`dimensions`/`assembly`/`material` and/or `electrical`/`integrity`), active process gates (`fdm`/`resin`/`firmware`), `reproducibility`, plus all `critical` requirements with `stage: "digital"` |
| `prototype` | Ready to procure and build physical prototypes | All `digital` gates + `manufacturing`, `availability`, `cost`, non-empty `physical_test_plan`, plus `stage: "prototype"` critical requirements |
| `physical` | Physical prototypes built, measured, and bench-verified | All `prototype` gates + `physical`, plus `stage: "physical"` critical requirements |
| `production` | Qualified for repeatable small-batch or volume manufacturing | All `physical` gates + `production`, plus `stage: "production"` critical requirements |

### Structural integrity safeguards

- Every `pass` gate or requirement must supply a non-empty `method`, `result`, `date`, and at least one existing, non-empty project-relative artifact path.
- Path traversal (`..`), absolute paths, and symlinks inside project artifacts or release manifests are rejected.
- Inapplicable gates (e.g., `resin` on an electronics-only PCB) must be explicitly marked `na` with a written rationale (`notes`).
- Missing price tiers in `cost.json` leave `landed_total` and `budget_met` as `null` rather than silently defaulting to `0`.

## Safety and authorization boundaries

1. **No fabricated data:** Never invent datasheet specs, dimensions, supplier stock, vendor quotes, FEA/SPICE results, or physical test observations.
2. **Digital != Physical:** Rendering, ERC, DRC, and simulation prove only the specific mathematical rules they evaluate — never physical manufacturability or reliability on their own.
3. **Explicit user authorization required before:**
   - Purchasing components or materials
   - Submitting fabrication orders or uploading private designs to external vendors
   - Connecting to, heating, homing, or running physical 3D printers / CNC machines
   - Flashing, erasing, or locking MCU firmware/fuses
4. **Safety interlocks:** Never bypass thermal runaway protection, endstops, current limits, watchdogs, or isolation clearances. Require qualified engineering review whenever failure could cause personal injury or property damage.

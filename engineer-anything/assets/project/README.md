# Project templates

Run `python3 scripts/engineer.py init PROJECT --disciplines ...` (or `--domain mechanical|electronic|hybrid|cgi|software|robotics|full-product`) from the skill root to scaffold a new project:

- `requirements/product.json` — Revision, active disciplines, legacy domain label, physical deliverable flag, manufacturing processes, firmware flag, measurable requirements, assumptions, unknowns, and preferences.
- `validation.json` — Gate status and requirement-to-evidence mapping across `draft`, `digital`, `prototype`, `physical`, and `production` release states (22 quality gates).
- `cost.json` — Landed total-spend inputs (including MOQ, pack rounding, shipping, taxes, consumables, and price tiers).
- `interfaces.json` — Authoritative interdisciplinary Interface Control Document (ICD) covering mechanical coordinate frames, electrical rails/buses, software/firmware protocols, and 3D CGI pipeline conventions.
- `bom.csv` — Canonical bill of materials tracking Manufacturer, MPN, process/package, supplier tiers, MOQ, and approved alternates.
- `assembly.md` — Step-by-step mechanical assembly, deployment, and electrical/firmware bring-up instructions.
- `test-plan.md` — Verification protocol (physical bench inspection, simulation validation, or digital pipeline import checks) with acceptance ranges and stop conditions.
- `changelog.md` — Revision history and engineering change order (ECO) log.

Replace placeholder entries with measured criteria before promoting a project past `draft`. Add editable native sources, analysis reports, rendered inspection views, manufacturing or pipeline exports, and a curated SHA-256 release manifest as the project progresses.

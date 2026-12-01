# Project templates

Run `python3 scripts/engineering.py init PROJECT --domain mechanical|electronic|hybrid` from the skill root to scaffold a new project:

- `requirements/product.json` — Revision, domain, manufacturing processes, firmware flag, measurable requirements, assumptions, unknowns, and preferences.
- `validation.json` — Gate status and requirement-to-evidence mapping across `draft`, `digital`, `prototype`, `physical`, and `production` release states.
- `cost.json` — Landed total-spend inputs (including MOQ, pack rounding, shipping, taxes, consumables, and price tiers).
- `interfaces.json` — Shared coordinate frame, units, mounting points, connector envelopes, keepouts, and transforms for mechanical and hybrid assemblies.
- `bom.csv` — Canonical bill of materials tracking Manufacturer, MPN, process/package, supplier tiers, MOQ, and approved alternates.
- `assembly.md` — Step-by-step mechanical assembly and electrical/firmware bring-up instructions.
- `test-plan.md` — Physical inspection and bench verification protocol with acceptance ranges and stop conditions.
- `changelog.md` — Revision history and engineering change order (ECO) log.

Replace placeholder entries with measured criteria before promoting a project past `draft`. Add editable native sources, analysis reports, rendered inspection views, manufacturing exports, and a curated release manifest as the project progresses.

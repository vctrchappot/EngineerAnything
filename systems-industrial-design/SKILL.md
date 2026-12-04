---
name: systems-industrial-design
description: Lead systems engineering, interdisciplinary architecture trade studies, Interface Control Documents (ICDs), FMEA risk analysis, regulatory/safety compliance planning (CE, FCC, UL, RoHS, Machinery), industrial design, ergonomics, CMF, and DFM/DFA lifecycle optimization.
compatibility: Local shell with Python 3.10+ for structured requirements, costing, and validation utilities.
metadata:
  version: "1.0.0"
---

# Systems Engineering & Industrial Design

Ensure complex multi-disciplinary projects remain coherent, safe, usable, affordable, manufacturable, and compliant from initial concept through maintenance and revision.

## Workflow

1. **Requirements & trade-study discipline.** Translate fuzzy user goals into ranked, testable requirements (`REQ-###`) with clear MoSCoW criticality, target budgets, and verification methods. Compare at least 2–3 distinct system architectures in a weighted trade table (performance, landed cost, lead time, manufacturability, maintainability, risk) before locking design direction.
2. **Interdisciplinary Interface Control (ICD).** Maintain `interfaces.json` as the single source of truth across mechanical, electrical, firmware, software, and CGI/visual teams. Any change to a mounting boss, connector pinout, power budget, communication protocol, or coordinate frame triggers an explicit impact review across all coupled disciplines.
3. **Industrial design, ergonomics & CMF.**
   - Align proportions, grip geometry, reach envelopes, button/port access, visual hierarchy, and serviceability (tool-free or standard-fastener disassembly) to human factors.
   - Specify Color, Material, and Finish (CMF) compatible with the actual manufacturing process (print layer direction, draft angles, surface texture, UV/chemical resistance, cleanability).
   - Without a style brief, lean on the light house style in `engineer-anything/references/design-language.md` (one calm volume, honest details, one accent colour); the user's direction and function always win.
4. **Safety, FMEA & regulatory readiness.**
   - Conduct a concise Failure Modes and Effects Analysis (FMEA) for high-severity hazards: electrical shock/fire, lithium battery thermal runaway, mechanical pinch/fracture, sharp edges, thermal burns, chemical/resin exposure, and wireless/EMC interference.
   - Identify applicable regulatory frameworks early (e.g., CE/RED/LVD/EMC, FCC Part 15, UL/IEC 62368-1, RoHS/REACH, Machinery Regulation) and clearly distinguish self-checks from accredited lab certification required before commercial sale.
5. **DFM, DFA, serviceability & lifecycle.** Minimize unique fastener counts and custom parts, design poke-yoke (keyed) assembly features, document spare-part/repair paths, and track every controlled revision in `changelog.md` with an immutable SHA-256 `manifest.json`.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

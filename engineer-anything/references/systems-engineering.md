# Systems Engineering, Safety & Industrial Design

Apply on all multi-discipline projects and complete product developments to maintain architectural coherence, ergonomics, safety, regulatory readiness, and lifecycle maintainability.

## Interdisciplinary orchestration practices

- **Requirements traceability:** Every critical user need maps to a `REQ-###` entry in `requirements/product.json`, an engineering artifact, and a verification result in `validation.json`.
- **Architecture trade studies:** Before committing to detailed CAD, PCB, or code, compare 2–3 architectures across performance, landed cost (with MOQ), schedule, manufacturability, serviceability, and risk. Record rationale in `changelog.md` or an architecture decision note.
- **Interface Control Document (`interfaces.json`):** Own shared mechanical datums, electrical rails/connectors, software/firmware protocols, and 3D scene scale/axes in one versioned file. Any change to a shared interface invalidates coupled gates until re-verified.

## Safety, FMEA & compliance

Identify and mitigate high-severity failure modes early:
- **Electrical:** Mains isolation/creepage/clearance, overcurrent fusing, reverse-polarity protection, ESD/TVS protection, thermal runaway on Li-ion/LiPo cells (dedicated protection IC + NTC sensing + UL/UN38.3 compliant packs).
- **Mechanical:** Sharp edges, pinch/crush zones, structural yield/fatigue margins, fastener loosening (threadlocker/locknuts), hot surfaces (`> 48–60 °C` touch limits).
- **Chemical / additive:** Uncured photopolymer resin sensitization, IPA flammability, heated-bed/nozzle burns, VOC/particulate ventilation (ABS/ASA/resin).
- **Regulatory scope:** Flag applicable standards early (`CE` LVD/EMC/RED, `FCC Part 15`, `IEC/UL 62368-1`, `RoHS`/`REACH`, `ISO 10218`/`13849` for robotics). Clearly state that digital pre-checks do not replace accredited laboratory certification.

## Industrial design, ergonomics & DFM/DFA

- Optimize human interaction: grip dimensions, center of gravity, tactile feedback, clear port/indicator labeling, and accessible maintenance fasteners.
- Specify Color, Material, and Finish (CMF) compatible with target volume (FDM/SLA prototype vs. CNC/sheet-metal vs. injection molding).
- Reduce part count and unique fastener types; add keying/poke-yoke features so parts cannot be assembled backwards; document step-by-step assembly, disassembly, and spare parts in `assembly.md` and `bom.csv`.

# Adversarial Maker-Checker Review Protocol

Complex hardware, CGI, firmware, and hybrid designs suffer from confirmation bias when the same agent both creates and approves artifacts. **EngineerAnything** enforces a clean, provider-independent **Maker-Checker** boundary.

## Core rule: Information Isolation

The **Reviewer (Checker)** agent MUST receive ONLY:
1. `requirements/product.json` and `interfaces.json` (the measurable requirements and ICD)
2. Generated artifacts (`STEP`, `STL`, `DXF`, `GLB`, `KiCad` reports, `G-code`, `.sl1`, `fea-3d.json`, `spice-filter.json`, contact sheets, ISO drawings)
3. The review rubric for its domain

The Reviewer MUST NOT inherit the Builder's conversation rationalizations or excuses, and MUST NOT edit project source files directly.

## Standard JSON Defect Contract

Every independent review outputs a machine-checked JSON file validated via:

```bash
python3 engineer-anything/scripts/critique.py review-contract reports/maker-checker-review.json
```

Schema:
```json
{
  "reviewer_role": "DFM / PCB / CGI / Safety Reviewer",
  "target_revision": "1.0.0",
  "verdict": "approve | block",
  "findings": [
    {
      "id": "DFM-001",
      "severity": "block | warn | info",
      "discipline": "mechanical-cad | pcb-electronics | cgi-3d-assets | ...",
      "artifact": "relative/path/to/artifact",
      "issue": "Concrete measurable defect with numbers/coordinates",
      "recommendation": "Actionable fix in editable source",
      "resolved": false
    }
  ]
}
```

- `critique.py review-contract` rejects any report claiming `"verdict": "approve"` while any `"severity": "block"` finding remains unresolved (`"resolved": false`).
- Exits `2` on `"block"` (halting release promotion until the Builder patches the source and a fresh review pass approves).

## Launching Reviewers across Agent Clients

| Client | Mechanism |
| --- | --- |
| **Claude Code** | Dedicated read-only review `Agent` (no edit tools) returning the JSON contract |
| **OpenAI Codex** | Isolated `spawn_agent` reviewer with read-only workspace access |
| **Google Antigravity** | `invoke_subagent` (`TypeName: "research"`) inspecting artifacts & writing JSON verdict |
| **T3 Code** | `delegate_task` (`role: "review"`) with brief containing only requirements, ICD & artifact paths |
| **Cursor / Gemini CLI** | Fresh review session or automated CI gate running `critique.py` + `checks.py` + `pcb_review.py` |

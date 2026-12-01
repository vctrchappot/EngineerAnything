#!/usr/bin/env python3
"""Read-only BOM quote normalizer & lifecycle (NRND/EOL/stock) auditor feeding engineer.py cost."""
import argparse
import datetime
import json
from pathlib import Path

RISKY_LIFECYCLES = {"NRND", "EOL", "OBSOLETE", "LAST_TIME_BUY", "NOT_RECOMMENDED"}


def normalize_quote_snapshot(snapshot_path, requested_units=1, budget=None, currency="USD"):
    """Validate distributor quote snapshot JSON and produce an engineer.py cost-compatible file.

    Strictly read-only: never places orders or modifies distributor accounts.
    """
    raw = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    today = datetime.date.today().isoformat()
    lines = []
    risks = []

    for part in raw.get("parts", []):
        mpn = part["mpn"]
        qty_per = int(part.get("qty_per_unit", 1))
        needed = qty_per * requested_units
        lifecycle = str(part.get("lifecycle", "ACTIVE")).upper()
        stock = int(part.get("stock", 0))
        moq = int(part.get("moq", 1))
        pack = int(part.get("pack", 1))
        source = part.get("supplier", "Unknown")
        as_of = part.get("as_of", today)

        if lifecycle in RISKY_LIFECYCLES:
            risks.append({"mpn": mpn, "severity": "block", "reason": f"Lifecycle status is {lifecycle}; select active alternate"})
        if stock < max(needed, moq):
            risks.append({"mpn": mpn, "severity": "block", "reason": f"Insufficient distributor stock ({stock} < required {max(needed, moq)})"})

        tiers = [
            {"minimum": int(t["minimum"]), "unit_price": str(t["unit_price"])}
            for t in part.get("tiers", [])
        ]
        if not tiers:
            risks.append({"mpn": mpn, "severity": "warn", "reason": "No price tiers observed; landed cost will remain unknown"})

        lines.append({
            "item": f"{mpn} ({part.get('description', 'component')})",
            "needed": needed,
            "minimum": moq,
            "pack": pack,
            "tiers": tiers,
            "source": source,
            "as_of": as_of,
        })

    for extra in raw.get("fixed_charges", []):
        lines.append({
            "item": extra["item"],
            "needed": 1,
            "minimum": 1,
            "pack": 1,
            "tiers": [{"minimum": 1, "unit_price": str(extra["amount"])}],
            "source": extra.get("source", "Shipping / Fab"),
            "as_of": extra.get("as_of", today),
        })

    cost_doc = {
        "currency": raw.get("currency", currency),
        "requested_units": requested_units,
        "lines": lines,
    }
    if budget is not None:
        cost_doc["budget"] = budget

    blocking_risks = [r for r in risks if r["severity"] == "block"]
    return {
        "snapshot": str(snapshot_path),
        "part_count": len(raw.get("parts", [])),
        "risks": risks,
        "blocking_risk_count": len(blocking_risks),
        "cost_document": cost_doc,
        "pass": len(blocking_risks) == 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Read-only distributor quote snapshot JSON")
    parser.add_argument("--units", type=int, default=1)
    parser.add_argument("--budget", type=float)
    parser.add_argument("--write-cost", type=Path, help="Optional path to write cost.json for engineer.py cost")
    args = parser.parse_args()
    try:
        res = normalize_quote_snapshot(args.snapshot, requested_units=args.units, budget=args.budget)
        if args.write_cost:
            args.write_cost.parent.mkdir(parents=True, exist_ok=True)
            args.write_cost.write_text(json.dumps(res["cost_document"], indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"quote_parts: {exc}\n")


if __name__ == "__main__":
    main()

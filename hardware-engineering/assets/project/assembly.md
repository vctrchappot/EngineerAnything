# Assembly and bring-up instructions

- **Product / Revision:** `<name> v0.1.0`
- **Safety prerequisites:** Review ESD, sharp-edge, thermal, and power-limit precautions before handling.

## Required tools and consumables

- `<List hand tools, hex drivers, torque specs, adhesives, threadlocker, multimeter, current-limited PSU>`

## Mechanical assembly

1. Inspect fabricated parts against critical dimensions in `requirements/product.json`.
2. Clean support marks, burrs, or uncured resin before dry-fit.
3. Dry-fit mating interfaces and fasteners; verify clearances without forcing parts.
4. Install fasteners in sequence and verify final fit and motion.

## Electronics / firmware bring-up (if applicable)

1. Visual inspection under magnification: check solder bridges, polarity, pin-1 orientation, and damaged parts.
2. Unpowered continuity check: measure resistance across every power rail to GND before applying power.
3. Initial power-up with a current-limited supply set to `<limit> mA`; verify quiescent current and regulated rail voltages.
4. Program firmware only after power rails are confirmed within specification and explicit operator authorization is granted.
5. Execute `test-plan.md` and record dated bench measurements.

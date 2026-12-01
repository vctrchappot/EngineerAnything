# Real-World Mechanical Packaging & Feature Best Practices

Use these verified industrial design rules and reusable primitives in [`scripts/cad_features.py`](../scripts/cad_features.py) to move beyond boxy enclosures to buildable, serviceable hardware.

## 1. Brass heat-set inserts in 3D-printed polymers (Ruthex / CNC Kitchen baseline)

Never thread machine screws directly into thin FDM walls for serviceable enclosures. Use heat-set brass inserts with generous radial wall thickness (`>= 1.6–2.0 mm` around the insert OD, minimum 3–4 perimeters):

| Thread | Pilot hole Ø (mm) | Recommended boss OD (mm) | Insert length (mm) | Blind hole depth (mm) | Lead-in chamfer (mm) |
| --- | --- | --- | --- | --- | --- |
| `M2` | `3.2` | `6.4` | `4.0` | `5.0` | `0.4` |
| `M2.5` | `4.0` | `7.6` | `5.7` | `6.7` | `0.5` |
| `M3` | `4.0` (standard short/Ruthex) | `8.0` | `5.7` | `6.8` | `0.5` |
| `M4` | `5.6` | `10.5` | `8.1` | `9.5` | `0.6` |
| `M5` | `6.4` | `12.5` | `9.5` | `11.0` | `0.7` |

Always confirm the exact pilot hole diameter against your specific insert manufacturer's datasheet and print a 10-minute test coupon before the full housing.

## 2. Static axial O-ring sealing glands (Parker ORD 5700 baseline)

For splash-resistant / IP65–IP67 two-part enclosures:
- Target **15–25 % axial compression (squeeze)** and **< 85 % gland volume fill** (so the elastomer has room to deform without preventing lid closure).
- Typical baseline for a `CS = 1.5 mm` or `2.0 mm` cord O-ring:
  - Groove depth `= 0.78 * CS` (e.g., `1.17 mm` for `1.5 mm` cord; `1.55 mm` for `2.0 mm` cord)
  - Groove width `= 1.30 * CS` (e.g., `1.95 mm` for `1.5 mm` cord; `2.60 mm` for `2.0 mm` cord)
  - Minimum inside groove bend radius `>= 3.0 * CS` (never sharp 90° corners!)
- Position perimeter fasteners **outside** the O-ring path (or seal screw heads with sealing washers) and space bolts evenly (`<= 35–45 mm` pitch) to avoid lid bowing.

## 3. LiPo pouch batteries, cables & RF connectors

- **LiPo pouch swelling clearance:** Reserve **+10–15 % thickness expansion clearance** (minimum `+1.0 mm` on Z) and smooth chamfered walls with zero sharp PCB pins or screw tips facing the pouch! Include soft foam compression pad allowance.
- **Coaxial RF cables (U.FL / IPEX to SMA bulkhead):** Respect minimum bend radius (`>= 5–8 mm` for 1.13 mm coax; `>= 12 mm` for RG316) and provide a dedicated routing channel so the lid cannot pinch the coax. Keep **>= 10–15 mm metal/copper keepout** around PCB/chip antennas.
- **USB-C / FPC flex cables:** Model the **entire overmolded plug boot** (`>= 12.5 × 6.8 mm` clearance recess for standard USB-C cables), not just the bare steel receptacle shell (`9.0 × 3.2 mm`), otherwise real user cables will not seat!

## 4. Multi-plate CNC carbon fiber & lofted aerodynamic ducts

- **CNC carbon/aluminum multi-plate frames (FPV / robotics):** Use interlocking tab-and-slot joints (`+0.10–0.15 mm` CNC clearance), dogbone or `R >= 1.2 mm` internal reliefs on slots, symmetric weight-reduction trusses keeping `>= 3.5 mm` structural webs around motor/arm roots, and aluminum/titanium M2/M3 standoffs.
- **Lofted aerodynamic fan ducts:** Keep smooth cross-sectional area progression (avoid abrupt area drops > 30% or sharp turns < 1.5× hydraulic diameter), include an inlet bellmouth radius (`>= 6–10 mm`) to cut intake turbulence/noise, match exact COTS fan bolt pitches (e.g. 120 mm fan = `105.0 × 105.0 mm` pitch, `4× Ø4.5 mm` holes, `Ø116 mm` bore), and verify wall thickness (`>= 2.0–2.4 mm` for rigid FDM ducts).

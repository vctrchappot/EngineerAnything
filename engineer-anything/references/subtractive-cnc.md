# Subtractive Manufacturing (CNC, Laser, Waterjet & Sheet Metal)

Apply when parts are manufactured by 3/5-axis CNC milling, turning, laser cutting, waterjet cutting, plasma cutting, or press-brake sheet-metal forming.

## CNC milling & turning rules

- **Internal vertical corners:** Every internal pocket corner must have a fillet radius strictly greater than the planned cutter radius (`R_corner >= 1.15 * R_tool`; avoid `R < 1.5 mm` unless micro-milling is justified).
- **Pocket depth:** Keep pocket depth `<= 4x` tool diameter (`<= 6x` max with reduced feeds) to avoid chatter and deflection.
- **Wall & floor thickness:** Metals `>= 0.8–1.0 mm` minimum (`>= 1.5 mm` preferred); engineering plastics (POM/PEEK/Nylon) `>= 1.5–2.0 mm`.
- **Holes & threads:** Use standard drill diameters; keep tapped blind holes `<= 3x` nominal diameter with thread relief/bottom clearance (`>= 2–3` pitches past effective thread depth).
- **Setups & datums:** Orient features to minimize flip operations; specify clear primary/secondary/tertiary datums and realistic tolerances (standard CNC `±0.125 mm`; call out tighter tolerances only on true mating fits to control cost).

## Laser / waterjet cutting & sheet metal

- **2D DXF hygiene:** Export R2010/R2018 DXF in explicit `mm` units, `1:1` scale, closed contours, zero duplicate/overlapping lines, and separate layers for cut, etch/mark, and bend centerlines.
- **Minimum features:** Webs and hole diameters `>= 1.0x` sheet thickness (fiber laser) or `>= 1.5x` thickness (waterjet).
- **Sheet-metal bending:** Inside bend radius `>= 1.0x` thickness (check alloy ductility — e.g., 5052-H32 bends cleanly; 6061-T6 cracks at tight radii). Keep holes/slots `>= 2.5 * t + R_bend` away from bend lines and add corner bend reliefs (`width >= t`, `depth >= t + R_bend`).

## Automated DXF audit (`scripts/dxf_audit.py`)

| Check | Code | Severity |
| --- | --- | --- |
| `$INSUNITS` missing / not mm | `DXF_UNITS` | block if unitless, else warn |
| Dangling endpoints in LINE/ARC/polyline chains | `DXF_OPEN_CONTOURS` | block |
| Same contour drawn twice | `DXF_DUPLICATE_CONTOURS` | warn |
| Unfilleted internal corner (profile reflex corner or pocket corner), CNC only | `DXF_SHARP_INTERNAL_CORNERS` | warn |
| Arc radius below cutter radius, CNC only | `DXF_ARC_UNDER_TOOL_RADIUS` | warn |
| Hole below smallest drill (CNC) or below `ratio × t` (laser 1.0, waterjet 1.5) | `DXF_SMALL_HOLE` | warn |
| Holes below cutter Ø (must be drilled) | `DXF_DRILLED_HOLES` | info |
| SPLINE / ELLIPSE / other entities not geometrically checked | `DXF_UNAUDITED_ENTITIES` | warn |
| More than one outer profile in a single-part DXF | `DXF_PROFILE_COUNT` | warn |

Contours are classified by nesting depth (even = material inside, odd = pocket/cutout), so the corner check works for any winding direction. Limits: no kerf/lead-in simulation, no minimum web-width check, and splines are not approximated. A `pass` verdict means the file is CAM-clean, not that the part meets its function.

## Deliverable package

Deliver editable CAD source, `STEP` (AP214), verified `DXF` (for 2D/sheet parts), material/finish spec (alloy, temper, deburr, anodize/powder coat), structural calculation report, and explicit tolerance callouts. Require user authorization before uploading private files to JLCNC, SendCutSend, or PCBWay or running machine G-code.

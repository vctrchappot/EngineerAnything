#!/usr/bin/env python3
"""Invented demo assembly for product renderings: 3 printed parts, 8 fasteners, all placed by ``cad_features``.

    python build_demo.py [OUT_DIR]        # default: this folder; needs build123d (engineer.py setup --profile cad)

* ``base``    tray 100 x 70 x 30 mm; two corner bosses with side-loaded M3 nut traps; 2 x M4 counterbores
              in the floor, screws come from below.
* ``bracket`` L-bracket on the tray floor; M4 nut traps open to the top.
* ``lid``     4 mm cover with a locating lip and 2 x M3 countersinks (DIN 7991).

Fasteners: 2 x ISO 4762 M4, 2 x DIN 934 M4, 2 x DIN 7991 M3, 2 x DIN 934 M3. Every screw and nut is recorded
with its position by the same call that cuts its hole (``bom-fasteners.json`` -> ``placements``), so the
rendering puts them exactly on the hole axes. All parts are built in the assembly frame.
"""
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cad_features as cf  # noqa: E402
from build123d import Align, Axis, Box, Cylinder, Pos, Rot, export_stl, fillet  # noqa: E402

BASE = (Align.CENTER, Align.CENTER, Align.MIN)
W, D, H = 100.0, 70.0, 30.0            # base outside
WALL, FLOOR = 3.0, 8.0
LID_T, LIP_H, LIP_W, LIP_GAP = 4.0, 2.0, 1.6, 0.3
BOSS = 14.0
LID_HOLES = [(-40.0, -25.0, "+x"), (40.0, 25.0, "-x")]   # diagonal corners, nut slot towards the inside
LID_NUT_Z = 20.0
BRACKET_HOLES = [(-16.0, -6.0), (16.0, -6.0)]
FOOT = (50.0, 24.0, 8.0)                # x, y, z of the bracket foot (centre y = -4)
UPRIGHT = (50.0, 5.0, 11.0)


def build():
    cf.BOM.clear()
    parts = {}

    with cf.BOM.part("base"):
        base = cf.rounded_rect_prism(0, 0, 0, W, D, H, 6.0)
        base -= cf.rounded_rect_prism(0, 0, FLOOR, W - 2 * WALL, D - 2 * WALL, H, 3.0)
        for x, y, slot in LID_HOLES:
            # the corner boss fills the inner corner; its centre is the screw axis
            cx = (W / 2 - WALL - BOSS / 2) * (1 if x > 0 else -1)
            cy = (D / 2 - WALL - BOSS / 2) * (1 if y > 0 else -1)
            assert (cx, cy) == (x, y), "screw axis must be the boss centre"
            base += Pos(cx, cy, FLOOR) * Box(BOSS, BOSS, H - FLOOR, align=BASE)
            base -= cf.clearance_hole("M3", x, y, H, H - 12.0)
            # nut already counted by the countersink in the lid (nut=True) -> record=False, but place it
            base -= cf.nut_trap("M3", x, y, LID_NUT_Z, slot_dir=slot, slot_length=12.0, max_bridge_mm=10.0,
                                record=False)
        nut4 = cf.nut_dims("M4", "din934")["h"] + 0.3
        nut4_floor = FLOOR + FOOT[2] - nut4                      # bracket nut pocket floor (open top)
        for x, y in BRACKET_HOLES:
            base -= cf.counterbore("M4", x, y, 0.0, FLOOR, axis="+z", clamp_mm=nut4_floor)
        base = fillet(base.edges().group_by(Axis.Z)[0], 1.0)  # soften the bottom outline
    parts["base"] = base

    with cf.BOM.part("bracket"):
        fx, fy, fz = FOOT
        bracket = Pos(0, -4.0, FLOOR) * Box(fx, fy, fz, align=BASE)
        bracket += Pos(0, -4.0 + fy / 2 - UPRIGHT[1] / 2, FLOOR + fz) * Box(*UPRIGHT, align=BASE)
        bracket -= Pos(0, 8.0, FLOOR + fz + UPRIGHT[2] / 2 + 0.5) * Rot(90, 0, 0) * Cylinder(3.5, 20)
        for x, y in BRACKET_HOLES:
            bracket -= cf.clearance_hole("M4", x, y, FLOOR + fz, fz)
            bracket -= cf.nut_trap("M4", x, y, nut4_floor, record=False)
        bracket = fillet(bracket.edges().filter_by(Axis.Z).group_by(Axis.Y)[-1], 1.0)
    parts["bracket"] = bracket

    with cf.BOM.part("lid"):
        lid = cf.rounded_rect_prism(0, 0, H, W, D, LID_T, 6.0)
        iw, idp = W - 2 * WALL - 2 * LIP_GAP, D - 2 * WALL - 2 * LIP_GAP
        lip = cf.rounded_rect_prism(0, 0, H - LIP_H, iw, idp, LIP_H, 2.7)
        lip -= cf.rounded_rect_prism(0, 0, H - LIP_H - 1, iw - 2 * LIP_W, idp - 2 * LIP_W, LIP_H + 2, 1.5)
        for x, y, _ in LID_HOLES:                       # lip clears the bosses
            cx = (W / 2 - WALL - BOSS / 2) * (1 if x > 0 else -1)
            cy = (D / 2 - WALL - BOSS / 2) * (1 if y > 0 else -1)
            lip -= Pos(cx, cy, H - LIP_H - 1) * Box(BOSS + 2 * LIP_GAP + 2, BOSS + 2 * LIP_GAP + 2, LIP_H + 2, align=BASE)
        lid += lip
        lid = fillet(lid.edges().group_by(Axis.Z)[-1], 1.2)
        nut3_top = LID_NUT_Z + cf.nut_dims("M3", "din934")["h"]
        for x, y, _ in LID_HOLES:
            lid -= cf.countersink("M3", x, y, H + LID_T, LID_T, clamp_mm=H + LID_T - nut3_top)
    parts["lid"] = lid
    return parts


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    parts = build()
    report = {}
    for name, solid in parts.items():
        export_stl(solid, str(out / f"{name}.stl"), tolerance=0.02, angular_tolerance=0.15)
        bb = solid.bounding_box()
        report[name] = {"valid": solid.is_valid, "solids": len(solid.solids()), "volume_mm3": round(solid.volume, 1),
                        "bbox_mm": [round(v, 2) for v in (bb.min.X, bb.min.Y, bb.min.Z, bb.max.X, bb.max.Y, bb.max.Z)]}
    bom = cf.BOM.write_json(out / "bom-fasteners.json")
    report["fasteners"] = {"items": [(r["item"], r["qty"]) for r in bom["items"]], "placements": len(bom["placements"])}
    print(json.dumps(report, indent=2))
    ok = all(r["valid"] and r["solids"] == 1 for k, r in report.items() if k != "fasteners")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())

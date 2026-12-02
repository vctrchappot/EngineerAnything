#!/usr/bin/env python3
"""Example: mounting plate with 4 side-loaded nut traps and 4 countersunk screw holes (WP3 building blocks).

Usage: python plate_nut_traps.py OUT_DIR [--size M3] [--thickness 8] [--width 80] [--depth 60] [--pitch-x 60]
       [--pitch-y 40] [--layer 0.2]
Writes plate.step, plate.stl, bom-fasteners.json and plate-report.json. Every dimension is a parameter.
"""
import argparse
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cad_features as cf  # noqa: E402
from build123d import Align, Box, export_step, export_stl  # noqa: E402


def build(size="M3", thickness=8.0, width=80.0, depth=60.0, pitch_x=60.0, pitch_y=40.0, layer_mm=0.2,
          mate_mm=3.0, base_mm=3.0):
    """Plate with two hole patterns.

    * Inner pattern (pitch_x/2 x pitch_y): nut traps with side slots for ISO 4762 screws coming from a
      ``mate_mm`` thick part screwed on top. The nut sits under a 2 mm roof.
    * Outer pattern (pitch_x x pitch_y): countersinks to fix the plate on a ``base_mm`` thick base with nuts below.
    """
    cf.BOM.clear()
    t = cf.fdm_rules.snap_layers(thickness, layer_mm)[0]             # Z dimensions snap to layers
    plate = Box(width, depth, t, align=(Align.CENTER, Align.CENTER, Align.MIN))
    nut_h = cf.nut_dims(size, "din934")["h"] + 0.3
    floor = cf.fdm_rules.snap_layers(t - nut_h - 2.0, layer_mm)[0]    # nut pocket floor; >= 2 mm roof above
    inner = [(sx * pitch_x / 4, sy * pitch_y / 2) for sy in (-1, 1) for sx in (-1, 1)]
    outer = [(sx * pitch_x / 2, sy * pitch_y / 2) for sy in (-1, 1) for sx in (-1, 1)]
    roof = t - floor - nut_h
    for x, y in inner:
        plate -= cf.nut_trap(size, x, y, floor, slot_dir="+y" if y > 0 else "-y", max_bridge_mm=10.0)
        plate -= cf.clearance_hole(size, x, y, t, t)
        cf.record_screw(size, "ISO 4762", clamp_mm=mate_mm + roof, nut=True)
    for x, y in outer:
        plate -= cf.countersink(size, x, y, t, t, clamp_mm=t + base_mm)
    return plate, {"thickness_mm": t, "nut_pocket_floor_mm": floor, "roof_over_nut_mm": round(roof, 3),
                   "nut_traps": inner, "countersinks": outer}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--size", default="M3")
    ap.add_argument("--thickness", type=float, default=8.0)
    ap.add_argument("--width", type=float, default=80.0)
    ap.add_argument("--depth", type=float, default=60.0)
    ap.add_argument("--pitch-x", type=float, default=60.0)
    ap.add_argument("--pitch-y", type=float, default=40.0)
    ap.add_argument("--layer", type=float, default=0.2)
    a = ap.parse_args()
    part, info = build(a.size, a.thickness, a.width, a.depth, a.pitch_x, a.pitch_y, a.layer)
    a.out.mkdir(parents=True, exist_ok=True)
    export_step(part, str(a.out / "plate.step"))
    export_stl(part, str(a.out / "plate.stl"), tolerance=0.01, angular_tolerance=0.1)
    bom = cf.BOM.write_json(a.out / "bom-fasteners.json")
    bb = part.bounding_box()
    report = {"valid": part.is_valid, "solids": len(part.solids()), "volume_mm3": round(part.volume, 2),
              "bbox_mm": [round(bb.size.X, 3), round(bb.size.Y, 3), round(bb.size.Z, 3)], **info,
              "fasteners": bom["items"]}
    (a.out / "plate-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] and report["solids"] == 1 else 2


if __name__ == "__main__":
    sys.exit(main())

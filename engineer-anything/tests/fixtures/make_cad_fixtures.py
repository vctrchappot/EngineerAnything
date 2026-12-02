#!/usr/bin/env python3
"""Regenerate the WP3 building-block STL fixtures (needs build123d): python make_cad_fixtures.py [OUT_DIR].

Each fixture is a 20 x 20 x 10 mm block (or a 2D union extruded 3 mm) with one feature cut, so tests can
check validity and the measured diameters against the catalogue without build123d.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import cad_features as cf  # noqa: E402
from build123d import Align, Box, Circle, Pos, Rectangle, export_stl, extrude  # noqa: E402

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def block():
    return Box(20, 20, 10, align=BASE)


def fixtures():
    yield "clearance_m4", block() - cf.clearance_hole("M4", 0, 0, 10, 10)
    yield "nut_trap_m3_slot", block() - cf.nut_trap("M3", 0, 0, 3.0, slot_dir="+y") - cf.clearance_hole("M3", 0, 0, 10, 10)
    yield "countersink_m3", block() - cf.countersink("M3", 0, 0, 10, 10)
    yield "counterbore_m4", block() - cf.counterbore("M4", 0, 0, 10, 10)
    boss, cut = cf.heat_set_boss(0, 0, 0, 10, "M3")
    yield "heat_set_m3", boss - cut
    shapes = [Rectangle(30, 8), Pos(12, 8) * Rectangle(6, 20), Pos(-12, -6) * Circle(5)]
    yield "rounded_union_r2", extrude(cf.rounded_union(shapes, 2.0), 3)


def main(out=HERE):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    for name, part in fixtures():
        assert part.is_valid and len(part.solids()) == 1, name
        export_stl(part, str(out / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.2)
        meta[name] = {"volume_mm3": round(part.volume, 3)}
    (out / "cad_fixtures.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1] if len(sys.argv) > 1 else HERE), indent=2))

"""Reference (and deliberately broken) solutions used to validate the grader. Never shown to agents.

usage: reference.py OUTDIR [--broken]
"""
import json
import sys
from pathlib import Path

from build123d import Align, Axis, Box, Cylinder, Pos, Rot, export_step, export_stl

out = Path(sys.argv[1]) / "out"
broken = "--broken" in sys.argv
out.mkdir(parents=True, exist_ok=True)

hole_d = 2.6 if broken else 3.4
opening = 14.0 if broken else 10.0
base = Box(40, 12, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
web = Box(17, 12, 9, align=(Align.CENTER, Align.CENTER, Align.MIN))
ring = Pos(0, 0, 9) * Rot(90, 0, 0) * Cylinder(8.5, 12)
part = base + web + ring
part -= Pos(0, 0, 9) * Rot(90, 0, 0) * Cylinder(6.5, 14)
part -= Pos(0, 0, 9 if broken else 9 + 4.15) * Box(opening, 14, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
for x in (-15, 15):
    part -= Pos(x, 0, 0) * Cylinder(hole_d / 2, 10)

export_step(part, str(out / "clip.step"))
export_stl(part, str(out / "clip.stl"), tolerance=0.01, angular_tolerance=0.1)
(out / "result.json").write_text(json.dumps({
    "volume_mm3": round(part.volume, 1), "hole_diameter_mm": hole_d, "snap_opening_mm": opening,
    "min_wall_mm": 2.0, "print_orientation": "Wandfläche auf dem Bett",
}), encoding="utf-8")
(out / "README.md").write_text(
    "# Kabelhalter\n\nPETG, 0,2 mm Schichthöhe, 4 Perimeter, 30 % Infill. Orientierung: Wandfläche auf dem Bett.\n\n"
    "Stückliste: 2 × M3 ISO 4762 Zylinderkopfschraube.\n", encoding="utf-8")

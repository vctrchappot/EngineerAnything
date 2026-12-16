"""Reference (dovetail, 0.2 mm gap) and broken (planar butt cut, no gap) solutions. usage: reference.py OUTDIR [--broken]"""
import sys
from pathlib import Path

from build123d import Align, Box, Polygon, Pos, export_step, export_stl, extrude, import_step

TASK = Path(__file__).resolve().parent
out = Path(sys.argv[1]) / "out"
broken = "--broken" in sys.argv
(out / "assembly").mkdir(parents=True, exist_ok=True)
(out / "print").mkdir(parents=True, exist_ok=True)
rail = import_step(str(TASK / "inputs" / "rail.step"))


def half(x0, x1):
    return Pos((x0 + x1) / 2, 0, 5) * Box(x1 - x0, 60, 20)


if broken:
    left, right = rail & half(-200, 0), rail & half(0, 200)
else:
    g = 0.2
    tongue = extrude(Polygon((-0.1, -5), (12, -8), (12, 8), (-0.1, 5), align=None), 10)
    socket = extrude(Polygon((-1, -5 - g), (12 + g, -8 - g), (12 + g, 8 + g), (-1, 5 + g), align=None), 10)
    left = (rail & half(-200, -g / 2)) + (rail & tongue)
    right = (rail & half(g / 2, 200)) - socket

readme = "# Schiene\n\nPETG, flach liegend drucken, 4 Perimeter. Zusammenstecken: Schwalbenschwanz von oben einschieben.\n"
(out / "README.md").write_text(readme, encoding="utf-8")
for i, p in enumerate((left, right), 1):
    export_step(p, str(out / "assembly" / f"part_{i}.step"))
    export_stl(p, str(out / "print" / f"part_{i}.stl"), tolerance=0.01, angular_tolerance=0.1)

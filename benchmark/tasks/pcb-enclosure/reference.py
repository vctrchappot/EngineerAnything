"""Reference and broken enclosure. usage: reference.py WORKDIR [--broken]
broken = solid domes without insert bores and a USB cut-out sized only for the receptacle."""
import json
import sys
from pathlib import Path

from build123d import Align, Box, Cylinder, Pos, Rot, export_step, export_stl

TASK = Path(__file__).resolve().parent
sys.path.insert(0, str(TASK))
import truth  # noqa: E402

wd = Path(sys.argv[1])
broken = "--broken" in sys.argv
out = wd / "out"
(out / "print").mkdir(parents=True, exist_ok=True)
W = 2.4
ix0, ix1, iy, iz0, iz1, split = -31.0, 31.5, 21.0, -3.5, 13.5, 6.0
C = (Align.CENTER, Align.CENTER, Align.MIN)


def shell(z0, z1):
    outer = Pos((ix0 + ix1) / 2, 0, z0) * Box(ix1 - ix0 + 2 * W, 2 * iy + 2 * W, z1 - z0, align=C)
    lo, hi = max(z0, iz0), min(z1, iz1)
    inner = Pos((ix0 + ix1) / 2, 0, lo) * Box(ix1 - ix0, 2 * iy, hi - lo, align=C)
    return outer - inner


base = shell(iz0 - W, split)
lid = shell(split, iz1 + W)
for x, y in truth.HOLES:
    dome = Pos(x, y, iz0) * Cylinder(3.2, -iz0, align=C)
    base += dome
    if not broken:
        base -= Pos(x, y, -4.5) * Cylinder(1.8, 4.5, align=C)
if broken:
    cut = Pos(31.5, 0, 1.6 - 0.25) * Box(10, 9.5, 3.8, align=(Align.MIN, Align.CENTER, Align.MIN))
else:
    cut = Pos(30.0, 0, 3.25 - 3.6) * Box(10, 12.9, 7.2, align=(Align.MIN, Align.CENTER, Align.MIN))
base -= cut
lid -= cut
export_step(base, str(out / "base.step"))
export_step(lid, str(out / "lid.step"))
export_stl(Pos(0, 0, -(iz0 - W)) * base, str(out / "print" / "base.stl"), tolerance=0.01)
export_stl(Pos(0, 0, iz1 + W) * Rot(180, 0, 0) * lid, str(out / "print" / "lid.stl"), tolerance=0.01)
(out / "result.json").write_text(json.dumps({"min_clearance_mm": 0.9, "wall_mm": W, "standoff_height_mm": 3.5}))
(out / "README.md").write_text("Stückliste: 4 × M2,5 Gewindeeinsatz, 4 × M2,5 × 6 Schraube.\n")

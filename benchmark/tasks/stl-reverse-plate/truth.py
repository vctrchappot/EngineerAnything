"""Ground truth for stl-reverse-plate (never shown to agents).

original(): the part as it exists (4 mm). target(): the requested revision (6 mm, M4 counterbores).
make_input() writes the original as a coarse STL in an arbitrary pose.
"""
import math
from pathlib import Path

from build123d import (Align, Box, Cylinder, Location, Pos, Rot, SlotCenterToCenter, export_stl, extrude,
                       fillet, Axis)

CORNER_HOLES = [(40, 26), (-40, 26), (-40, -26), (40, -26)]
BORE = (6.0, 0.0, 11.0)               # x, y, radius
PCD_R, PCD_HOLE_R = 17.0, 1.6
PCD_ANGLES = (90, 210, 330)
SLOT = (-25.0, -4.0, 14.0, 5.0, 30.0)  # cx, cy, c-c, width, angle
POCKET = (-20.0, 18.0, 20.0, 12.0, 1.5)  # cx, cy, lx, ly, depth from top


def plate(thickness: float, counterbore: bool):
    p = Box(96, 64, thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    p = fillet(p.edges().filter_by(Axis.Z), 6)
    for x, y in CORNER_HOLES:
        p -= Pos(x, y, 0) * Cylinder(2.25, 50)
        if counterbore:
            p -= Pos(x, y, thickness - 4.4) * Cylinder(4.0, 4.4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    bx, by, br = BORE
    p -= Pos(bx, by, 0) * Cylinder(br, 50)
    for a in PCD_ANGLES:
        p -= Pos(bx + PCD_R * math.cos(math.radians(a)), by + PCD_R * math.sin(math.radians(a)), 0) * Cylinder(PCD_HOLE_R, 50)
    cx, cy, cc, w, ang = SLOT
    p -= Pos(cx, cy, -1) * Rot(0, 0, ang) * extrude(SlotCenterToCenter(cc, w), thickness + 2)
    px, py, lx, ly, d = POCKET
    p -= Pos(px, py, thickness - d) * Box(lx, ly, d + 1, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p


def original():
    return plate(4.0, False)


def target():
    return plate(6.0, True)


def make_input():
    out = Path(__file__).parent / "inputs"
    posed = Location((137.2, -41.5, 18.3), (1, 0.4, 0.2), 117) * original()
    export_stl(posed, str(out / "adapter_plate.stl"), tolerance=0.05, angular_tolerance=0.25)


if __name__ == "__main__":
    make_input()
    print(original().volume, target().volume)

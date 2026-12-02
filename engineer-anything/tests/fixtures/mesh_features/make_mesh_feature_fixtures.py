#!/usr/bin/env python3
"""Regenerate WP5 fixtures (needs build123d). truth.json holds the exact design values."""
import json
import sys
from pathlib import Path

from build123d import Align, Cylinder, Pos, RectangleRounded, export_stl, extrude

HERE = Path(__file__).resolve().parent
BASE = (Align.CENTER, Align.CENTER, Align.MIN)
OX, OY = 1.23, -0.77                     # patterns are not centred on the origin on purpose
A = [(OX + sx * 50.0, OY + sy * 30.0) for sy in (-1, 1) for sx in (-1, 1)]   # 4 x Ø4.5 through
B = [(OX + sx * 35.0, OY + sy * 20.0) for sy in (-1, 1) for sx in (-1, 1)]   # 4 x Ø3.4 + Ø6.5 x 2 counterbore
BLIND = (OX + 7.5, OY + 4.25)                                                  # Ø5 x 3 deep from the top


def plate(shift=(0.0, 0.0), width=120.0, depth=80.0):
    part = extrude(RectangleRounded(width, depth, 6.0), 5.0)
    for i, (x, y) in enumerate(A):
        dx, dy = shift if i == 0 else (0.0, 0.0)
        part -= Pos(x + dx, y + dy, -1) * Cylinder(2.25, 7, align=BASE)
    for x, y in B:
        part -= Pos(x, y, -1) * Cylinder(1.7, 7, align=BASE)
        part -= Pos(x, y, 3.0) * Cylinder(3.25, 3, align=BASE)
    part -= Pos(*BLIND, 2.0) * Cylinder(2.5, 4, align=BASE)
    return part


def main(out=HERE):
    out = Path(out)
    for name, part in (("reference", plate()), ("candidate_same_holes", plate(width=130.0, depth=86.0)),
                       ("candidate_shifted", plate(shift=(0.2, 0.0)))):
        assert part.is_valid and len(part.solids()) == 1
        export_stl(part, str(out / f"{name}.stl"), tolerance=0.02, angular_tolerance=0.35)
    truth = {"A": {"d": 4.5, "centers": A, "pitch": [100.0, 60.0]},
             "B": {"d": 3.4, "centers": B, "pitch": [70.0, 40.0], "counterbore_d": 6.5, "counterbore_depth": 2.0},
             "blind": {"d": 5.0, "center": BLIND, "depth": 3.0},
             "outline": {"size": [120.0, 80.0], "corner_radius": 6.0}, "thickness": 5.0}
    (out / "truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE)

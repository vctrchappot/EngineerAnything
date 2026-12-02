#!/usr/bin/env python3
"""Regenerate the WP4 printability STL fixtures (needs build123d). Ground truth is in the comments."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
import cad_features as cf  # noqa: E402
from build123d import Align, Box, Pos, export_stl  # noqa: E402

B = (Align.MIN, Align.MIN, Align.MIN)


def fixtures():
    # (a) Half-lap: left half full height, right half only z 3..6 -> floats 3 mm above the bed, one-sided
    yield "floating_half_lap", Box(30, 10, 6, align=B) + Pos(30, 0, 3) * Box(30, 10, 3, align=B)
    # (b) 60x50x3 plate with a 36x20 window; a 4 mm wide rib (z 3..8) crosses the window along X -> 36 mm bridge
    plate = Box(60, 50, 3, align=B) - Pos(12, 15, -1) * Box(36, 20, 5, align=B)
    yield "rib_over_window", plate + Pos(5, 23, 3) * Box(50, 4, 5, align=B)
    # (c) support-free: block with a side-loaded M3 nut trap (5.9 mm roof bridge) and clearance hole
    block = Box(20, 20, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
    yield "nut_trap_ok", block - cf.nut_trap("M3", 0, 0, 3.0, slot_dir="+y") - cf.clearance_hole("M3", 0, 0, 10, 10)
    # (c) support-free: 10 mm ledge at z=10 carried by a 45 deg wedge
    yield "chamfered_ledge", _ledge()


def _ledge():
    """20x20x20 block with a 10 mm ledge at z=10 carried by a 45 deg wedge (no support needed)."""
    from build123d import BuildPart, BuildSketch, Plane, Polygon, extrude
    with BuildPart() as bp:
        with BuildSketch(Plane.XZ):
            Polygon((0, 0), (20, 0), (30, 10), (30, 20), (0, 20), align=None)
        extrude(amount=-20)
    return bp.part


def main(out=HERE):
    for name, part in fixtures():
        assert part.is_valid and len(part.solids()) == 1, name
        export_stl(part, str(Path(out) / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.2)
        print(name, round(part.volume, 1), part.bounding_box().size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE)

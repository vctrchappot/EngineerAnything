"""Creates inputs/rail.step and inputs/rail.stl (run once; the result is committed with the task)."""
from pathlib import Path

from build123d import Align, Box, Cylinder, Pos, SlotCenterToCenter, extrude, export_step, export_stl

HOLES = [(-105, 0), (-35, 0), (35, 0), (105, 0)]
rail = Box(230, 40, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
for x, y in HOLES:
    rail -= Pos(x, y, 0) * Cylinder(2.75, 30)
rail -= Pos(70, 12, 0) * extrude(SlotCenterToCenter(20, 6), 30)
rail -= Pos(-70, -12, 0) * extrude(SlotCenterToCenter(20, 6), 30)
out = Path(__file__).parent / "inputs"
export_step(rail, str(out / "rail.step"))
export_stl(rail, str(out / "rail.stl"), tolerance=0.01, angular_tolerance=0.1)
print(rail.volume)

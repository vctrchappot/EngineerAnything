"""PCB model for pcb-enclosure (inputs/pcb.step) and the facts the grader checks against."""
from pathlib import Path

from build123d import Align, Box, Compound, Cylinder, Pos, export_step

BOARD = (60.0, 40.0, 1.6)            # board bottom at z = 0, centred on the origin
HOLES = [(26, 16), (-26, 16), (-26, -16), (26, -16)]
HOLE_R = 1.35
USB_FACE_X = 30.8                     # receptacle mouth (0.8 mm overhang)
USB = dict(x0=23.4, x1=30.8, y=9.0, z0=1.6, z1=4.9)
PLUG = dict(y=12.5, z=7.0, zc=3.25)   # overmold of the mating plug, centred on the receptacle


def components():
    ab = Align.MIN
    return {
        "board": Box(*BOARD, align=(Align.CENTER, Align.CENTER, ab)) - sum(
            (Pos(x, y, 0) * Cylinder(HOLE_R, 10) for x, y in HOLES[1:]), Pos(*HOLES[0], 0) * Cylinder(HOLE_R, 10)),
        "usb_c": Pos(USB["x0"], -USB["y"] / 2, USB["z0"]) * Box(USB["x1"] - USB["x0"], USB["y"], USB["z1"] - USB["z0"],
                                                                 align=(ab, ab, ab)),
        "capacitor": Pos(-12, 8, 1.6) * Cylinder(4.0, 11.0, align=(Align.CENTER, Align.CENTER, ab)),
        "header": Pos(-15, -14, 1.6) * Box(10.16, 2.54, 8.5, align=(Align.CENTER, Align.CENTER, ab)),
        "bottom_ic": Pos(5, 0, 0) * Box(5, 5, 1.2, align=(Align.CENTER, Align.CENTER, Align.MAX)),
    }


if __name__ == "__main__":
    parts = components()
    for name, s in parts.items():
        s.label = name
    export_step(Compound(children=list(parts.values())), str(Path(__file__).parent / "inputs" / "pcb.step"))
    print({k: round(v.volume, 1) for k, v in parts.items()})

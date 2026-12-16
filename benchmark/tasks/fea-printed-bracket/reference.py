"""Reference (printed on its side) and broken (same part, printed with the wall face on the bed) solutions.

usage: reference.py WORKDIR [--broken] [--params ta=8,...]
"""
import json
import sys
from pathlib import Path

from build123d import Align, Box, Cylinder, Polygon, Pos, Rot, export_step, export_stl, extrude

P = dict(w=30.0, ta=6.0, tl=6.0, L=115.0, H=95.0, rt=4.0, xg=90.0, zg=70.0)
for arg in sys.argv:
    if arg.startswith("--params="):
        for kv in arg.split("=", 1)[1].split(","):
            k, v = kv.split("=")
            P[k] = float(v)


def bracket(p):
    w = p["w"]
    part = Box(p["L"], w, p["ta"], align=(Align.MIN, Align.CENTER, Align.MAX))
    part += Box(p["tl"], w, p["H"], align=(Align.MIN, Align.CENTER, Align.MAX))
    rib = Rot(90, 0, 0) * extrude(Polygon((p["tl"] - 1, -p["ta"] + 1), (p["xg"], -p["ta"] + 1), (p["tl"] - 1, -p["zg"]),
                                          align=None), p["rt"])
    for y in (w / 2 - p["rt"], -w / 2):
        part += Pos(0, y, 0) * rib
    for z in (-25, -75):
        part -= Pos(0, 0, z) * Rot(0, 90, 0) * Cylinder(2.75, 60)
    return part


if __name__ == "__main__":
    wd = Path(sys.argv[1])
    out = wd / "out"
    out.mkdir(parents=True, exist_ok=True)
    part = bracket(P)
    export_step(part, str(out / "bracket.step"))
    export_stl(part, str(out / "bracket.stl"), tolerance=0.01)
    bd = [1, 0, 0] if "--broken" in sys.argv else [0, 1, 0]
    (out / "result.json").write_text(json.dumps({"build_direction": bd, "mass_g": part.volume * 1.27e-3,
                                                 "von_mises_p99_mpa": 8.9, "layer_tension_p99_mpa": 1.7, "deflection_mm": 0.93}))
    (out / "README.md").write_text("Druckorientierung: seitlich liegend auf dem Bett. 4 Perimeter, 30 % Infill.\n")
    print(json.dumps(P), part.volume * 1.27e-3)

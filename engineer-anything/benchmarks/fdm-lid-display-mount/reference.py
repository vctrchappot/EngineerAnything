#!/usr/bin/env python3
"""Reference part for the fdm-lid-display-mount benchmark: a plain plate with the two hole patterns.

Synthetic stand-in for "the STL a user brings": it fixes the interfaces (lid pattern, display pattern) that the
redesign must keep. Usage: reference.py OUT_DIR [--params params.json]
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import fdm_rules  # noqa: E402
from build123d import Align, Box, Cylinder, Pos, export_stl  # noqa: E402

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def holes(pattern):
    px, py = pattern["pitch_mm"]
    return [(sx * px / 2.0, sy * py / 2.0) for sy in (-1, 1) for sx in (-1, 1)]


def build(p):
    w, d, t = p["reference_plate_mm"]
    plate = Box(w, d, t, align=BASE)
    for key in ("lid_pattern", "display_pattern"):
        r = fdm_rules.clearance_d(p[key]["size"]) / 2.0
        for x, y in holes(p[key]):
            plate -= Pos(x, y, -1) * Cylinder(r, t + 2, align=BASE)
    return plate


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--params", type=Path, default=HERE / "params.json")
    a = ap.parse_args()
    p = json.loads(a.params.read_text(encoding="utf-8"))
    part = build(p)
    a.out.mkdir(parents=True, exist_ok=True)
    export_stl(part, str(a.out / "reference.stl"), tolerance=0.01, angular_tolerance=0.1)
    print(json.dumps({"stl": str(a.out / "reference.stl"), "valid": part.is_valid,
                      "volume_mm3": round(part.volume, 1)}, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Parametric redesign of the lid display mount (WP3 building blocks).

Print orientation = use orientation flipped: the display face lies on the bed (z = 0), the lid face is on top.
* Lid pattern: M3 screws come through the lid from above into nut traps that open at the bed face, so the
  preload clamps lid and frame together and compresses the layers. Screw length from the clamp stack.
* Display pattern: M4 cap screws from the lid side, heads in counterbores (below the lid face), thread into the
  display's inserts with a defined engagement.
* Frame with two vertical bars carrying the display pattern; rounded window corners against stress risers.
Usage: redesign.py OUT_DIR [--params params.json]  ->  mount.step, mount.stl, bom-fasteners.json, mount-report.json
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import cad_features as cf  # noqa: E402
from build123d import Align, Box, Pos, RectangleRounded, export_step, export_stl, extrude  # noqa: E402

from reference import holes  # noqa: E402

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def build(p):
    cf.BOM.clear()
    w, d = p["frame_mm"]
    t = cf.fdm_rules.snap_layers(p["thickness_mm"], p["layer_mm"])[0]
    rail, bar, r = p["rail_mm"], p["bar_mm"], p["corner_radius_mm"]
    frame = Box(w, d, t, align=BASE)
    bar_x = p["display_pattern"]["pitch_mm"][0] / 2.0
    inner_h = d - 2 * rail
    windows = [(0.0, 2 * bar_x - bar)]                                  # between the bars
    side_w = (w / 2.0 - rail) - (bar_x + bar / 2.0)
    windows += [(s * (bar_x + bar / 2.0 + side_w / 2.0), side_w) for s in (-1, 1)]
    for cx, ww in windows:
        frame -= Pos(cx, 0, -1) * extrude(RectangleRounded(ww, inner_h, r), t + 2)

    lid = p["lid_pattern"]
    nut_h = cf.nut_dims(lid["size"], "din934")["h"] + 0.3
    for x, y in holes(lid):
        frame -= cf.nut_trap(lid["size"], x, y, 0.0)                     # opens at the bed face
        frame -= cf.clearance_hole(lid["size"], x, y, t, t)
        cf.record_screw(lid["size"], "DIN 7991", clamp_mm=lid["lid_thickness_mm"] + t - nut_h, nut=True,
                        countersunk=True)

    disp = p["display_pattern"]
    spec = cf.size_spec(disp["size"])["iso4762"]
    bore_h = spec["head_h"] + 0.2
    pick = cf.fdm_rules.screw_length(disp["size"], t - bore_h, nut=False,
                                     engagement_mm=disp["thread_engagement_mm"])
    for x, y in holes(disp):
        frame -= cf.counterbore(disp["size"], x, y, t, t, record=False)
        cf.BOM.add("screw", "ISO 4762", disp["size"], length_mm=pick["length_mm"],
                   note="into the display inserts: " + pick["reason"])
    return frame, {"thickness_mm": t, "nut_pocket_mm": round(nut_h, 3), "display_screw": pick,
                   "windows": [{"center_x_mm": round(c, 3), "width_mm": round(ww, 3)} for c, ww in windows]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--params", type=Path, default=HERE / "params.json")
    a = ap.parse_args()
    p = json.loads(a.params.read_text(encoding="utf-8"))
    part, info = build(p)
    a.out.mkdir(parents=True, exist_ok=True)
    export_step(part, str(a.out / "mount.step"))
    export_stl(part, str(a.out / "mount.stl"), tolerance=0.01, angular_tolerance=0.1)
    bom = cf.BOM.write_json(a.out / "bom-fasteners.json")
    bb = part.bounding_box()
    report = {"valid": part.is_valid, "solids": len(part.solids()), "volume_mm3": round(part.volume, 2),
              "bbox_mm": [round(bb.size.X, 3), round(bb.size.Y, 3), round(bb.size.Z, 3)], **info,
              "fasteners": bom["items"]}
    (a.out / "mount-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] and report["solids"] == 1 else 2


if __name__ == "__main__":
    raise SystemExit(main())

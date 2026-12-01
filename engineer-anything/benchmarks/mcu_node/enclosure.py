#!/usr/bin/env python3
"""EA-ENV-01 two-part FDM enclosure generated from the routed board's interface.json + board STEP.

    python enclosure.py interface.json mcu-node-board.step OUT_DIR

Frame: CAD X = KiCad x, CAD Y = -KiCad y, Z up; board bottom at Z = FLOOR + STANDOFF.
Design intent:
  * PCB clamped between base standoffs and lid posts by 4x M2 thread-forming screws through the
    board's mounting holes (no separate PCB screws, no inserts);
  * sensor chamber: the SHT45 tongue sits behind lid/floor baffle ribs aligned with the PCB slot,
    with its own wall/lid/floor vents (chimney flow), so MCU/LDO heat does not reach the sensor air;
  * USB-C plug-boot opening, light windows over both LEDs and a printed flexure key over SW1;
  * base prints floor-down, lid prints top-face-down: no supports needed.
Every check (collisions, clearances, solid validity, STEP round trip, mesh watertightness) is
computed here; component volumes are layout.json height envelopes (assumed, see interface.json).
"""
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import trimesh
from build123d import Align, Box, Cylinder, Pos, Rot, export_step, export_stl, import_step

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from cad_features import cots_usbc_cutout, rounded_rect_prism  # noqa: E402

MIN = (Align.MIN,) * 3
BASE = (Align.CENTER, Align.CENTER, Align.MIN)

WALL, FLOOR, LID_T = 2.0, 2.0, 2.0
CLEAR = 0.5            # board edge to inner wall
STANDOFF = 5.0         # board bottom above floor; THT tails of 2.54 mm headers are ~3 mm (assumed)
TOP_MARGIN = 1.0       # tallest envelope to lid underside
POST_OD, PILOT_D, CLEAR_D = 4.4, 1.7, 2.4   # M2 thread-forming into PETG; M2 clearance
HEAD_D, HEAD_K = 4.2, 1.6                  # ISO 7045 M2 pan head (d_k 4.0, k 1.6) + 0.2 clearance
MIN_ENGAGE = 4.0
SCREW_LENGTHS = (6, 8, 10, 12, 16, 20)     # ISO 7045 / ISO 14583 M2 preferred lengths
LIP_H, LIP_W, LIP_GAP = 1.6, 1.2, 0.2
RIB_T, RIB_GAP = 1.0, 0.5
VENT_W = 1.2
KEY_GAP = 0.3          # flexure key post to SW1 envelope top


def box(x, y, z, dx, dy, dz):
    return Pos(x, y, z) * Box(dx, dy, dz, align=MIN)


def cyl(x, y, z, d, h):
    return Pos(x, y, z) * Cylinder(d / 2, h, align=BASE)


def overlap(a, b):
    o = a & b
    return 0.0 if o is None else float(o.volume)


def build(iface, board_step):
    o = iface["outline"]
    W, H, t = o["w"], o["h"], iface["thickness_mm"]
    z_bot = FLOOR + STANDOFF
    z_top = z_bot + t
    parts = {p["ref"]: p for p in iface["parts"]}
    top_parts = [p for p in iface["parts"] if p["side"] == "top" and p["height_mm"] > 0]
    tallest = max(p["height_mm"] for p in top_parts)
    z_lid = z_top + tallest + TOP_MARGIN          # lid underside
    ox0, oy0 = -CLEAR - WALL, -(H + CLEAR + WALL)   # outer min corner (CAD)
    OW, OH = W + 2 * (CLEAR + WALL), H + 2 * (CLEAR + WALL)
    cx, cy = W / 2, -H / 2
    r_out = o["corner_r"] + CLEAR + WALL
    r_in = o["corner_r"] + CLEAR

    def cad(x, y):
        return x, -y

    # ---- base ---------------------------------------------------------------------------
    base = rounded_rect_prism(cx, cy, 0, OW, OH, z_lid, r_out)
    base -= rounded_rect_prism(cx, cy, FLOOR, W + 2 * CLEAR, H + 2 * CLEAR, z_lid, r_in)
    for m in iface["mounts"]:
        x, y = cad(m["x"], m["y"])
        base += cyl(x, y, FLOOR - 0.01, POST_OD, STANDOFF + 0.01)
        base -= cyl(x, y, z_bot - (STANDOFF + FLOOR - 1.0), PILOT_D, STANDOFF + FLOOR)
    slot = iface["cutouts"][0]
    sx = (min(p[0] for p in slot) + max(p[0] for p in slot)) / 2
    isl = iface["sensor_island"]                   # [x0, y0, x1, y1] KiCad
    # floor baffle rib under the slot line, full cavity depth
    base += box(sx - RIB_T / 2, -(H + CLEAR), FLOOR - 0.01, RIB_T, H + 2 * CLEAR, STANDOFF - RIB_GAP + 0.01)
    # USB-C plug-boot opening through the wall in front of J1 (receptacle centre assumed 1.6 mm up)
    j1 = parts["J1"]
    usb_z = z_top + 1.6
    usb_cut = cots_usbc_cutout(-CLEAR - WALL / 2, -(j1["bbox"][1] + j1["bbox"][3]) / 2, usb_z, WALL + 2, axis="X")
    base -= usb_cut
    # sensor-chamber vents: vertical slots in the right wall and floor slots under the tongue
    ylo, yhi = isl[1] + 1.0, isl[3] - 1.0
    n = int((yhi - ylo) // (2 * VENT_W))
    vent_ys = [ylo + VENT_W / 2 + i * 2 * VENT_W for i in range(n)]
    for y in vent_ys:
        base -= box(W + CLEAR - 0.5, -(y + VENT_W / 2), z_bot - 3.0, WALL + 1.0, VENT_W, (z_lid - 2.0) - (z_bot - 3.0))
        base -= box(isl[0] + 1.5, -(y + VENT_W / 2), -0.5, (W - 1.5) - (isl[0] + 1.5), VENT_W, FLOOR + 1.0)

    # ---- lid (modelled in assembly position) ---------------------------------------------
    lid = rounded_rect_prism(cx, cy, z_lid, OW, OH, LID_T, r_out)
    lip_o = rounded_rect_prism(cx, cy, z_lid - LIP_H, W + 2 * CLEAR - 2 * LIP_GAP, H + 2 * CLEAR - 2 * LIP_GAP, LIP_H + 0.01, max(r_in - LIP_GAP, 0.3))
    lip_i = rounded_rect_prism(cx, cy, z_lid - LIP_H - 0.1, W + 2 * CLEAR - 2 * (LIP_GAP + LIP_W), H + 2 * CLEAR - 2 * (LIP_GAP + LIP_W), LIP_H + 0.2, max(r_in - LIP_GAP - LIP_W, 0.3))
    lid += lip_o - lip_i
    post_len = z_lid - z_top
    for m in iface["mounts"]:
        x, y = cad(m["x"], m["y"])
        lid += cyl(x, y, z_top, POST_OD, post_len + 0.01)
        lid -= cyl(x, y, z_top - 0.1, CLEAR_D, post_len + LID_T + 0.2)
        lid -= cyl(x, y, z_lid + LID_T - HEAD_K, HEAD_D, HEAD_K + 0.1)
    # lid baffle rib over the slot line
    lid += box(sx - RIB_T / 2, -(H + CLEAR - LIP_GAP - LIP_W), z_top + RIB_GAP, RIB_T,
               H + 2 * CLEAR - 2 * (LIP_GAP + LIP_W), z_lid - z_top - RIB_GAP + 0.01)
    # light windows
    for ref in iface["user_interface"].get("light_windows", []):
        x, y = cad(parts[ref]["x"], parts[ref]["y"])
        lid -= cyl(x, y, z_lid - 0.1, 2.5, LID_T + 0.2)
    # flexure key over SW1: U-slot cantilever (hinge toward -X) + actuator post
    key_report = {}
    for ref in iface["user_interface"].get("button_access", []):
        p = parts[ref]
        x, y = cad(p["x"], p["y"])
        kw, kl, g = 6.0, 9.0, 0.8
        x0 = x - 3.0
        u = box(x0, y - kw / 2 - g, z_lid - 0.1, kl + g, g, LID_T + 0.2)
        u += box(x0, y + kw / 2, z_lid - 0.1, kl + g, g, LID_T + 0.2)
        u += box(x0 + kl, y - kw / 2 - g, z_lid - 0.1, g, kw + 2 * g, LID_T + 0.2)
        lid -= u
        post_bottom = z_top + p["height_mm"] + KEY_GAP
        lid += cyl(x, y, post_bottom, 2.5, z_lid - post_bottom + 0.01)
        key_report[ref] = {"key_mm": [kl, kw], "hinge": "-X", "post_gap_to_envelope_mm": KEY_GAP,
                           "post_bottom_z": round(post_bottom, 3)}
    # sensor-chamber lid vents
    for y in vent_ys:
        lid -= box(isl[0] + 1.5, -(y + VENT_W / 2), z_lid - 0.1, (W - 1.5) - (isl[0] + 1.5) - 1.0, VENT_W, LID_T + 0.2)

    # ---- board and component envelopes ---------------------------------------------------
    board = import_step(board_step)
    bb = board.bounding_box()
    board = Pos(-bb.min.X, -bb.max.Y, z_bot - bb.min.Z) * board  # KiCad STEP: X right, Y up, origin top-left
    envelopes = {}
    for p in top_parts:
        x0, y0, x1, y1 = p["bbox"]
        envelopes[p["ref"]] = box(x0, -y1, z_top, x1 - x0, y1 - y0, p["height_mm"])
    usb_plug_path = box(-CLEAR - WALL - 5.0, -(j1["bbox"][1] + j1["bbox"][3]) / 2 - 4.0, usb_z - 1.5, 5.0 + CLEAR + WALL, 8.0, 3.0)

    collisions = {
        "board/base": overlap(board, base),
        "board/lid": overlap(board, lid),
        "base/lid": overlap(base, lid),
        "usb_plug_path/base": overlap(usb_plug_path, base),
    }
    for ref, env in envelopes.items():
        collisions[f"{ref}/lid"] = overlap(env, lid)
        collisions[f"{ref}/base"] = overlap(env, base)
    bad = {k: round(v, 4) for k, v in collisions.items() if v > 1e-4}
    if bad:
        raise SystemExit(f"collisions: {bad}")

    # ---- screw selection (clamp stack) --------------------------------------------------
    grip = (LID_T - HEAD_K) + post_len + t
    need = grip + MIN_ENGAGE
    length = next(L for L in SCREW_LENGTHS if L >= need)
    engage = length - grip
    pilot_depth = STANDOFF + FLOOR - 1.0
    if engage > pilot_depth:
        raise SystemExit(f"M2x{length} engages {engage:.2f} mm but pilot is only {pilot_depth} mm deep")

    lid_print = Pos(0, 0, z_lid + LID_T) * Rot(180, 0, 0) * lid  # flipped (not mirrored): top face on the bed
    return {
        "base": base, "lid": lid, "lid_print": lid_print, "board": board, "envelopes": envelopes,
        "report": {
            "outer_mm": [round(OW, 3), round(OH, 3), round(z_lid + LID_T, 3)],
            "board_z_bottom": z_bot, "lid_underside_z": round(z_lid, 3),
            "tallest_envelope": {"height_mm": tallest, "refs": [p["ref"] for p in top_parts if p["height_mm"] == tallest]},
            "min_envelope_to_lid_mm": round(min(z_lid - (z_top + p["height_mm"]) for p in top_parts), 3),
            "collisions_mm3": {k: round(v, 6) for k, v in collisions.items()},
            "screws": {"spec": f"4x M2x{length} pan head, thread-forming (PT/plastite style) into PETG",
                       "grip_mm": round(grip, 3), "engagement_mm": round(engage, 3), "pilot_depth_mm": pilot_depth},
            "sensor_chamber": {"slot_x": sx, "baffle_gap_mm": RIB_GAP, "vent_slots": len(vent_ys),
                               "vents": "right wall + floor + lid over the tongue"},
            "flexure_keys": key_report,
            "usb_opening": {"centre_z": round(usb_z, 3), "boot_mm": [12.6, 6.8],
                            "assumption": "receptacle centre 1.6 mm above board top"},
            "assumptions": [
                "Component volumes are layout.json height envelopes, not 3D models.",
                "Header THT tails <= 3 mm below the board (standoff gives 5 mm).",
                "USB-C receptacle centre 1.6 mm above board top (GCT USB4125 class part).",
            ],
        },
    }


def export_part(root, name, part):
    if not part.is_valid or len(part.solids()) != 1 or part.volume <= 0:
        raise SystemExit(f"{name}: not a single valid solid ({len(part.solids())} solids)")
    step, stl = root / f"{name}.step", root / f"{name}.stl"
    export_step(part, step)
    export_stl(part, stl, tolerance=0.02, angular_tolerance=0.1)
    re = import_step(step)
    if not re.is_valid or len(re.solids()) != 1 or abs(re.volume - part.volume) > 1e-3 * part.volume:
        raise SystemExit(f"{name}: STEP round trip failed")
    mesh = trimesh.load_mesh(stl)
    if not mesh.is_watertight or not mesh.is_volume:
        raise SystemExit(f"{name}: STL not watertight")
    return {"volume_mm3": round(float(part.volume), 3),
            "bbox_mm": [round(float(v), 3) for v in part.bounding_box().size],
            "mesh_faces": int(len(mesh.faces)), "watertight": True, "step_round_trip": True}


def render(root, res, iface):
    fig = plt.figure(figsize=(9, 4.2))
    for i, (title, items, elev, azim) in enumerate((
        ("Assembly (lid hidden)", [("base", "#32818b", 0.35), ("board", "#2e7d32", 0.95), ("env", "#c0c0c0", 0.9)], 35, -60),
        ("Lid (print orientation)", [("lid_print", "#d9822b", 0.9)], 55, -60),
    )):
        ax = fig.add_subplot(1, 2, i + 1, projection="3d")
        for key, color, alpha in items:
            shapes = res["envelopes"].values() if key == "env" else [res[key]]
            for s in shapes:
                path = root / "_tmp_render.stl"
                export_stl(s, path, tolerance=0.1, angular_tolerance=0.3)
                m = trimesh.load_mesh(path)
                ax.plot_trisurf(*m.vertices.T, triangles=m.faces, color=color, alpha=alpha, linewidth=0)
                path.unlink()
        ax.set_box_aspect((res["report"]["outer_mm"][0], res["report"]["outer_mm"][1], res["report"]["outer_mm"][2]))
        ax.view_init(elev, azim)
        ax.set_title(title, fontsize=9)
        ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(root / "enclosure.png", dpi=140)
    plt.close(fig)


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    iface = json.loads(Path(sys.argv[1]).read_text())
    root = Path(sys.argv[3])
    root.mkdir(parents=True, exist_ok=True)
    res = build(iface, sys.argv[2])
    rep = res["report"]
    rep["base"] = export_part(root, "enclosure-base", res["base"])
    rep["lid"] = export_part(root, "enclosure-lid", res["lid_print"])
    if abs(rep["lid"]["volume_mm3"] - round(float(res["lid"].volume), 3)) > 0.01:
        raise SystemExit("lid print transform changed the volume")
    render(root, res, iface)
    (root / "enclosure-report.json").write_text(json.dumps(rep, indent=2) + "\n")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()

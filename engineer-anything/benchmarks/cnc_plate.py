"""Subtractive CNC / Laser 6061-T6 aluminum mounting bracket generator (DXF + STEP + audit)."""
import argparse
import json
import math
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import trimesh
from build123d import Align, Box, Cylinder, Pos, export_step, export_stl, import_step

MIN = (Align.MIN,) * 3
BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def build_rounded_rect_points(x0, y0, w, h, r, segs=8):
    """Return closed 2D polyline vertices for a rectangle with corner fillet radius r."""
    corners = [
        (x0 + w - r, y0 + r, -math.pi / 2, 0.0),
        (x0 + w - r, y0 + h - r, 0.0, math.pi / 2),
        (x0 + r, y0 + h - r, math.pi / 2, math.pi),
        (x0 + r, y0 + r, math.pi, 3 * math.pi / 2),
    ]
    pts = []
    for cx, cy, a0, a1 in corners:
        for i in range(segs + 1):
            ang = a0 + (a1 - a0) * (i / segs)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def generate(output_dir):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 120 x 60 x 6 mm 6061-T6 aluminum mounting plate with R=4 mm outer & pocket corner fillets
    length, width, thickness = 120.0, 60.0, 6.0
    outer_r = 4.0
    pocket_x, pocket_y, pocket_w, pocket_h, pocket_r = 40.0, 16.0, 40.0, 28.0, 4.0
    m6_holes = [(12.0, 12.0), (12.0, 48.0), (28.0, 12.0), (28.0, 48.0)]
    m4_holes = [(104.0, 18.0), (104.0, 42.0)]

    # 1. Generate R2010 DXF in mm with clean layers (CUT_OUTER, CUT_HOLES, ETCH_INFO)
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # millimeters
    msp = doc.modelspace()
    doc.layers.add("CUT_OUTER", color=7)
    doc.layers.add("CUT_HOLES", color=1)
    doc.layers.add("ETCH_INFO", color=3)

    outer_pts = build_rounded_rect_points(0, 0, length, width, outer_r)
    msp.add_lwpolyline(outer_pts, close=True, dxfattribs={"layer": "CUT_OUTER"})

    pocket_pts = build_rounded_rect_points(pocket_x, pocket_y, pocket_w, pocket_h, pocket_r)
    msp.add_lwpolyline(pocket_pts, close=True, dxfattribs={"layer": "CUT_HOLES"})

    for hx, hy in m6_holes:
        msp.add_circle((hx, hy), radius=3.3, dxfattribs={"layer": "CUT_HOLES"})  # 6.6 mm M6 clearance
    for hx, hy in m4_holes:
        msp.add_circle((hx, hy), radius=2.25, dxfattribs={"layer": "CUT_HOLES"})  # 4.5 mm M4 clearance

    msp.add_text(
        "6061-T6 6.0mm | R_min=4.0mm | UNITS=MM",
        height=2.5,
        dxfattribs={"layer": "ETCH_INFO", "insert": (38.0, 4.0)},
    )
    dxf_path = out / "mounting-plate.dxf"
    doc.saveas(dxf_path)

    # Audit re-opened DXF deterministically
    reopened_dxf = ezdxf.readfile(dxf_path)
    units_code = reopened_dxf.header.get("$INSUNITS")
    polys = [e for e in reopened_dxf.modelspace().query("LWPOLYLINE")]
    circles = [e for e in reopened_dxf.modelspace().query("CIRCLE")]
    if units_code != 4 or len(polys) != 2 or not all(p.closed for p in polys) or len(circles) != 6:
        raise ValueError("DXF structural audit failed")

    # 2. Generate matching 3D B-rep STEP + STL + preview PNG
    part = Pos(0, 0, 0) * Box(length, width, thickness, align=MIN)
    # Subtract central relief pocket (40x28 through slot with rounded ends approximated by box+cylinders)
    inner = Pos(pocket_x + pocket_r, pocket_y, -1) * Box(pocket_w - 2 * pocket_r, pocket_h, thickness + 2, align=MIN)
    inner += Pos(pocket_x, pocket_y + pocket_r, -1) * Box(pocket_w, pocket_h - 2 * pocket_r, thickness + 2, align=MIN)
    for cx, cy in (
        (pocket_x + pocket_r, pocket_y + pocket_r),
        (pocket_x + pocket_w - pocket_r, pocket_y + pocket_r),
        (pocket_x + pocket_w - pocket_r, pocket_y + pocket_h - pocket_r),
        (pocket_x + pocket_r, pocket_y + pocket_h - pocket_r),
    ):
        inner += Pos(cx, cy, -1) * Cylinder(pocket_r, thickness + 2, align=BASE)
    part -= inner
    for hx, hy in m6_holes:
        part -= Pos(hx, hy, -1) * Cylinder(3.3, thickness + 2, align=BASE)
    for hx, hy in m4_holes:
        part -= Pos(hx, hy, -1) * Cylinder(2.25, thickness + 2, align=BASE)

    step_path = out / "mounting-plate.step"
    stl_path = out / "mounting-plate.stl"
    export_step(part, step_path)
    export_stl(part, stl_path, tolerance=0.02, angular_tolerance=0.1)
    reopened_step = import_step(step_path)
    if not reopened_step.is_valid or abs(reopened_step.volume - part.volume) > 0.05:
        raise ValueError("CNC STEP round-trip failed")
    mesh = trimesh.load_mesh(stl_path)
    if not mesh.is_watertight:
        raise ValueError("CNC STL mesh not watertight")

    # Render 2D engineering plan view
    fig, ax = plt.subplots(figsize=(7, 4))
    ox, oy = zip(*outer_pts, outer_pts[0])
    px, py = zip(*pocket_pts, pocket_pts[0])
    ax.plot(ox, oy, color="#0f172a", lw=2, label="CUT_OUTER (120x60 mm, R4)")
    ax.plot(px, py, color="#dc2626", lw=1.6, label="CUT_HOLES (40x28 mm pocket, R4)")
    for hx, hy in m6_holes:
        ax.add_patch(plt.Circle((hx, hy), 3.3, fill=False, color="#dc2626", lw=1.6))
    for hx, hy in m4_holes:
        ax.add_patch(plt.Circle((hx, hy), 2.25, fill=False, color="#2563eb", lw=1.6))
    ax.set_aspect("equal")
    ax.set_xlim(-6, length + 6)
    ax.set_ylim(-6, width + 6)
    ax.grid(True, linestyle="--", alpha=0.35)
    ax.set(xlabel="X (mm)", ylabel="Y (mm)", title="6061-T6 CNC / Laser Mounting Plate (6.0 mm)")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "mounting-plate.png", dpi=140)
    plt.close(fig)

    # Mass estimate: 6061-T6 density 2.70 g/cm3 = 0.00270 g/mm3
    mass_g = float(part.volume) * 0.00270
    return {
        "dimensions_mm": [round(float(v), 4) for v in part.bounding_box().size],
        "volume_mm3": round(float(part.volume), 4),
        "estimated_mass_g": round(mass_g, 2),
        "dxf_units_mm": True,
        "dxf_closed_contours": len(polys),
        "dxf_hole_count": len(circles),
        "min_internal_corner_radius_mm": pocket_r,
        "max_recommended_endmill_mm": round(pocket_r * 2 / 1.15, 2),
        "step_round_trip": True,
        "watertight": bool(mesh.is_watertight),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(generate(args.output), indent=2))


if __name__ == "__main__":
    main()

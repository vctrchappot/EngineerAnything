"""Flagship Benchmark #13: CNC 3K Carbon Multi-Plate FPV Quadcopter Chassis + TPU Canopy + COTS Keepouts."""
import argparse
import json
import math
import sys
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import trimesh
from build123d import Align, Box, Cylinder, Pos, Rot, export_step, export_stl, import_step

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cad_features import rounded_rect_prism
from drawing import generate_iso_drawing

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def build_carbon_drone(output_dir):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 3-inch micro FPV quadcopter (135 mm diagonal wheelbase -> motor centers at +/- 47.7 mm X, +/- 47.7 mm Y)
    motor_xy = 47.73
    arm_w = 11.5
    plate_t = 3.0
    top_t = 1.5
    standoff_h = 20.0
    fc_pitch = 20.0
    standoff_pts = [(-13.0, -18.0), (13.0, -18.0), (-13.0, 18.0), (13.0, 18.0)]
    motor_pts = [
        (motor_xy, motor_xy), (-motor_xy, motor_xy),
        (-motor_xy, -motor_xy), (motor_xy, -motor_xy),
    ]

    # 1. Bottom 3.0 mm 3K Carbon-Fiber X-Frame
    bottom = rounded_rect_prism(0, 0, 0, 36.0, 46.0, plate_t, 5.0)
    arm_len = math.hypot(motor_xy, motor_xy) * 2.0
    for angle in (45.0, -45.0):
        bottom += Pos(0, 0, 0) * Rot(0, 0, angle) * Box(arm_len, arm_w, plate_t, align=BASE)
    for mx, my in motor_pts:
        bottom += Pos(mx, my, 0) * Cylinder(9.5, plate_t, align=BASE)

    # Cutouts in bottom carbon plate: motor shaft bore (Ø5 mm) + 4x M2 motor mount (Ø2.2 @ R=4.5 mm)
    for mx, my in motor_pts:
        bottom -= Pos(mx, my, -1) * Cylinder(2.5, plate_t + 2, align=BASE)
        for k in range(4):
            ang = math.radians(45 + 90 * k)
            bottom -= Pos(mx + 4.5 * math.cos(ang), my + 4.5 * math.sin(ang), -1) * Cylinder(1.1, plate_t + 2, align=BASE)

    # 20x20 mm M2 Flight Controller stack holes + 4x M2 standoff holes
    for sx in (-fc_pitch / 2, fc_pitch / 2):
        for sy in (-fc_pitch / 2, fc_pitch / 2):
            bottom -= Pos(sx, sy, -1) * Cylinder(1.1, plate_t + 2, align=BASE)
    for sx, sy in standoff_pts:
        bottom -= Pos(sx, sy, -1) * Cylinder(1.1, plate_t + 2, align=BASE)

    # 2. Top 1.5 mm Carbon Plate + 4x M2x20 Aluminum Standoffs
    top_z = plate_t + standoff_h
    top = rounded_rect_prism(0, 0, top_z, 34.0, 44.0, top_t, 5.0)
    # Weight-reduction pocket in top plate (R=3 mm internal fillets)
    top -= rounded_rect_prism(0, -6.0, top_z - 1, 18.0, 16.0, top_t + 2, 3.0)
    for sx, sy in standoff_pts:
        top -= Pos(sx, sy, top_z - 1) * Cylinder(1.1, top_t + 2, align=BASE)

    standoffs = None
    for sx, sy in standoff_pts:
        st = Pos(sx, sy, plate_t) * (Cylinder(2.5, standoff_h, align=BASE) - Cylinder(0.9, standoff_h + 1, align=BASE))
        standoffs = st if standoffs is None else (standoffs + st)

    # 3. 3D-Printed TPU Micro FPV Camera Canopy mounted on top plate front (y = +10 mm)
    canopy_z = top_z + top_t
    canopy = rounded_rect_prism(0, 10.0, canopy_z, 24.0, 20.0, 18.0, 4.0)
    canopy -= rounded_rect_prism(0, 10.0, canopy_z - 1.0, 18.0, 15.0, 16.0, 2.5)
    # Front 14 mm nano camera lens aperture (+Y face)
    canopy -= Pos(0, 20.0, canopy_z + 9.0) * Rot(90, 0, 0) * Cylinder(7.2, 12.0, align=(Align.CENTER, Align.CENTER, Align.CENTER))

    # 4. COTS Keepout collision checks:
    # - 20x20 mm FC+ESC stack (26x26x12 mm centered at Z = plate_t + 2 mm)
    # - 4x 1404 brushless motors (Ø18 mm x 14 mm above plate_t)
    # - 4x 3-inch (Ø76.2 mm) swept propeller discs at Z = plate_t + 16 mm
    fc_keepout = Pos(0, 0, plate_t + 2.0) * Box(24.0, 24.0, 12.0, align=BASE)
    motors_keepout = None
    props_keepout = None
    for mx, my in motor_pts:
        m_sol = Pos(mx, my, plate_t + 0.2) * Cylinder(9.0, 14.0, align=BASE)
        p_sol = Pos(mx, my, plate_t + 16.0) * Cylinder(38.1, 4.0, align=BASE)
        motors_keepout = m_sol if motors_keepout is None else (motors_keepout + m_sol)
        props_keepout = p_sol if props_keepout is None else (props_keepout + p_sol)

    collisions = {}
    for label, a, b in (
        ("fc_stack/standoffs", fc_keepout, standoffs),
        ("fc_stack/top_plate", fc_keepout, top),
        ("props/top_plate", props_keepout, top),
        ("props/canopy", props_keepout, canopy),
        ("motors/standoffs", motors_keepout, standoffs),
    ):
        ov = a & b
        vol = float(ov.volume) if ov is not None else 0.0
        collisions[label] = round(vol, 6)
        if vol > 1e-4:
            raise ValueError(f"Drone packaging collision in {label}: {vol} mm3")

    # 5. Export STEP + watertight STL for bottom frame, top plate, and TPU canopy
    parts_info = {}
    for name, solid, density in (
        ("bottom-frame-3mm-cf", bottom, 1.55),
        ("top-plate-1p5mm-cf", top, 1.55),
        ("tpu-camera-canopy", canopy, 1.21),
    ):
        if not solid.is_valid or len(solid.solids()) != 1:
            raise ValueError(f"{name} invalid B-rep")
        step_p = out / f"{name}.step"
        stl_p = out / f"{name}.stl"
        export_step(solid, step_p)
        export_stl(solid, stl_p, tolerance=0.04, angular_tolerance=0.15)
        reopened = import_step(step_p)
        if not reopened.is_valid:
            raise ValueError(f"STEP round-trip failed for {name}")
        mesh = trimesh.load_mesh(stl_p)
        if not mesh.is_watertight:
            raise ValueError(f"STL not watertight for {name}")
        parts_info[name] = {
            "dimensions_mm": [round(float(v), 2) for v in solid.bounding_box().size],
            "volume_mm3": round(float(solid.volume), 2),
            "mass_g": round(float(solid.volume) * density / 1000.0, 2),
            "watertight": True,
        }

    # 6. Export CNC R2010 mm DXF for bottom carbon frame (ready for CNCmadness / SendCutSend)
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    doc.layers.add("CUT_HOLES", color=1)
    doc.layers.add("ETCH_INFO", color=3)
    for mx, my in motor_pts:
        msp.add_circle((mx, my), radius=2.5, dxfattribs={"layer": "CUT_HOLES"})
        for k in range(4):
            ang = math.radians(45 + 90 * k)
            msp.add_circle((mx + 4.5 * math.cos(ang), my + 4.5 * math.sin(ang)), radius=1.1, dxfattribs={"layer": "CUT_HOLES"})
    for sx in (-fc_pitch / 2, fc_pitch / 2):
        for sy in (-fc_pitch / 2, fc_pitch / 2):
            msp.add_circle((sx, sy), radius=1.1, dxfattribs={"layer": "CUT_HOLES"})
    for sx, sy in standoff_pts:
        msp.add_circle((sx, sy), radius=1.1, dxfattribs={"layer": "CUT_HOLES"})
    msp.add_text("3K TWILL CARBON 3.0MM | 135MM WHEELBASE | MM", height=2.5, dxfattribs={"layer": "ETCH_INFO", "insert": (-30, -35)})
    dxf_path = out / "bottom-frame-holes.dxf"
    doc.saveas(dxf_path)

    # 7. ISO 2D HLR vector drawing of bottom carbon frame
    draw_res = generate_iso_drawing(
        bottom, out / "bottom-frame-drawing.svg",
        title="135MM FPV CARBON FIBER X-FRAME (3.0MM 3K)",
        part_number="EA-FPV-135", material="3K Carbon Fiber 3.0 mm",
        tolerance="ISO 2768-mK", density_g_cm3=1.55,
    )

    # 8. Multi-material 3D assembly preview PNG
    standoffs_stl = out / "standoffs.stl"
    export_stl(standoffs, standoffs_stl, tolerance=0.08, angular_tolerance=0.2)
    fig = plt.figure(figsize=(7, 5.5))
    ax = fig.add_subplot(projection="3d")
    for stl_p, color, alpha in (
        (out / "bottom-frame-3mm-cf.stl", "#1e293b", 0.95),
        (standoffs_stl, "#94a3b8", 0.95),
        (out / "top-plate-1p5mm-cf.stl", "#334155", 0.85),
        (out / "tpu-camera-canopy.stl", "#0d9488", 0.85),
    ):
        m = trimesh.load_mesh(stl_p)
        ax.plot_trisurf(*m.vertices.T, triangles=m.faces, color=color, alpha=alpha, linewidth=0)
    ax.set_xlim(-62, 62)
    ax.set_ylim(-62, 62)
    ax.set_zlim(0, 48)
    ax.set_box_aspect((124, 124, 48))
    ax.set(xlabel="X (mm)", ylabel="Y (mm)", zlabel="Z (mm)", title="135mm Multi-Plate Carbon FPV Frame + TPU Canopy")
    fig.tight_layout()
    fig.savefig(out / "drone-assembly.png", dpi=140)
    plt.close(fig)

    standoff_mass_g = round(float(standoffs.volume) * 2.70 / 1000.0, 2)
    total_frame_mass_g = round(sum(v["mass_g"] for v in parts_info.values()) + standoff_mass_g, 2)
    return {
        "wheelbase_mm": 135.0,
        "parts": parts_info,
        "standoffs_mass_g": standoff_mass_g,
        "total_chassis_mass_g": total_frame_mass_g,
        "dxf_drill_holes": len(list(ezdxf.readfile(dxf_path).modelspace().query("CIRCLE"))),
        "collisions_mm3": collisions,
        "iso_drawing": draw_res,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build_carbon_drone(args.output), indent=2))


if __name__ == "__main__":
    main()

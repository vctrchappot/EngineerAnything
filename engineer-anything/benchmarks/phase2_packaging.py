"""Phase-2 real-world fidelity benchmarks: Rugged LoRa Enclosure & Aerodynamic Lofted Fan Duct."""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import trimesh
from build123d import Align, Box, Cylinder, Pos, export_step, export_stl, import_step

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cad_features import (
    cots_fan_flange,
    cots_lipo_keepout,
    cots_sma_bulkhead_cutout,
    cots_usbc_cutout,
    heat_set_boss,
    lofted_circular_duct,
    oring_groove_cutout,
    rounded_rect_prism,
)
from drawing import generate_iso_drawing

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def _validate_and_export(out_dir, name, part, density_g_cm3, drawing_meta):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not part.is_valid or len(part.solids()) != 1 or part.volume <= 0:
        raise ValueError(f"{name} is not a single valid B-rep solid")
    step_path = out_dir / f"{name}.step"
    stl_path = out_dir / f"{name}.stl"
    svg_path = out_dir / f"{name}-drawing.svg"
    png_path = out_dir / f"{name}.png"

    export_step(part, step_path)
    export_stl(part, stl_path, tolerance=0.04, angular_tolerance=0.15)
    reopened = import_step(step_path)
    if not reopened.is_valid or abs(reopened.volume - part.volume) > max(0.5, part.volume * 0.002):
        raise ValueError(f"STEP round-trip mismatch for {name}")
    mesh = trimesh.load_mesh(stl_path)
    if not mesh.is_watertight:
        raise ValueError(f"Mesh not watertight for {name}")

    # Generate true OCCT HLR ISO 2D multi-view SVG engineering drawing
    draw_res = generate_iso_drawing(
        part, svg_path,
        title=drawing_meta["title"],
        part_number=drawing_meta["part_number"],
        revision="1.0.0",
        material=drawing_meta["material"],
        tolerance=drawing_meta["tolerance"],
        density_g_cm3=density_g_cm3,
    )

    # Render clean shaded 3D inspection view
    fig = plt.figure(figsize=(6, 5))
    ax = fig.add_subplot(projection="3d")
    ax.plot_trisurf(*mesh.vertices.T, triangles=mesh.faces, color="#334155", linewidth=0.05, edgecolor="#1e293b")
    for setter, bounds in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), mesh.bounds.T):
        setter(*bounds)
    ax.set_box_aspect(tuple(float(v) for v in mesh.extents))
    ax.set(xlabel="X (mm)", ylabel="Y (mm)", zlabel="Z (mm)", title=drawing_meta["title"])
    fig.tight_layout()
    fig.savefig(png_path, dpi=140)
    plt.close(fig)

    bb = part.bounding_box().size
    return {
        "dimensions_mm": [round(float(bb.X), 3), round(float(bb.Y), 3), round(float(bb.Z), 3)],
        "volume_mm3": round(float(part.volume), 3),
        "estimated_mass_g": round(float(part.volume) * density_g_cm3 / 1000.0, 2),
        "mesh_faces": int(len(mesh.faces)),
        "watertight": bool(mesh.is_watertight),
        "step_round_trip": True,
        "iso_drawing": draw_res,
    }


def build_rugged_lora_enclosure(output_dir):
    """Rugged handheld LoRa enclosure: 4x M2.5 heat-set bosses, Parker O-ring gland, LiPo pocket, SMA & USB-C."""
    outer_w, outer_d, outer_h = 68.0, 118.0, 24.0
    wall_xy, floor_z = 6.5, 3.0

    # Outer rugged shell with R=8 mm corners
    body = rounded_rect_prism(0, 0, 0, outer_w, outer_d, outer_h, 8.0)
    # Main internal cavity (55 x 105 x 21 mm)
    cavity = rounded_rect_prism(0, 0, floor_z, outer_w - 2 * wall_xy, outer_d - 2 * wall_xy, outer_h - floor_z + 1.0, 4.0)
    body -= cavity

    # 4x M2.5 brass heat-set insert bosses integrated into cavity corners
    boss_coords = [(-24.5, -49.5), (24.5, -49.5), (-24.5, 49.5), (24.5, 49.5)]
    pilot_cuts = []
    for bx, by in boss_coords:
        boss, cut = heat_set_boss(bx, by, floor_z - 0.5, outer_h - floor_z + 0.5, size="M2.5")
        body += boss
        pilot_cuts.append(cut)

    # 4x internal M2.5 PCB standoffs positioned cleanly outside the LiPo battery bay
    pcb_z = floor_z + 10.5  # Clears swelled LiPo pouch underneath
    for px, py in ((-19.5, -2.0), (19.5, -2.0), (-19.5, 40.0), (19.5, 40.0)):
        body += Pos(px, py, floor_z - 0.5) * Cylinder(2.8, pcb_z - floor_z + 0.5, align=BASE)
        pilot_cuts.append(Pos(px, py, pcb_z - 4.5) * Cylinder(1.1, 5.0, align=BASE))

    # Subtract all pilot holes cleanly after boss union
    for cut in pilot_cuts:
        body -= cut

    # Parker ORD-5700 static axial O-ring groove (CS = 1.5 mm) along top perimeter rim
    oring_cut, oring_meta = oring_groove_cutout(
        0, 0, outer_h,
        centerline_w=outer_w - wall_xy,
        centerline_d=outer_d - wall_xy,
        corner_r=6.0,
        cord_d=1.5,
    )
    body -= oring_cut

    # COTS SMA antenna bulkhead bore on top wall (+Y) + USB-C overmolded plug boot cutout on bottom wall (-Y)
    sma_cut, sma_meta = cots_sma_bulkhead_cutout(-14.0, outer_d / 2.0, 15.0, wall_depth=wall_xy + 8.0, axis="Y")
    usbc_cut = cots_usbc_cutout(0.0, -outer_d / 2.0, 14.5, wall_depth=wall_xy + 8.0, axis="Y")
    body -= sma_cut
    body -= usbc_cut

    # COTS keepout collision verification (LiPo pouch 32x46x6.5 mm + 15% swell margin underneath PCB)
    lipo_keepout, lipo_meta = cots_lipo_keepout(0.0, -23.0, floor_z + 0.3, length=32.0, width=46.0, thickness=6.5, swell_pct=0.15)
    pcb_keepout = Pos(0.0, 19.0, pcb_z) * Box(44.0, 48.0, 6.0, align=BASE)

    collisions = {}
    for label, other in (("enclosure/lipo_swelled", lipo_keepout), ("enclosure/pcb_module", pcb_keepout), ("lipo/pcb", lipo_keepout)):
        target = body if label.startswith("enclosure/") else pcb_keepout
        ov = target & other
        vol = float(ov.volume) if ov is not None else 0.0
        collisions[label] = round(vol, 6)
        if vol > 1e-4:
            raise ValueError(f"Packaging collision detected in {label}: {vol} mm3")

    res = _validate_and_export(
        output_dir, "rugged-lora-housing", body, density_g_cm3=1.27,
        drawing_meta={
            "title": "RUGGED LORA HANDHELD HOUSING (HEAT-SET + O-RING)",
            "part_number": "EA-LORA-200",
            "material": "PETG-CF / ASA (FDM)",
            "tolerance": "ISO 2768-cL",
        },
    )
    return {
        **res,
        "heat_set_inserts": {"count": len(boss_coords), "size": "M2.5"},
        "oring_gland": oring_meta,
        "sma_bulkhead": sma_meta,
        "lipo_keepout": lipo_meta,
        "collisions_mm3": collisions,
    }


def build_aerodynamic_fan_duct(output_dir):
    """Lofted aerodynamic air duct: 120 mm Noctua-standard square flange -> offset 70 mm circular outlet."""
    _, fan_spec = cots_fan_flange(fan_size_mm=120, thickness=5.0, z0=0.0)
    # Seat duct strictly inside the 120 mm square flange (r_start=55.5 mm -> outer R=57.9 mm < 60 mm half-width)
    r_inlet = 55.5
    duct, inner_bore, flow_meta = lofted_circular_duct(
        r_start=r_inlet,
        r_end=35.0,
        height=85.0,
        offset_x=28.0,
        offset_y=0.0,
        wall=2.4,
        z0=2.5,
        mid_sections=4,
    )
    # Solid outer flange + outlet collar, then subtract one single continuous inner_bore cleanly!
    flange_solid = rounded_rect_prism(0, 0, 0, fan_spec["outer"], fan_spec["outer"], 5.0, fan_spec["corner_r"])
    hp = fan_spec["pitch"] / 2.0
    for sx in (-hp, hp):
        for sy in (-hp, hp):
            flange_solid -= Pos(sx, sy, -1.0) * Cylinder(fan_spec["hole_d"] / 2.0, 7.0, align=BASE)
    collar_outer = Pos(28.0, 0.0, 82.5) * Cylinder(35.0 + 4.5, 5.0, align=BASE)
    part = (flange_solid + duct + collar_outer) - inner_bore

    res = _validate_and_export(
        output_dir, "aerodynamic-fan-duct", part, density_g_cm3=1.27,
        drawing_meta={
            "title": "120MM TO 70MM LOFTED AERODYNAMIC FAN DUCT",
            "part_number": "EA-DUCT-120",
            "material": "PETG / PA12-MJF",
            "tolerance": "ISO 2768-cL",
        },
    )
    return {
        **res,
        "fan_interface": fan_spec,
        "airflow_continuity": flow_meta,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("lora-enclosure", "fan-duct"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    res = build_rugged_lora_enclosure(args.output) if args.task == "lora-enclosure" else build_aerodynamic_fan_duct(args.output)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

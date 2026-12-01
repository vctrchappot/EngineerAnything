"""Editable native reference models and deterministic geometric checks."""
import argparse
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
import trimesh
from build123d import Align, Box, Cylinder, Pos, export_step, export_stl, import_step

MIN = (Align.MIN,) * 3
BASE = (Align.CENTER, Align.CENTER, Align.MIN)
FIXTURES = Path(__file__).parent / "fixtures"


def box(x, y, z, dx, dy, dz):
    return Pos(x, y, z) * Box(dx, dy, dz, align=MIN)


def cylinder(x, y, z, diameter, length):
    return Pos(x, y, z) * Cylinder(diameter / 2, length, align=BASE)


def close(actual, expected, tolerance=0.01):
    if abs(actual - expected) > tolerance:
        raise ValueError(f"Measured {actual}, expected {expected} ± {tolerance}")


def export(root, name, part, dimensions):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if not part.is_valid or len(part.solids()) != 1 or part.volume <= 0:
        raise ValueError(f"{name} is not a single valid solid")
    for actual, expected in zip(part.bounding_box().size, dimensions):
        close(actual, expected)
    step, mesh_path = root / f"{name}.step", root / f"{name}.stl"
    export_step(part, step)
    export_stl(part, mesh_path, tolerance=0.02, angular_tolerance=0.1)
    reopened = import_step(step)
    if not reopened.is_valid or len(reopened.solids()) != 1:
        raise ValueError(f"Invalid STEP round trip for {name}")
    close(reopened.volume, part.volume)
    for actual, expected in zip(reopened.bounding_box().size, dimensions):
        close(actual, expected)
    mesh = trimesh.load_mesh(mesh_path)
    if not mesh.is_volume or len(mesh.split()) != 1:
        raise ValueError(f"Invalid printable mesh for {name}")
    for actual, expected in zip(mesh.extents, dimensions):
        close(actual, expected, 0.03)
    close(mesh.volume, part.volume, part.volume * 0.01)
    fig = plt.figure(figsize=(5, 4))
    ax = fig.add_subplot(projection="3d")
    ax.plot_trisurf(*mesh.vertices.T, triangles=mesh.faces, color="#32818b", linewidth=0)
    for setter, bounds in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), mesh.bounds.T):
        setter(*bounds)
    ax.set_box_aspect(dimensions)
    ax.set(xlabel="X (mm)", ylabel="Y (mm)", zlabel="Z (mm)")
    fig.savefig(root / f"{name}.png", dpi=130)
    plt.close(fig)
    return {
        "dimensions_mm": [round(float(v), 4) for v in part.bounding_box().size],
        "volume_mm3": round(float(part.volume), 4),
        "mesh_faces": int(len(mesh.faces)),
        "watertight": bool(mesh.is_watertight),
        "step_round_trip": True,
    }


def fdm(root):
    # Split spacer for a 12 mm cable bundle, inserted sideways then fastened with 2x M4 bolts.
    part = box(0, 0, 0, 42, 22, 8)
    part -= cylinder(21, 11, -1, 12.4, 10)
    part -= box(18, 0, -1, 6, 11, 10)
    for x in (7, 35):
        part -= cylinder(x, 11, -1, 4.4, 10)
    if (part & cylinder(21, 11, 0, 12, 8)).volume > 1e-5:
        raise ValueError("Bundle clearance failed")
    for x in (7, 35):
        if (part & cylinder(x, 11, 0, 4.3, 8)).volume > 1e-5:
            raise ValueError("Fastener clearance failed")
    return export(root, "slotted-spacer", part, (42, 22, 8))


def resin(root):
    # Solid stepped tactile relief key. Each upper tier sits strictly within the tier underneath.
    part = cylinder(0, 0, 0, 20, 2) + cylinder(0, 0, 2, 14, 1.5)
    part += box(-4, -3, 3.5, 8, 6, 1.5)
    expected_volume = math.pi * (10**2 * 2 + 7**2 * 1.5) + 8 * 6 * 1.5
    close(part.volume, expected_volume)
    return export(root, "solid-relief", part, (20, 20, 5))


def reconstruction(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    image = plt.imread(FIXTURES / "plate.png")
    features = json.loads((FIXTURES / "plate.json").read_text(encoding="utf-8"))
    pixels_per_mm = features["datum_pixels"] / features["datum_mm"]
    left, top, right, bottom = features["outline_px"]
    width, height = (right - left) / pixels_per_mm, (bottom - top) / pixels_per_mm
    thickness = features["thickness_mm"]
    part = box(0, 0, 0, width, height, thickness)
    fig, ax = plt.subplots()
    ax.imshow(image)
    ax.add_patch(Rectangle(
        (left, top), width * pixels_per_mm, height * pixels_per_mm,
        fill=False, color="orange", linewidth=1,
    ))
    residuals = []
    for px, py, radius_px in features["holes_px"]:
        x, y = (px - left) / pixels_per_mm, (bottom - py) / pixels_per_mm
        diameter = radius_px * 2 / pixels_per_mm
        part -= cylinder(x, y, -1, diameter, thickness + 2)
    circles = [
        edge for edge in part.edges()
        if edge.geom_type.name == "CIRCLE" and abs(edge.center().Z - thickness) < 0.01
    ]
    if len(circles) != len(features["holes_px"]):
        raise ValueError("CAD hole count differs from image")
    for px, py, radius_px in features["holes_px"]:
        projections = [
            (
                left + edge.arc_center.X * pixels_per_mm,
                bottom - edge.arc_center.Y * pixels_per_mm,
                edge.radius * pixels_per_mm,
            )
            for edge in circles
        ]
        x, y, radius = min(projections, key=lambda p: math.hypot(p[0] - px, p[1] - py))
        residuals.append(max(math.hypot(x - px, y - py), abs(radius - radius_px)))
        ax.add_patch(Circle((x, y), radius, fill=False, color="orange", linewidth=1))
    close(max(residuals), 0, 0.5)
    fig.savefig(root / "image-overlay.png", dpi=150)
    plt.close(fig)
    result = export(root, "reconstructed-plate", part, (48, 30, 4))
    return {
        **result,
        "max_residual_px": round(float(max(residuals)), 4),
        "max_residual_mm": round(float(max(residuals) / pixels_per_mm), 4),
        "pixels_per_mm": pixels_per_mm,
    }


def hybrid(root, pcb_root):
    root = Path(root)
    pcb_root = Path(pcb_root)
    root.mkdir(parents=True, exist_ok=True)
    interface = json.loads((pcb_root / "interface.json").read_text(encoding="utf-8"))
    board = import_step(pcb_root / "divider.step")
    width, depth, thickness = interface["size"]
    board_size = board.bounding_box().size
    close(board_size.X, width)
    close(board_size.Y, depth)
    # KiCad --board-only STEP exports FR-4 dielectric core (1.51 mm for 1.60 mm 2L stackup).
    if not (thickness - 0.15 <= board_size.Z <= thickness + 0.05):
        raise ValueError(f"Board STEP Z thickness {board_size.Z} outside stackup tolerance for nominal {thickness}")
    bounds = board.bounding_box()
    for actual, expected in zip(bounds.min, (0, -depth, 0)):
        close(actual, expected)
    board_z = 5
    board = Pos(0, 0, board_z) * board
    clearance = 1
    wall = 2
    outer = clearance + wall
    base = box(-outer, -depth - outer, 0, width + 2 * outer, depth + 2 * outer, 18)
    base -= box(-clearance, -depth - clearance, wall, width + 2 * clearance,
                depth + 2 * clearance, 17)
    for x, y in interface["mounts"]:
        base += cylinder(x, -y, 1, 4.6, board_z - 1)
        base -= cylinder(x, -y, wall, 1.7, board_z - wall + 1)
    lid = box(-outer, -depth - outer, 18, width + 2 * outer, depth + 2 * outer, 2)
    x0, y0, x1, y1 = interface["header_keepout_xy"]
    header = box(x0, -y1, board_z + thickness, x1 - x0, y1 - y0,
                 interface["header_height_limit"])
    mating = box(x0, -y1, board_z + thickness, x1 - x0, y1 - y0, 16)
    lid -= mating
    # B-rep A & B may return None for empty intersections.
    for name, a, b in [
        ("board/base", board, base),
        ("header/lid", header, lid),
        ("connector path/lid", mating, lid),
        ("base/lid", base, lid),
    ]:
        overlap = a & b
        if overlap is not None and overlap.volume > 1e-5:
            raise ValueError(f"{name} volume collision: {overlap.volume}")
    base_res = export(root, "enclosure-base", base, (38, 28, 18))
    lid_res = export(root, "enclosure-lid", lid, (38, 28, 2))
    # Export board STL for visual assembly render
    board_stl = root / "board-positioned.stl"
    export_stl(board, board_stl, tolerance=0.05, angular_tolerance=0.2)
    fig = plt.figure(figsize=(6, 4.5))
    ax = fig.add_subplot(projection="3d")
    for stl_path, color, alpha in (
        (root / "enclosure-base.stl", "#32818b", 0.55),
        (board_stl, "#2e7d32", 0.95),
        (root / "enclosure-lid.stl", "#d9822b", 0.45),
    ):
        m = trimesh.load_mesh(stl_path)
        ax.plot_trisurf(*m.vertices.T, triangles=m.faces, color=color, alpha=alpha, linewidth=0)
    ax.set_xlim(-outer, width + outer)
    ax.set_ylim(-depth - outer, outer)
    ax.set_zlim(0, 20)
    ax.set_box_aspect((38, 28, 20))
    ax.set(xlabel="X (mm)", ylabel="Y (mm)", zlabel="Z (mm)", title="Hybrid Assembly (Base + PCB + Lid)")
    fig.savefig(root / "assembly.png", dpi=130)
    plt.close(fig)
    return {
        "base": base_res,
        "lid": lid_res,
        "pcb_clearance_mm": clearance,
        "board_step_checked": True,
        "connector_envelope_checked": True,
        "collisions_checked": ["board/base", "header/lid", "connector path/lid", "base/lid"],
        "collisions_mm3": 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("fdm", "resin", "reconstruction", "hybrid"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--pcb-root", type=Path)
    args = parser.parse_args()
    if args.task == "fdm":
        res = fdm(args.output)
    elif args.task == "resin":
        res = resin(args.output)
    elif args.task == "reconstruction":
        res = reconstruction(args.output)
    else:
        if not args.pcb_root:
            parser.error("--pcb-root is required for hybrid")
        res = hybrid(args.output, args.pcb_root)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

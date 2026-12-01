"""Parametric 5th-gen stealth fighter jet 3D CGI asset generator (After Effects / glTF 2.0 / OBJ)."""
import argparse
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pygltflib
import trimesh


def _make_prism_loft(sections, close_caps=True):
    """Build a watertight triangulated mesh from ordered cross-section rings [(N, 3), ...]."""
    ring_n = len(sections[0])
    verts = []
    faces = []
    for ring in sections:
        verts.extend(ring)
    for s in range(len(sections) - 1):
        base0 = s * ring_n
        base1 = (s + 1) * ring_n
        for i in range(ring_n):
            j = (i + 1) % ring_n
            faces.append([base0 + i, base0 + j, base1 + j])
            faces.append([base0 + i, base1 + j, base1 + i])
    if close_caps:
        # Front cap
        front_center = np.mean(sections[0], axis=0)
        fc_idx = len(verts)
        verts.append(front_center)
        for i in range(ring_n):
            j = (i + 1) % ring_n
            faces.append([fc_idx, j, i])
        # Back cap
        back_center = np.mean(sections[-1], axis=0)
        bc_idx = len(verts)
        verts.append(back_center)
        last_base = (len(sections) - 1) * ring_n
        for i in range(ring_n):
            j = (i + 1) % ring_n
            faces.append([bc_idx, last_base + i, last_base + j])
    mesh = trimesh.Trimesh(vertices=np.asarray(verts, dtype=np.float64), faces=np.asarray(faces, dtype=np.int64), process=True)
    trimesh.repair.fix_normals(mesh)
    return mesh


def _chine_section(z, half_w, top_h, bot_h, chine_y=0.0, n_top=7, n_bot=7):
    """Stealth chined fuselage cross-section in Y-up meters (Z forward)."""
    pts = []
    # Top arch from +X (right chine) over +Y crown to -X (left chine)
    for k in range(n_top):
        t = k / (n_top - 1)
        ang = t * math.pi
        x = half_w * math.cos(ang)
        y = chine_y + top_h * (math.sin(ang) ** 0.85)
        pts.append([x, y, z])
    # Bottom belly from -X back toward +X (excluding duplicate endpoints)
    for k in range(1, n_bot - 1):
        t = k / (n_bot - 1)
        ang = math.pi + t * math.pi
        x = half_w * math.cos(ang)
        y = chine_y + bot_h * math.sin(ang)
        pts.append([x, y, z])
    return np.asarray(pts, dtype=np.float64)


def _swept_airfoil_wing(root_pts, tip_pts, root_t, tip_t, side=1.0):
    """Build a tapered swept lifting surface (airfoil-like diamond/hex cross-section)."""
    def ring(le, te, thick):
        le = np.asarray(le, dtype=np.float64)
        te = np.asarray(te, dtype=np.float64)
        chord = te - le
        p1 = le
        p2 = le + 0.30 * chord + np.array([0.0, thick * 0.52, 0.0])
        p3 = le + 0.72 * chord + np.array([0.0, thick * 0.30, 0.0])
        p4 = te
        p5 = le + 0.72 * chord + np.array([0.0, -thick * 0.24, 0.0])
        p6 = le + 0.30 * chord + np.array([0.0, -thick * 0.42, 0.0])
        arr = np.vstack([p1, p2, p3, p4, p5, p6])
        if side < 0:
            arr[:, 0] *= -1.0
        return arr

    r0 = ring(root_pts[0], root_pts[1], root_t)
    r1 = ring(tip_pts[0], tip_pts[1], tip_t)
    return _make_prism_loft([r0, r1], close_caps=True)


def _canted_vstab(side=1.0):
    """Canted stealth twin vertical tail fin (cant angle ~26 deg outward)."""
    cant = math.radians(26.0)
    dx_tip = side * 2.15 * math.sin(cant)
    dy_tip = 2.15 * math.cos(cant)

    def fin_ring(base_x, base_y, z_le, z_te, thick):
        chord = z_te - z_le
        nx = side * math.cos(cant)
        ny = -math.sin(cant)
        off = np.array([nx, ny, 0.0]) * (thick * 0.5)
        pts = [
            np.array([base_x, base_y, z_le]),
            np.array([base_x, base_y, z_le + 0.32 * chord]) + off,
            np.array([base_x, base_y, z_le + 0.75 * chord]) + off * 0.6,
            np.array([base_x, base_y, z_te]),
            np.array([base_x, base_y, z_le + 0.75 * chord]) - off * 0.6,
            np.array([base_x, base_y, z_le + 0.32 * chord]) - off,
        ]
        return np.vstack(pts)

    rx, ry = side * 1.15, 0.22
    r0 = fin_ring(rx, ry, -3.55, -6.45, 0.14)
    r1 = fin_ring(rx + dx_tip, ry + dy_tip, -5.25, -6.95, 0.06)
    return _make_prism_loft([r0, r1], close_caps=True)


def _cylinder_z(radius_front, radius_back, length, center_x, center_y, z_front, segments=24):
    rings = []
    for z, r in ((z_front, radius_front), (z_front - length, radius_back)):
        pts = [
            [center_x + r * math.cos(2 * math.pi * i / segments),
             center_y + r * math.sin(2 * math.pi * i / segments), z]
            for i in range(segments)
        ]
        rings.append(np.asarray(pts, dtype=np.float64))
    return _make_prism_loft(rings, close_caps=True)


def build_fighter_jet_parts():
    """Return list of (node_name, material_key, trimesh.Trimesh) in Y-up meters, +Z forward."""
    parts = []

    # 1. Nose radome (Z = +7.75 down to +5.15 m)
    nose_specs = [
        (7.75, 0.04, 0.03, 0.03, -0.02),
        (7.10, 0.26, 0.20, 0.16, -0.03),
        (6.20, 0.56, 0.38, 0.28, -0.04),
        (5.15, 0.86, 0.54, 0.38, -0.04),
    ]
    parts.append(("nose_radome", "radome_composite", _make_prism_loft([_chine_section(*s) for s in nose_specs])))

    # 2. Main stealth chined fuselage (Z = +5.15 down to -6.50 m)
    fuse_specs = [
        (5.15, 0.86, 0.54, 0.38, -0.04),
        (3.80, 1.18, 0.64, 0.44, -0.03),
        (2.10, 1.52, 0.72, 0.48, -0.02),
        (0.00, 1.72, 0.76, 0.52, 0.00),
        (-2.40, 1.74, 0.74, 0.50, 0.00),
        (-4.60, 1.62, 0.66, 0.46, 0.00),
        (-6.50, 1.38, 0.46, 0.38, 0.00),
    ]
    parts.append(("fuselage_body", "airframe_stealth", _make_prism_loft([_chine_section(*s) for s in fuse_specs])))

    # 3. Bubble cockpit canopy (Z = +4.55 to +1.05 m)
    canopy_specs = [
        (4.55, 0.08, 0.05, 0.02, 0.52),
        (3.85, 0.44, 0.42, 0.05, 0.56),
        (2.90, 0.54, 0.56, 0.05, 0.60),
        (1.95, 0.46, 0.46, 0.05, 0.62),
        (1.05, 0.14, 0.12, 0.02, 0.66),
    ]
    parts.append(("canopy_glass", "canopy_glass", _make_prism_loft([_chine_section(*s) for s in canopy_specs])))

    # 4. Left & right diverterless stealth air intakes
    for side, label in ((1.0, "right"), (-1.0, "left")):
        intake_rings = []
        for z, w, h, cx in (
            (3.15, 0.42, 0.36, side * 1.24),
            (2.20, 0.48, 0.42, side * 1.38),
            (0.40, 0.46, 0.40, side * 1.44),
            (-2.10, 0.36, 0.34, side * 1.35),
        ):
            r = _chine_section(z, w, h, h * 0.7, chine_y=-0.05, n_top=5, n_bot=5)
            r[:, 0] += cx
            intake_rings.append(r)
        parts.append((f"intake_{label}", "airframe_stealth", _make_prism_loft(intake_rings)))

    # 5. Swept stealth delta main wings (total wingspan ~10.8 m)
    for side, label in ((1.0, "right"), (-1.0, "left")):
        wing = _swept_airfoil_wing(
            root_pts=([1.48, 0.02, 1.55], [1.48, 0.02, -3.45]),
            tip_pts=([5.40, -0.10, -1.75], [5.40, -0.10, -3.15]),
            root_t=0.34, tip_t=0.07, side=side,
        )
        parts.append((f"wing_{label}", "airframe_stealth", wing))

    # 6. Rear all-moving horizontal stabilators
    for side, label in ((1.0, "right"), (-1.0, "left")):
        stab = _swept_airfoil_wing(
            root_pts=([1.22, 0.00, -4.35], [1.22, 0.00, -6.55]),
            tip_pts=([3.45, -0.05, -5.85], [3.45, -0.05, -6.95]),
            root_t=0.18, tip_t=0.05, side=side,
        )
        parts.append((f"stabilator_{label}", "airframe_stealth", stab))

    # 7. Canted twin vertical stabilizers
    for side, label in ((1.0, "right"), (-1.0, "left")):
        parts.append((f"vstab_{label}", "airframe_stealth", _canted_vstab(side=side)))

    # 8. Twin thrust-vectoring titanium exhaust nozzles & afterburner cores
    for side, label in ((1.0, "right"), (-1.0, "left")):
        cx = side * 0.66
        parts.append((f"nozzle_{label}", "nozzle_titanium", _cylinder_z(0.46, 0.37, 1.15, cx, 0.0, -6.40)))
        parts.append((f"afterburner_{label}", "afterburner_emissive", _cylinder_z(0.28, 0.16, 0.40, cx, 0.0, -7.35)))

    return parts


MATERIALS = {
    "airframe_stealth": {
        "baseColorFactor": [0.24, 0.27, 0.31, 1.0],
        "metallicFactor": 0.18,
        "roughnessFactor": 0.56,
        "emissiveFactor": [0.0, 0.0, 0.0],
        "alphaMode": "OPAQUE",
    },
    "radome_composite": {
        "baseColorFactor": [0.18, 0.20, 0.24, 1.0],
        "metallicFactor": 0.08,
        "roughnessFactor": 0.45,
        "emissiveFactor": [0.0, 0.0, 0.0],
        "alphaMode": "OPAQUE",
    },
    "canopy_glass": {
        "baseColorFactor": [0.72, 0.58, 0.22, 0.72],
        "metallicFactor": 0.15,
        "roughnessFactor": 0.08,
        "emissiveFactor": [0.0, 0.0, 0.0],
        "alphaMode": "BLEND",
    },
    "nozzle_titanium": {
        "baseColorFactor": [0.34, 0.32, 0.30, 1.0],
        "metallicFactor": 0.88,
        "roughnessFactor": 0.28,
        "emissiveFactor": [0.0, 0.0, 0.0],
        "alphaMode": "OPAQUE",
    },
    "afterburner_emissive": {
        "baseColorFactor": [0.95, 0.65, 0.25, 1.0],
        "metallicFactor": 0.0,
        "roughnessFactor": 0.2,
        "emissiveFactor": [1.0, 0.52, 0.15],
        "alphaMode": "OPAQUE",
    },
}


def compute_box_uvs(vertices, normals):
    """Deterministic tri-planar box projection UVs in [0, 1] scaled per meter."""
    uvs = np.zeros((len(vertices), 2), dtype=np.float32)
    abs_n = np.abs(normals)
    dominant = np.argmax(abs_n, axis=1)
    scale = 0.08  # 1 UV tile per 12.5 m
    for i, axis in enumerate(dominant):
        x, y, z = vertices[i]
        if axis == 0:
            uvs[i] = [z * scale + 0.5, y * scale + 0.5]
        elif axis == 1:
            uvs[i] = [x * scale + 0.5, z * scale + 0.5]
        else:
            uvs[i] = [x * scale + 0.5, y * scale + 0.5]
    return uvs


def export_glb(parts, out_path):
    """Export multi-node, multi-material glTF 2.0 binary (.glb) with normals & UVs."""
    bin_blob = bytearray()
    buffer_views = []
    accessors = []
    meshes = []
    nodes = []
    mat_keys = list(MATERIALS.keys())
    mat_index = {k: i for i, k in enumerate(mat_keys)}

    def append_bytes(arr, target=None):
        raw = arr.tobytes()
        while len(bin_blob) % 4 != 0:
            bin_blob.append(0)
        offset = len(bin_blob)
        bin_blob.extend(raw)
        bv = pygltflib.BufferView(buffer=0, byteOffset=offset, byteLength=len(raw), target=target)
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    for node_name, mat_key, mesh in parts:
        verts = np.ascontiguousarray(mesh.vertices, dtype=np.float32)
        norms = np.ascontiguousarray(mesh.vertex_normals, dtype=np.float32)
        uvs = np.ascontiguousarray(compute_box_uvs(verts, norms), dtype=np.float32)
        indices = np.ascontiguousarray(mesh.faces.reshape(-1), dtype=np.uint32)

        bv_pos = append_bytes(verts, pygltflib.ARRAY_BUFFER)
        acc_pos = len(accessors)
        accessors.append(pygltflib.Accessor(
            bufferView=bv_pos, componentType=pygltflib.FLOAT, count=len(verts),
            type=pygltflib.VEC3,
            min=verts.min(axis=0).astype(float).tolist(),
            max=verts.max(axis=0).astype(float).tolist(),
        ))

        bv_norm = append_bytes(norms, pygltflib.ARRAY_BUFFER)
        acc_norm = len(accessors)
        accessors.append(pygltflib.Accessor(
            bufferView=bv_norm, componentType=pygltflib.FLOAT, count=len(norms),
            type=pygltflib.VEC3,
        ))

        bv_uv = append_bytes(uvs, pygltflib.ARRAY_BUFFER)
        acc_uv = len(accessors)
        accessors.append(pygltflib.Accessor(
            bufferView=bv_uv, componentType=pygltflib.FLOAT, count=len(uvs),
            type=pygltflib.VEC2,
        ))

        bv_idx = append_bytes(indices, pygltflib.ELEMENT_ARRAY_BUFFER)
        acc_idx = len(accessors)
        accessors.append(pygltflib.Accessor(
            bufferView=bv_idx, componentType=pygltflib.UNSIGNED_INT, count=len(indices),
            type=pygltflib.SCALAR,
            min=[int(indices.min())], max=[int(indices.max())],
        ))

        mesh_idx = len(meshes)
        meshes.append(pygltflib.Mesh(
            name=node_name,
            primitives=[pygltflib.Primitive(
                attributes=pygltflib.Attributes(POSITION=acc_pos, NORMAL=acc_norm, TEXCOORD_0=acc_uv),
                indices=acc_idx,
                material=mat_index[mat_key],
                mode=pygltflib.TRIANGLES,
            )],
        ))
        nodes.append(pygltflib.Node(name=node_name, mesh=mesh_idx))

    while len(bin_blob) % 4 != 0:
        bin_blob.append(0)

    gltf_materials = []
    for name in mat_keys:
        m = MATERIALS[name]
        gltf_materials.append(pygltflib.Material(
            name=name,
            pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(
                baseColorFactor=m["baseColorFactor"],
                metallicFactor=m["metallicFactor"],
                roughnessFactor=m["roughnessFactor"],
            ),
            emissiveFactor=m["emissiveFactor"],
            alphaMode=m["alphaMode"],
            doubleSided=False,
        ))

    root_node_idx = len(nodes)
    nodes.append(pygltflib.Node(name="StealthFighterJet_Root", children=list(range(len(parts)))))

    gltf = pygltflib.GLTF2(
        asset=pygltflib.Asset(version="2.0", generator="EngineerAnything cgi_jet.py"),
        scenes=[pygltflib.Scene(name="FighterJetScene", nodes=[root_node_idx])],
        scene=0,
        nodes=nodes,
        meshes=meshes,
        materials=gltf_materials,
        accessors=accessors,
        bufferViews=buffer_views,
        buffers=[pygltflib.Buffer(byteLength=len(bin_blob))],
    )
    gltf.set_binary_blob(bytes(bin_blob))
    gltf.save_binary(str(out_path))


def export_obj_mtl(parts, obj_path, mtl_path):
    """Export Element 3D / DCC compatible Wavefront OBJ + MTL with named groups, normals & UVs."""
    mtl_lines = ["# EngineerAnything Stealth Fighter Jet Materials"]
    for name, m in MATERIALS.items():
        r, g, b, a = m["baseColorFactor"]
        er, eg, eb = m["emissiveFactor"]
        mtl_lines.extend([
            f"newmtl {name}",
            f"Kd {r:.4f} {g:.4f} {b:.4f}",
            f"Ke {er:.4f} {eg:.4f} {eb:.4f}",
            f"d {a:.4f}",
            f"Pr {m['roughnessFactor']:.4f}",
            f"Pm {m['metallicFactor']:.4f}",
            "",
        ])
    mtl_path.write_text("\n".join(mtl_lines), encoding="utf-8")

    obj_lines = [
        "# EngineerAnything Stealth Fighter Jet (Y-up, meters, +Z forward)",
        f"mtllib {mtl_path.name}",
    ]
    v_off = vt_off = vn_off = 1
    for node_name, mat_key, mesh in parts:
        verts = mesh.vertices
        norms = mesh.vertex_normals
        uvs = compute_box_uvs(verts, norms)
        obj_lines.append(f"o {node_name}")
        obj_lines.append(f"usemtl {mat_key}")
        for vx, vy, vz in verts:
            obj_lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
        for u, v in uvs:
            obj_lines.append(f"vt {u:.6f} {v:.6f}")
        for nx, ny, nz in norms:
            obj_lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
        for f0, f1, f2 in mesh.faces:
            a, b, c = f0 + v_off, f1 + v_off, f2 + v_off
            obj_lines.append(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}")
        v_off += len(verts)
        vt_off += len(uvs)
        vn_off += len(norms)
    obj_path.write_text("\n".join(obj_lines) + "\n", encoding="utf-8")


def render_studio_sheet(parts, out_png):
    """Render 4-angle studio inspection sheet (3/4 hero, top, side, front)."""
    fig = plt.figure(figsize=(10, 8), facecolor="#0f172a")
    views = [
        ("3/4 Hero Perspective", 22, -48),
        ("Top Planform (Silhouette)", 88, -90),
        ("Side Profile", 2, -90),
        ("Front Aspect (Canted Fins)", 4, 0),
    ]
    color_map = {
        "airframe_stealth": "#475569",
        "radome_composite": "#334155",
        "canopy_glass": "#eab308",
        "nozzle_titanium": "#94a3b8",
        "afterburner_emissive": "#f97316",
    }
    for idx, (title, elev, azim) in enumerate(views, 1):
        ax = fig.add_subplot(2, 2, idx, projection="3d", facecolor="#0f172a")
        for _, mat_key, mesh in parts:
            # Plot with Z as forward-X, X as wingspan-Y, Y as vertical-Z for matplotlib 3D viewing
            v = mesh.vertices
            ax.plot_trisurf(
                v[:, 2], v[:, 0], v[:, 1],
                triangles=mesh.faces,
                color=color_map[mat_key],
                alpha=0.82 if mat_key == "canopy_glass" else 1.0,
                linewidth=0.12, edgecolor="#1e293b",
            )
        ax.set_xlim(-8.5, 8.5)
        ax.set_ylim(-6.0, 6.0)
        ax.set_zlim(-2.0, 4.0)
        ax.set_box_aspect((17, 12, 6))
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(title, color="#f8fafc", fontsize=10, pad=6)
        ax.set_axis_off()
    fig.suptitle("EngineerAnything — Stealth Fighter Jet CGI Asset (Y-up Meters, GLB + OBJ)", color="#f8fafc", fontsize=12)
    fig.tight_layout()
    fig.savefig(out_png, dpi=140, facecolor=fig.get_facecolor())
    plt.close(fig)


def generate(output_dir):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    parts = build_fighter_jet_parts()
    glb_path = out / "fighter-jet.glb"
    obj_path = out / "fighter-jet.obj"
    mtl_path = out / "fighter-jet.mtl"
    png_path = out / "fighter-jet-views.png"

    export_glb(parts, glb_path)
    export_obj_mtl(parts, obj_path, mtl_path)
    render_studio_sheet(parts, png_path)

    all_verts = np.vstack([m.vertices for _, _, m in parts])
    extents = (all_verts.max(axis=0) - all_verts.min(axis=0)).tolist()
    total_tris = int(sum(len(m.faces) for _, _, m in parts))
    return {
        "nodes": [name for name, _, _ in parts],
        "materials": list(MATERIALS.keys()),
        "total_triangles": total_tris,
        "extents_m_xyz": [round(v, 4) for v in extents],
        "wingspan_m": round(extents[0], 4),
        "height_m": round(extents[1], 4),
        "length_m": round(extents[2], 4),
        "files": [glb_path.name, obj_path.name, mtl_path.name, png_path.name],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(generate(args.output), indent=2))


if __name__ == "__main__":
    main()

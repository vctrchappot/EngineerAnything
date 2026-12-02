"""Product renderings in Blender (bpy): scene build, fasteners from the catalogue, checks, Cycles shots.

Called by ``blender_studio.py --scene``; the scene format, presets and fastener data live in ``render_scene.py``
(stdlib). This module needs ``bpy`` (Blender as a Python module or Blender's own interpreter) and numpy.

Pipeline: build parts, helpers and fasteners once in the assembly frame -> geometric checks on the assembled
state (fastener on hole axis, seated, interpenetration) -> per shot: visibility, explosion, floor, camera
fit, crop check -> render -> image checks -> contact sheet (draft) -> ``render_report.json``.
"""
import json
import math
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree

import render_scene as rs

DISCLAIMER = ("Renderings are presentation material, not proof of function, strength or fit. "
              "Estimated or simplified bodies are listed under estimated_bodies.")
TEXT_RGB = (30, 32, 36)
BED_RGB, GRID_RGB = (52, 54, 58), (105, 108, 114)
CONTACT_TOL_MM = 0.5        # head/nut bearing gap and part-to-part contact tolerance
PENETRATION_TOL_MM = 0.1


# ============================================================================ small helpers
def _link(obj, coll=None):
    (coll or bpy.context.scene.collection).objects.link(obj)
    return obj


def _material(name, rgb, roughness, metallic=0.0, coat=0.0, alpha=1.0, emission=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    lin = rs.srgb_to_linear(rgb)
    b.inputs["Base Color"].default_value = (*lin, 1.0)
    b.inputs["Roughness"].default_value = roughness
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Alpha"].default_value = alpha
    if emission:
        nt = m.node_tree
        tc, sep = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
        add, ramp = nt.nodes.new("ShaderNodeMath"), nt.nodes.new("ShaderNodeValToRGB")
        add.operation = "ADD"
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs["X"], add.inputs[0])
        nt.links.new(sep.outputs["Y"], add.inputs[1])
        nt.links.new(add.outputs[0], ramp.inputs[0])
        e = ramp.color_ramp.elements
        e[0].position, e[0].color = 0.0, (0.004, 0.010, 0.035, 1)
        e[1].position, e[1].color = 1.0, (0.06, 0.16, 0.36, 1)
        ramp.color_ramp.elements.new(0.55).color = (0.015, 0.035, 0.11, 1)
        nt.links.new(ramp.outputs[0], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emission
    return m


class Materials:
    def __init__(self):
        self.cache = {}

    def get(self, preset, rgb=None):
        spec = rs.MATERIALS[preset]
        colour = tuple(spec.get("rgb") or rgb or (150, 152, 158))
        key = (preset, colour)
        if key not in self.cache:
            self.cache[key] = _material(f"{preset}_{'%02x%02x%02x' % colour}", colour, spec["roughness"],
                                        spec.get("metallic", 0.0), spec.get("coat", 0.0), spec.get("alpha", 1.0),
                                        spec.get("emission", 0.0))
        return self.cache[key]


def _mesh_from_bm(bm, name):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def _revolve(profile, name, segments=48):
    """Solid of revolution about Z from an (r, z) polyline whose ends lie on the axis or that is closed."""
    bm = bmesh.new()
    closed = profile[0] == profile[-1]
    pts = profile[:-1] if closed else profile
    verts = [bm.verts.new((r, 0.0, z)) for r, z in pts]
    edges = [bm.edges.new((verts[i], verts[i + 1])) for i in range(len(verts) - 1)]
    if closed:
        edges.append(bm.edges.new((verts[-1], verts[0])))
    bmesh.ops.spin(bm, geom=verts + edges, cent=(0, 0, 0), axis=(0, 0, 1), angle=2 * math.pi,
                   steps=segments, use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _mesh_from_bm(bm, name)


def _prism(n, radius, z0, z1, name, rotation=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=radius, radius2=radius, depth=z1 - z0,
                          matrix=Matrix.Translation((0, 0, (z0 + z1) / 2)) @ Matrix.Rotation(rotation, 4, "Z"))
    return _mesh_from_bm(bm, name)


def _box_mesh(size, name, center=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(center) @ Matrix.Diagonal((*size, 1.0)))
    return _mesh_from_bm(bm, name)


def _boolean(me_a, me_b, operation):
    """Exact boolean of two meshes (both in the same local frame); returns a new mesh, inputs removed."""
    oa, ob = _link(bpy.data.objects.new("_bool_a", me_a)), _link(bpy.data.objects.new("_bool_b", me_b))
    mod = oa.modifiers.new("bool", "BOOLEAN")
    mod.operation, mod.object, mod.solver = operation, ob, "EXACT"
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    res = bpy.data.meshes.new_from_object(oa.evaluated_get(dg))
    for o, me in ((oa, me_a), (ob, me_b)):
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
    return res


def _smooth(me, angle_deg=rs.LOOK["sharp_angle_deg"]):
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(angle_deg))


# ============================================================================ fastener meshes
def _thread_profile(r_major, r_minor, pitch, z_top, z_end):
    """Zig-zag (r, z) points from z_top down to z_end: rings read as threads at product-shot scale."""
    pts, z, half = [], z_top, pitch / 2.0
    pts.append((r_major, z))
    k = 0
    while z - half > z_end + pitch * 0.6:
        z -= half
        k += 1
        pts.append((r_minor if k % 2 else r_major, z))
    tip = max(r_minor - 0.08 * r_major, r_minor * 0.8)
    pts.append((r_minor, z_end + pitch * 0.4))
    pts.append((tip, z_end))
    return pts


def fastener_mesh(geo, name):
    """Mesh in the fastener's local frame (see render_scene / cad_features placement conventions)."""
    d = geo["d"]
    if geo["kind"] == "screw":
        L, D, H = geo["length_mm"], geo["head_d"], geo["head_h"]
        r_maj, r_min = 0.49 * d, 0.42 * d
        if geo["shape"] == "countersunk":
            band = 0.04 * D
            cone_end = -(band + (D / 2 - r_maj))
            prof = [(0.0, 0.0), (D / 2 - 0.02 * D, 0.0), (D / 2, -0.02 * D), (D / 2, -band), (r_maj, cone_end)]
            prof += _thread_profile(r_maj, r_min, geo["pitch"], cone_end - 0.3 * d, -L)
            prof.append((0.0, -L))
            me = _revolve(prof, name)
            depth, top = 0.6 * H, 0.0
        else:
            if geo["shape"] == "button":
                prof = [(0.0, H)]
                for k in range(1, 9):
                    t = math.radians(90.0 * k / 8)
                    prof.append((D / 2 * math.sin(t), 0.22 * H + 0.78 * H * math.cos(t)))
                prof += [(D / 2, 0.06 * H), (D / 2 - 0.02 * D, 0.0)]
            else:
                f = 0.08 * D
                prof = [(0.0, H)]
                for k in range(0, 5):
                    t = math.radians(90.0 * k / 4)
                    prof.append((D / 2 - f + f * math.sin(t), H - f + f * math.cos(t)))
                prof += [(D / 2, 0.04 * H), (D / 2 - 0.03 * D, 0.0)]
            prof.append((r_maj, 0.0))
            prof += _thread_profile(r_maj, r_min, geo["pitch"], -0.5 * geo["pitch"], -L)
            prof.append((0.0, -L))
            me = _revolve(prof, name)
            depth, top = 0.6 * H, H
        key = geo.get("key_af")
        if key:
            cut = _prism(6, key / math.sqrt(3.0), top - depth, top + 1.0, name + "_key")
        else:                       # cross recess
            arm = 0.6 * D
            bm = bmesh.new()
            for sx, sy in ((arm, 0.18 * D), (0.18 * D, arm)):
                bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, top - depth / 2 + 0.5))
                                      @ Matrix.Diagonal((sx, sy, depth + 1.0, 1.0)))
            cut = _mesh_from_bm(bm, name + "_cross")
        me = _boolean(me, cut, "DIFFERENCE")
    elif geo["kind"] == "nut":
        af, h = geo["af"], geo["h"]
        rc = af / math.sqrt(3.0)
        r_w, r_in = 0.475 * af, 0.5 * d
        c = (rc * 1.02 - r_w) * math.tan(math.radians(30.0))
        ring = [(r_in, 0.0), (r_w, 0.0), (rc * 1.02, c), (rc * 1.02, h - c), (r_w, h), (r_in, h),
                (r_in - 0.06 * d, h - 0.06 * d), (r_in - 0.06 * d, 0.06 * d), (r_in, 0.0)]
        if geo["shape"] == "nyloc":
            ring = [(r_in, 0.0), (r_w, 0.0), (rc * 1.02, c), (rc * 1.02, 0.7 * h), (r_w, 0.75 * h), (0.42 * af, h),
                    (r_in, h), (r_in, 0.0)]
        me = _boolean(_revolve(ring, name), _prism(6, rc, -0.1, h + 0.1, name + "_hex", rotation=math.pi / 6),
                      "INTERSECT")
    else:   # heat-set insert: top at 0, length along -Z
        L, r_o, r_in = geo["length_mm"], geo["od"] / 2.0, 0.5 * d
        prof = [(r_in, 0.0), (r_o, 0.0)]
        for k in range(1, 4):
            z = -L * k / 4
            prof += [(r_o, z + 0.12 * L), (r_o * 0.9, z + 0.06 * L), (r_o, z)]
        prof += [(r_in, -L), (r_in, 0.0)]
        me = _revolve(prof, name)
    _smooth(me, 30.0)
    return me


def _fastener_rotation(f):
    local = Vector((0, 0, 1)) if f["kind"] == "nut" else Vector((0, 0, -1))
    return local.rotation_difference(Vector(f["axis"])).to_matrix().to_4x4()


# ============================================================================ geometry queries
def _world_tris(objs):
    """(verts Nx3, tris Mx3) in world space of the evaluated meshes of ``objs``."""
    dg = bpy.context.evaluated_depsgraph_get()
    vs, ts, off = [], [], 0
    for o in objs:
        eo = o.evaluated_get(dg)
        me = eo.to_mesh()
        me.calc_loop_triangles()
        n = len(me.vertices)
        co = np.empty(n * 3, dtype=np.float64)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        mw = np.array(o.matrix_world)
        co = co @ mw[:3, :3].T + mw[:3, 3]
        tri = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("vertices", tri)
        vs.append(co)
        ts.append(tri.reshape(-1, 3) + off)
        off += n
        eo.to_mesh_clear()
    if not vs:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(vs), np.vstack(ts)


def _bvh(objs):
    v, t = _world_tris(objs)
    if not len(t):
        return None
    return BVHTree.FromPolygons(v.tolist(), t.tolist(), epsilon=0.0)


def _samples(objs, limit=4000):
    v, t = _world_tris(objs)
    if not len(v):
        return v
    pts = np.vstack([v, v[t].mean(axis=1)]) if len(t) else v
    if len(pts) > limit:
        pts = pts[np.linspace(0, len(pts) - 1, limit).astype(int)]
    return pts


def _bounds(objs):
    v, _ = _world_tris(objs)
    if not len(v):
        return None
    return v.min(axis=0), v.max(axis=0)


def _material_intervals(bvhs, origin, direction, length, reach):
    """Inside-material intervals (t0, t1) along origin + t*direction, t in [-reach, length + reach].

    ``bvhs`` is one BVH per closed body; intervals are computed per body and merged, so faces that touch
    between two bodies (a lid resting on a rim) are not lost to the ray-advance epsilon.
    """
    if not isinstance(bvhs, (list, tuple)):
        bvhs = [bvhs]
    o, d = Vector(origin), Vector(direction).normalized()
    start, total = o - d * reach, length + 2 * reach
    merged = []
    for bvh in bvhs:
        pos, travelled, events = start, 0.0, []
        for _ in range(400):
            loc, nor, _, dist = bvh.ray_cast(pos, d, total - travelled)
            if loc is None:
                break
            travelled += dist
            events.append((travelled - reach, nor.dot(d) < 0))
            pos = loc + d * 1e-4
            travelled += 1e-4
        depth, t_in = 0, None
        for t, entering in events:
            if entering:
                depth += 1
                if depth == 1:
                    t_in = t
            elif depth > 0:
                depth -= 1
                if depth == 0:
                    merged.append((t_in, t))
    merged.sort()
    out = []
    for t0, t1 in merged:
        if out and t0 <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(out[-1][1], t1))
        else:
            out.append((t0, t1))
    return out


def _overlap(intervals, a, b):
    return sum(max(0.0, min(t1, b) - max(t0, a)) for t0, t1 in intervals)


def _perp_basis(axis):
    a = Vector(axis).normalized()
    u = a.orthogonal().normalized()
    return a, u, a.cross(u).normalized()


def _ring(axis, radius, n=8):
    a, u, v = _perp_basis(axis)
    return [(u * math.cos(2 * math.pi * k / n) + v * math.sin(2 * math.pi * k / n)) * radius for k in range(n)]


_PARITY_DIRS = (Vector((0.5773, 0.5774, 0.5775)).normalized(), Vector((-0.6234, 0.2817, 0.7293)).normalized(),
                Vector((0.1937, -0.8761, -0.4413)).normalized())


def _inside(bvh, p, reach=1e5):
    """Point-in-solid test against one closed mesh: ray parity, majority of three skewed directions."""
    votes = 0
    for direction in _PARITY_DIRS:
        pos, hits = Vector(p), 0
        for _ in range(200):
            loc, _, _, _ = bvh.ray_cast(pos, direction, reach)
            if loc is None:
                break
            hits += 1
            pos = loc + direction * 1e-4
        votes += hits % 2
    return votes >= 2


def _penetration(points, bvh, tol=PENETRATION_TOL_MM, box=None):
    """(count of sample points more than ``tol`` inside the closed mesh, max depth).

    ``box`` (min, max) of the target mesh skips points that cannot be inside it.
    """
    count, depth = 0, 0.0
    if bvh is None:
        return 0, 0.0
    if box is not None and len(points):
        lo, hi = box[0] - tol, box[1] + tol
        points = points[np.all((points > lo) & (points < hi), axis=1)]
    for p in points:
        v = Vector(p)
        loc, _, _, dist = bvh.find_nearest(v)
        if loc is None or dist <= tol:
            continue
        if _inside(bvh, v):
            count += 1
            depth = max(depth, dist)
    return count, depth


def _min_distance(points, bvh):
    best = math.inf
    if bvh is None:
        return best
    for p in points:
        loc, _, _, dist = bvh.find_nearest(Vector(p))
        if loc is not None:
            best = min(best, dist)
    return best


# ============================================================================ scene build
class Studio:
    def __init__(self, scene, log=print):
        self.s = scene
        self.log = log
        self.mats = Materials()
        self.items = []      # dicts: id, kind(part/helper/fastener), obj, base (Matrix), data
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        sc.unit_settings.system = "METRIC"
        sc.unit_settings.scale_length = 0.001
        sc.unit_settings.length_unit = "MILLIMETERS"

    # ----------------------------------------------------------------- import
    def _import(self, path, scale=1.0):
        before = set(bpy.data.objects)
        ext = Path(path).suffix.lower()
        if ext == ".stl":
            bpy.ops.wm.stl_import(filepath=path, global_scale=scale)
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=path, global_scale=scale)
        elif ext == ".ply":
            bpy.ops.wm.ply_import(filepath=path, global_scale=scale)
        else:
            bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        meshes = [o for o in new if o.type == "MESH"]
        for o in new:
            if o.type != "MESH":
                bpy.data.objects.remove(o)
        if not meshes:
            raise ValueError(f"no mesh in {path}")
        if len(meshes) > 1:
            with bpy.context.temp_override(active_object=meshes[0], selected_editable_objects=meshes,
                                           selected_objects=meshes):
                bpy.ops.object.join()
        obj = meshes[0]
        obj.data.transform(obj.matrix_world)
        obj.matrix_world = Matrix.Identity(4)
        return obj

    def build(self):
        s = self.s
        for p in s["parts"]:
            obj = self._import(p["file"])
            obj.name = p["id"]
            if p["material"] != "original":
                obj.data.materials.clear()
                obj.data.materials.append(self.mats.get(p["material"], p["color"]))
            if p["smooth"]:
                _smooth(obj.data)
            base = Matrix.Translation(p["position"]) @ Euler([math.radians(a) for a in p["rotation"]]).to_matrix().to_4x4()
            obj.matrix_world = base
            self.items.append({"id": p["id"], "kind": "part", "obj": obj, "base": base.copy(), "data": p})
        for h in s["helpers"]:
            if h["type"] == "box":
                me = _box_mesh(h["size"], h["id"])
                base = Matrix.Translation(h["center"])
            elif h["type"] == "cylinder":
                me = _prism(48, h["radius"], -h["height"] / 2, h["height"] / 2, h["id"])
                base = Matrix.Translation(h["center"]) @ Vector((0, 0, 1)).rotation_difference(
                    Vector(h["axis"])).to_matrix().to_4x4()
            else:
                o = self._import(h["file"])
                me = o.data
                bpy.data.objects.remove(o)
                base = Matrix.Translation(h["position"])
            obj = _link(bpy.data.objects.new(h["id"], me))
            if h["type"] == "box" and h.get("bevel"):
                mod = obj.modifiers.new("bevel", "BEVEL")
                mod.width, mod.segments, mod.limit_method = h["bevel"], 3, "ANGLE"
            obj.data.materials.append(self.mats.get(h["material"], h["color"]))
            _smooth(obj.data)
            obj.matrix_world = base
            self.items.append({"id": h["id"], "kind": "helper", "obj": obj, "base": base.copy(), "data": h})
        cache = {}
        for f in s["fasteners"]:
            key = (f["standard"], f["size"], f.get("length_mm"))
            if key not in cache:
                cache[key] = fastener_mesh(f, f"{f['standard']} {f['size']}" + (
                    f"x{f['length_mm']:g}" if f.get("length_mm") and f["kind"] == "screw" else ""))
            obj = _link(bpy.data.objects.new(f["id"], cache[key]))
            if not cache[key].materials:
                cache[key].materials.append(self.mats.get(rs.FASTENER_MATERIAL[f["kind"]]))
            base = Matrix.Translation(f["position"]) @ _fastener_rotation(f)
            obj.matrix_world = base
            self.items.append({"id": f["id"], "kind": "fastener", "obj": obj, "base": base.copy(), "data": f})
        bpy.context.view_layer.update()
        self.solid_items = [i for i in self.items if i["kind"] in ("part", "helper")]
        b = _bounds([i["obj"] for i in self.items])
        self.diag = float(np.linalg.norm(b[1] - b[0])) if b else 100.0

    # ----------------------------------------------------------------- assembled-state checks
    def fastener_checks(self):
        parts = [i["obj"] for i in self.items if i["kind"] == "part"]
        bvh = [b for b in (_bvh([o]) for o in parts) if b is not None] or None
        reach = self.diag + 10.0
        out = []
        for it in (i for i in self.items if i["kind"] == "fastener"):
            f = it["data"]
            p, a = Vector(f["position"]), Vector(f["axis"]).normalized()
            row = {"id": f["id"], "item": f"{f['standard']} {f['size']}" + (
                f"x{f['length_mm']:g}" if f["kind"] == "screw" else ""), "part": f["part"],
                "position": [round(c, 3) for c in f["position"]], "axis": [round(c, 4) for c in f["axis"]]}
            if bvh is None:
                row.update(passed=False, reason="no parts")
                out.append(row)
                continue
            if f["kind"] == "screw":
                s0 = f["head_h"] if f["shape"] == "countersunk" else 0.0
                s1, hole_r = f["length_mm"], f["clearance_d"] / 2.0
            elif f["kind"] == "nut":
                s0, s1, hole_r = 0.0, f["h"], f["af"] / math.sqrt(3.0) + 0.2
            else:
                s0, s1, hole_r = 0.0, f["length_mm"], f["od"] / 2.0
            ax = _material_intervals(bvh, p, a, s1, reach)
            in_material = _overlap(ax, s0 + 0.3, s1 - 0.3)
            ring = _ring(a, hole_r + 0.6)
            surrounded = sum(1 for off in ring
                             if _overlap(_material_intervals(bvh, p + off, a, s1, reach), s0, s1) >= min(1.0, 0.3 * (s1 - s0)))
            gaps = []
            if f["kind"] == "screw":
                if f["shape"] == "countersunk":
                    r_c = (0.49 * f["d"] + f["head_d"] / 2.0) / 2.0
                    expected = 0.04 * f["head_d"] + (f["head_d"] / 2.0 - r_c)
                    for off in _ring(a, r_c, 6):
                        iv = [iv for iv in _material_intervals(bvh, p + off, a, s1, reach) if iv[1] > -0.5]
                        if iv:
                            gaps.append(iv[0][0] - expected)
                else:
                    r_b = (f["clearance_d"] / 2.0 + f["head_d"] / 2.0) / 2.0
                    for off in _ring(a, r_b, 6):
                        iv = [iv for iv in _material_intervals(bvh, p + off, a, s1, reach) if iv[1] > -0.5]
                        if iv:
                            gaps.append(iv[0][0])
            elif f["kind"] == "nut":
                r_b = (0.6 * f["d"] + f["af"] / 2.0) / 2.0
                for off in _ring(a, r_b, 6):
                    ivs = _material_intervals(bvh, p + off, a, s1, reach)
                    below = [t1 for t0, t1 in ivs if t1 <= 0.5 and t1 > -3.0]
                    above = [t0 for t0, t1 in ivs if t0 >= s1 - 0.5 and t0 < s1 + 3.0]
                    cands = ([0.0 - max(below)] if below else []) + ([min(above) - s1] if above else [])
                    if cands:
                        gaps.append(min(cands, key=abs))
            seated_n = sum(1 for g in gaps if -PENETRATION_TOL_MM <= g <= CONTACT_TOL_MM)
            seated = True if f["kind"] == "insert" else seated_n >= 2
            row.update(axis_in_material_mm=round(in_material, 3), surrounded=f"{surrounded}/8",
                       bearing_gap_mm=round(min(gaps, key=abs), 3) if gaps else None,
                       on_hole_axis=in_material <= 0.2 and surrounded >= 5, seated=seated)
            row["passed"] = row["on_hole_axis"] and seated
            if not row["passed"]:
                why = []
                if in_material > 0.2:
                    why.append(f"axis runs {in_material:.1f} mm through solid material (not in a hole)")
                if surrounded < 5:
                    why.append(f"no hole wall around it ({surrounded}/8 probes hit material)")
                if not seated:
                    why.append("head/nut does not bear on a part surface" if gaps else "no bearing surface found")
                row["reason"] = "; ".join(why)
            if f.get("estimated_length"):
                row["note"] = "screw length not in the BOM; shortest catalogue length >= 2.5 d shown"
            out.append(row)
            it["hole_check"] = row
        return out

    def nut_exit_directions(self):
        """Explosion direction per nut: explicit, else the open side (screw direction first)."""
        parts = [i["obj"] for i in self.items if i["kind"] == "part"]
        bvh = [b for b in (_bvh([o]) for o in parts) if b is not None] or None
        screws = [i for i in self.items if i["kind"] == "fastener" and i["data"]["kind"] == "screw"]
        for it in self.items:
            f = it["data"]
            if it["kind"] != "fastener":
                continue
            a = Vector(f["axis"]).normalized()
            if f["kind"] != "nut":
                it["exit"] = -a
                continue
            if f.get("explode_dir"):
                it["exit"] = Vector(f["explode_dir"])
                continue
            p = Vector(f["position"])
            screw_dir = None
            for sc in screws:
                sp, sa = Vector(sc["data"]["position"]), Vector(sc["data"]["axis"]).normalized()
                rel = p - sp
                if abs(abs(sa.dot(a)) - 1) < 1e-3 and (rel - sa * rel.dot(sa)).length < 0.3:
                    screw_dir = sa
                    break
            order = [screw_dir, -screw_dir] if screw_dir is not None else [a, -a]
            chosen = order[0]
            for cand in order:
                start = p + a * (f["h"] if cand.dot(a) > 0 else 0.0)
                blocked = bvh is not None and any(
                    _overlap(_material_intervals(bvh, start + off, cand, 3 * f["h"], self.diag), 0.05, 3 * f["h"]) > 0.05
                    for off in _ring(a, 0.36 * f["af"], 4))
                if not blocked:
                    chosen = cand
                    break
            it["exit"] = chosen

    # ----------------------------------------------------------------- per-shot state
    def set_state(self, shot, explode_parts):
        s = self.s
        covers = {p["id"] for p in s["parts"] if p["cover"]} | {h["id"] for h in s["helpers"] if h["cover"]}
        gap_default = s["fastener_explode_gap"]
        focus_ids = set(shot.get("_focus_fasteners") or [])
        for it in self.items:
            if it["kind"] == "bed":
                continue
            d = it["data"]
            visible = True
            if shot["hide_covers"] and (it["id"] in covers or (it["kind"] == "fastener" and d.get("part") in covers)):
                visible = False
            if it["id"] in shot["hide"] or (it["kind"] == "fastener" and d.get("part") in shot["hide"]):
                visible = False
            if shot["show_only"] is not None and it["id"] not in shot["show_only"] and not (
                    it["kind"] == "fastener" and d.get("part") in shot["show_only"]):
                visible = False
            offset = Vector((0, 0, 0))
            if it["kind"] in ("part", "helper"):
                offset = Vector(explode_parts.get(it["id"], (0, 0, 0))) * shot["explode"]
            elif it["kind"] == "fastener":
                offset = Vector(explode_parts.get(d.get("part"), (0, 0, 0))) * shot["explode"]
                fe = shot["fastener_explode"]
                if fe and (not focus_ids or it["id"] in focus_ids):
                    if d["kind"] == "screw":
                        gap = gap_default or max(1.15 * d["length_mm"] + 0.5 * d["head_h"], 4 * d["d"])
                    elif d["kind"] == "nut":
                        gap = gap_default or max(4.0 * d["h"], 3.0 * d["d"])
                    else:
                        gap = gap_default or 1.5 * d["length_mm"]
                    offset += it["exit"] * gap * fe
            it["obj"].matrix_world = Matrix.Translation(offset) @ it["base"]
            it["obj"].hide_render = not visible
            it["visible"] = visible
        for it in self.items:
            if it["kind"] == "bed":
                it["obj"].hide_render = True
                it["visible"] = False
        bpy.context.view_layer.update()

    def explode_vectors(self):
        s = self.s
        given = {p["id"]: p["explode"] for p in s["parts"] if p["explode"] is not None}
        given.update({h["id"]: h["explode"] for h in s["helpers"] if h["explode"] is not None})
        if any(p["explode"] is not None for p in s["parts"]):
            return given
        bounds = {}
        for it in self.items:
            if it["kind"] == "part":
                b = _bounds([it["obj"]])
                bounds[it["id"]] = (b[0].tolist(), b[1].tolist())
        auto = rs.auto_explode(bounds)
        auto.update(given)
        return auto

    # ----------------------------------------------------------------- print beds
    def build_print_beds(self):
        s = self.s
        printable = [i for i in self.items if i["kind"] == "part" and i["data"]["printable"]]
        if not printable:
            return []
        coll = bpy.data.collections.new("print_beds")
        bpy.context.scene.collection.children.link(coll)
        copies = []
        for it in printable:
            o = it["obj"].copy()
            coll.objects.link(o)
            rot = Euler([math.radians(a) for a in it["data"]["print_rotation"]]).to_matrix().to_4x4()
            o.matrix_world = rot @ it["base"]
            bpy.context.view_layer.update()
            b = _bounds([o])
            copies.append((it, o, b))
        fp = [(b[1][0] - b[0][0], b[1][1] - b[0][1]) for _, _, b in copies]
        if s.get("print_bed"):
            bed = (float(s["print_bed"][0]), float(s["print_bed"][1]))
        else:
            side = max(max(w, d) for w, d in fp) + 20.0
            side = max(120.0, math.ceil(side / 10.0) * 10.0)
            bed = (side, side)
        n = len(copies)
        cols = math.ceil(math.sqrt(n))
        pitch_x, pitch_y = bed[0] * 1.15, bed[1] * 1.15 + 0.12 * bed[1]
        bed_mat, grid_mat = self.mats.get("plastic-matte", BED_RGB), self.mats.get("plastic-matte", GRID_RGB)
        text_mat = self.mats.get("plastic-matte", TEXT_RGB)
        made = []
        rows = math.ceil(n / cols)
        for k, (it, o, b) in enumerate(copies):
            cx = (k % cols - (cols - 1) / 2.0) * pitch_x
            cy = ((rows - 1) / 2.0 - k // cols) * pitch_y
            centre = (b[0] + b[1]) / 2.0
            o.matrix_world = Matrix.Translation((cx - centre[0], cy - centre[1], 0.05 - b[0][2])) @ o.matrix_world
            plate = _link(bpy.data.objects.new(f"bed_{it['id']}", _box_mesh((bed[0], bed[1], 3.0), "bed", (cx, cy, -1.5))), coll)
            plate.data.materials.append(bed_mat)
            bm = bmesh.new()
            step = 10.0
            for axis in (0, 1):
                span = bed[axis]
                count = int(span // step)
                for j in range(-count // 2, count // 2 + 1):
                    pos = j * step
                    if abs(pos) > span / 2 - 0.5:
                        continue
                    size = (0.35, bed[1], 0.04) if axis == 0 else (bed[0], 0.35, 0.04)
                    ctr = (cx + pos, cy, 0.02) if axis == 0 else (cx, cy + pos, 0.02)
                    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(ctr) @ Matrix.Diagonal((*size, 1.0)))
            grid = _link(bpy.data.objects.new(f"grid_{it['id']}", _mesh_from_bm(bm, "grid")), coll)
            grid.data.materials.append(grid_mat)
            cu = bpy.data.curves.new(f"label_{it['id']}", "FONT")
            cu.body, cu.size, cu.align_x, cu.align_y = str(it["data"]["label"]), 0.075 * bed[0], "CENTER", "TOP"
            cu.materials.append(text_mat)
            txt = _link(bpy.data.objects.new(f"label_{it['id']}", cu), coll)
            txt.location = (cx, cy - bed[1] / 2 - 0.04 * bed[1], -2.95)
            for obj in (o, plate, grid, txt):
                made.append({"id": obj.name, "kind": "bed", "obj": obj, "base": obj.matrix_world.copy(), "data": {}})
        self.items.extend(made)
        return made

    # ----------------------------------------------------------------- labels
    def build_labels(self):
        mat = self.mats.get("plastic-matte", TEXT_RGB)
        self.labels = []
        for k, lab in enumerate(self.s["labels"]):
            cu = bpy.data.curves.new(f"text{k}", "FONT")
            cu.body, cu.size, cu.align_x, cu.align_y = lab["text"], lab["size"], "CENTER", "CENTER"
            cu.materials.append(mat)
            o = _link(bpy.data.objects.new(f"text{k}", cu))
            o.location = lab["position"]
            self.labels.append((o, lab))


# ============================================================================ look
def _setup_world_and_lights(floor, look):
    sc = bpy.context.scene
    wd = bpy.data.worlds.get("studio") or bpy.data.worlds.new("studio")
    sc.world = wd
    wd.use_nodes = True
    nt = wd.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (*look["world_color"], 1.0)
    bg.inputs["Strength"].default_value = look["world_strength"]
    if floor:
        nt.links.new(bg.outputs[0], out.inputs["Surface"])
    else:
        lp, mix = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMixShader")
        white = nt.nodes.new("ShaderNodeBackground")
        white.inputs["Color"].default_value = (*look["backdrop_rgb_linear"], 1.0)
        white.inputs["Strength"].default_value = look["backdrop_strength"]
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
        nt.links.new(bg.outputs[0], mix.inputs[1])
        nt.links.new(white.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])


def _set_suns(azimuth, look):
    for o in [o for o in bpy.data.objects if o.name.startswith("sun_")]:
        bpy.data.objects.remove(o)
    turn = azimuth - look["reference_azimuth"]
    for k, (rot, strength, angle) in enumerate(look["suns"]):
        ld = bpy.data.lights.new(f"sun_{k}", "SUN")
        ld.energy, ld.angle = strength, math.radians(angle)
        o = _link(bpy.data.objects.new(f"sun_{k}", ld))
        o.rotation_euler = Euler((math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2] + turn)), "XYZ")


def _render_settings(width, height, samples, device, look, exposure=None, stamp_note=None):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = look["denoise"]
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = width, height, 100
    sc.view_settings.view_transform = look["view_transform"]
    sc.view_settings.look = "None"
    sc.view_settings.exposure = look["exposure"] if exposure is None else exposure
    sc.view_settings.gamma = 1.0
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.cycles.device = device
    sc.render.use_stamp = bool(stamp_note)
    if stamp_note:
        for prop in sc.render.bl_rna.properties:
            if prop.identifier.startswith("use_stamp_"):
                setattr(sc.render, prop.identifier, False)
        sc.render.use_stamp_note = True
        sc.render.stamp_note_text = stamp_note
        sc.render.stamp_font_size = max(12, width // 45)


def _select_device(mode):
    if mode == "cpu":
        return "CPU", "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                prefs.compute_device_type = backend
            except TypeError:
                continue
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type != "CPU"]
            if gpus:
                for d in prefs.devices:
                    d.use = d.type != "CPU"
                return "GPU", f"{backend}: " + ", ".join(d.name for d in gpus)
    except (KeyError, AttributeError, RuntimeError):
        pass
    if mode == "gpu":
        raise SystemExit("--device gpu: no Cycles GPU device found")
    return "CPU", "CPU (no GPU device found)"


# ============================================================================ camera
def _direction(az, el):
    a, e = math.radians(az), math.radians(el)
    return Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)))


def _frame_points(points, shot, width):
    """Place the camera for the shot; returns (camera, aspect, crop info)."""
    sc = bpy.context.scene
    cam = sc.camera
    d = _direction(shot["azimuth"], shot["elevation"])
    rot = d.to_track_quat("Z", "Y")
    cam.rotation_euler = rot.to_euler()
    cam.data.lens = shot["lens"]
    R = np.array(rot.to_matrix())
    local = points @ R          # columns: camera x, y, z
    ext = local.max(axis=0) - local.min(axis=0)
    aspect = shot.get("aspect") or min(rs.ASPECT_RANGE[1], max(rs.ASPECT_RANGE[0], ext[1] / max(ext[0], 1e-6)))
    height = int(round(width * aspect / 2.0)) * 2
    sc.render.resolution_x, sc.render.resolution_y = width, height
    bpy.context.view_layer.update()
    loc, _ = cam.camera_fit_coords(bpy.context.evaluated_depsgraph_get(), points.reshape(-1).tolist())
    centre = (points.min(axis=0) + points.max(axis=0)) / 2.0
    loc = Vector(loc)
    cam.location = loc + d * ((loc - Vector(centre)).dot(d) * (shot["margin"] - 1.0))
    bpy.context.view_layer.update()
    return height


def _project(points):
    """Normalised image coordinates (u, v in 0..1, bottom-left origin) and depth of world points."""
    sc = bpy.context.scene
    cam = sc.camera
    m = np.array(cam.matrix_world.inverted())
    pc = points @ m[:3, :3].T + m[:3, 3]
    frame = cam.data.view_frame(scene=sc)
    fx = max(abs(v.x) for v in frame) / abs(frame[0].z)
    fy = max(abs(v.y) for v in frame) / abs(frame[0].z)
    z = -pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = 0.5 + 0.5 * (pc[:, 0] / z) / fx
        v = 0.5 + 0.5 * (pc[:, 1] / z) / fy
    return u, v, z


def _crop_check(points):
    u, v, z = _project(points)
    if not len(u):
        return {"cropped": False, "min_margin": None}
    behind = int((z <= 0).sum())
    margin = float(min(u.min(), v.min(), 1 - u.max(), 1 - v.max()))
    return {"cropped": behind > 0 or margin < 0.0, "min_margin": round(margin, 4), "points": int(len(u)),
            "points_outside": int(((u < 0) | (u > 1) | (v < 0) | (v > 1)).sum()) + behind}


# ============================================================================ images
def _load_pixels(path):
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[::-1, :, :3]          # top-down RGB


def _camera_ray(u, v):
    """World origin and direction of the camera ray through normalised image point (u, v)."""
    sc = bpy.context.scene
    cam = sc.camera
    frame = cam.data.view_frame(scene=sc)
    fx = max(abs(c.x) for c in frame) / abs(frame[0].z)
    fy = max(abs(c.y) for c in frame) / abs(frame[0].z)
    local = Vector(((2 * u - 1) * fx, (2 * v - 1) * fy, -1.0))
    return cam.matrix_world.translation.copy(), (cam.matrix_world.to_3x3() @ local).normalized()


def background_samples(bvhs, n_side=40):
    """Border sample points (u, v) whose camera ray misses every visible object (floor/background only)."""
    pts = []
    edge = np.linspace(0.005, 0.995, n_side)
    for t in edge:
        for u, v in ((t, 0.01), (t, 0.99), (0.01, t), (0.99, t)):
            o, d = _camera_ray(u, v)
            if not any(b.ray_cast(o, d, 1e7)[0] is not None for b in bvhs):
                pts.append((u, v))
    return pts


def visible_fraction(points, bvhs, limit=300):
    """Share of ``points`` (on visible surfaces) not hidden behind other geometry from the camera."""
    cam = bpy.context.scene.camera.matrix_world.translation
    if not len(points):
        return 0.0
    if len(points) > limit:
        points = points[np.linspace(0, len(points) - 1, limit).astype(int)]
    seen = 0
    for p in points:
        p = Vector(p)
        d = p - cam
        dist = d.length
        d.normalize()
        if not any((h := b.ray_cast(cam, d, dist - 0.3))[0] is not None for b in bvhs):
            seen += 1
    return seen / len(points)


def image_checks(path, background=None):
    """Clipping, brightness, and colour cast of the background (pixels where no object is in view)."""
    px = _load_pixels(path)
    h, w, _ = px.shape
    clipped = float((px.max(axis=2) >= 0.998).mean())
    lum = float((0.2126 * px[..., 0] + 0.7152 * px[..., 1] + 0.0722 * px[..., 2]).mean())
    out = {"clipped_fraction": round(clipped, 5), "overexposed": clipped > 0.005,
           "mean_luminance": round(lum, 3), "too_dark": lum < 0.25}
    if background is None:
        b = max(2, int(0.03 * min(h, w)))
        sample = np.concatenate([px[:b].reshape(-1, 3), px[-b:].reshape(-1, 3),
                                 px[:, :b].reshape(-1, 3), px[:, -b:].reshape(-1, 3)])
    else:
        idx = [(min(h - 1, int((1 - v) * h)), min(w - 1, int(u * w))) for u, v in background]
        sample = np.array([px[y, x] for y, x in idx]).reshape(-1, 3)
    if len(sample) < 20:
        out.update(background_pixels=int(len(sample)), colour_cast=None, has_cast=False,
                   cast_note="too little background in frame to judge a colour cast")
        return out
    mean = sample.mean(axis=0)
    cast = float(max(abs(mean[0] - mean[1]), abs(mean[1] - mean[2]), abs(mean[0] - mean[2])))
    out.update(background_pixels=int(len(sample)), background_rgb=[round(float(c), 3) for c in mean],
               colour_cast=round(cast, 3), has_cast=cast > 0.05)
    return out


def contact_sheet(paths, out_path, tile_w=700, cols=3):
    tiles = []
    for p in paths:
        px = _load_pixels(p)
        h, w, _ = px.shape
        th = int(round(h * tile_w / w))
        yi = np.clip((np.arange(th) * h / th).astype(int), 0, h - 1)
        xi = np.clip((np.arange(tile_w) * w / tile_w).astype(int), 0, w - 1)
        tiles.append(px[yi][:, xi])
    rows = math.ceil(len(tiles) / cols)
    pad = 8
    row_h = [max(t.shape[0] for t in tiles[r * cols:(r + 1) * cols]) for r in range(rows)]
    W = cols * tile_w + (cols + 1) * pad
    H = sum(row_h) + (rows + 1) * pad
    canvas = np.ones((H, W, 3), dtype=np.float32)
    y = pad
    for r in range(rows):
        for c, t in enumerate(tiles[r * cols:(r + 1) * cols]):
            x = pad + c * (tile_w + pad)
            canvas[y:y + t.shape[0], x:x + t.shape[1]] = t
        y += row_h[r] + pad
    img = bpy.data.images.new("contact_sheet", W, H, alpha=False)
    rgba = np.concatenate([canvas[::-1], np.ones((H, W, 1), dtype=np.float32)], axis=2)
    img.pixels.foreach_set(rgba.reshape(-1))
    img.filepath_raw = str(out_path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return str(out_path)


# ============================================================================ main entry
def _focus_points(studio, shot):
    """World points the camera must frame for a detail shot (None = everything visible)."""
    focus = shot.get("focus")
    fasteners = [i for i in studio.items if i["kind"] == "fastener"]
    if shot["preset"] == "detail" and not focus:
        nuts = [i for i in fasteners if i["data"]["kind"] == "nut"]
        focus = {"fastener": (nuts or fasteners or [None])[0]["data"]["index"]} if (nuts or fasteners) else None
    if not focus:
        return None, []
    if "box" in focus:
        lo, hi = focus["box"]
        pts = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], float)
        return pts, []
    if "fastener" in focus:
        target = next((i for i in fasteners if i["data"]["index"] == int(focus["fastener"])), None)
        if target is None:
            raise ValueError(f"focus fastener {focus['fastener']} does not exist")
        return "fastener", [target["id"]]
    if "part" in focus:
        target = next((i for i in studio.items if i["id"] == focus["part"]), None)
        if target is None:
            raise ValueError(f"focus part {focus['part']!r} does not exist")
        return "part", [target["id"]]
    raise ValueError(f"focus must have 'fastener', 'part' or 'box': {focus}")


def run(args):
    t_start = time.time()
    scene = rs.load_scene(args.scene)
    look = scene["look"]
    out_root = Path(args.output_dir).resolve()
    quality = args.quality
    preset = rs.QUALITY[quality]
    width = args.width or preset["width"]
    samples = args.samples or preset["samples"]
    out_dir = out_root / quality
    out_dir.mkdir(parents=True, exist_ok=True)

    wanted = [s.strip() for s in args.shots.split(",")] if args.shots else None
    shots = [s for s in scene["shots"] if wanted is None or s["name"] in wanted]
    if wanted and len(shots) != len(wanted):
        raise SystemExit(f"unknown shot(s): {sorted(set(wanted) - {s['name'] for s in shots})}")

    if quality == "final" and not args.skip_draft_check and not args.checks_only:
        draft = out_root / "draft" / "render_report.json"
        ok = False
        if draft.is_file():
            rep = json.loads(draft.read_text(encoding="utf-8"))
            drafted = {r["name"] for r in rep.get("shots", []) if r.get("file") and not r.get("problems")}
            ok = (rep.get("scene_hash") == scene["hash"] and rep.get("verdict") == "pass"
                  and {s["name"] for s in shots} <= drafted)
        if not ok:
            raise SystemExit("final render refused: no passing draft report for this exact scene in "
                             f"{draft.parent}. Render the draft, look at contact_sheet.png, fix the scene, then "
                             "render final (or pass --skip-draft-check). Every final shot needs a rendered, passing draft.")

    studio = Studio(scene)
    studio.build()
    hole_rows = studio.fastener_checks()
    studio.nut_exit_directions()
    explode = studio.explode_vectors()
    counts = rs.count_check(scene)
    studio.build_labels()
    beds = studio.build_print_beds() if any(s["preset"] == "print-beds" for s in shots) else []
    device, device_note = ("CPU", "not rendered") if args.checks_only else _select_device(args.device)

    cam_data = bpy.data.cameras.new("camera")
    cam_data.clip_start, cam_data.clip_end = 1.0, 1e6
    cam = _link(bpy.data.objects.new("camera", cam_data))
    bpy.context.scene.camera = cam
    floor_mat = bpy.data.materials.new("floor")
    floor_mat.use_nodes = True
    fb = floor_mat.node_tree.nodes["Principled BSDF"]
    look = scene["look"]
    fb.inputs["Base Color"].default_value = (*rs.srgb_to_linear(look["floor_rgb"]), 1.0)
    fb.inputs["Roughness"].default_value = look["floor_roughness"]

    shot_rows, images = [], []
    for shot in shots:
        row = {"name": shot["name"], "preset": shot["preset"], "azimuth": shot["azimuth"],
               "elevation": shot["elevation"], "lens": shot["lens"], "margin": shot["margin"]}
        focus_kind, focus_ids = _focus_points(studio, shot)
        if isinstance(focus_kind, str) and focus_kind == "fastener":
            shot = {**shot, "_focus_fasteners": focus_ids}
        studio.set_state(shot, explode)
        if shot["preset"] == "print-beds":
            for it in studio.items:
                it["obj"].hide_render = it["kind"] != "bed"
                it["visible"] = it["kind"] == "bed"
            for o, _ in studio.labels:
                o.hide_render = True
        else:
            for o, lab in studio.labels:
                o.hide_render = shot["name"] not in lab["shots"] and shot["preset"] not in lab["shots"]
        visible = [i for i in studio.items if i.get("visible")]
        vis_objs = [i["obj"] for i in visible] + [o for o, _ in studio.labels if not o.hide_render]
        bpy.context.view_layer.update()

        # checks on the shot state
        assembled = shot["explode"] == 0 and shot["preset"] != "print-beds"
        solids = [i for i in visible if i["kind"] in ("part", "helper")]
        pen = []
        for k, a in enumerate(solids):
            for b in solids[k + 1:]:
                n, depth = _penetration(_samples([a["obj"]], 2500), _bvh([b["obj"]]), box=_bounds([b["obj"]]))
                n2, depth2 = _penetration(_samples([b["obj"]], 2500), _bvh([a["obj"]]), box=_bounds([a["obj"]]))
                if n + n2 >= 3:
                    pen.append({"a": a["id"], "b": b["id"], "points": n + n2, "max_depth_mm": round(max(depth, depth2), 3)})
        fast_vis = [i for i in visible if i["kind"] == "fastener"]
        if fast_vis and solids and shot["fastener_explode"] == 0 and shot["explode"] == 0:
            sbvh = [(i["id"], _bvh([i["obj"]]), _bounds([i["obj"]])) for i in solids]
            for fi in fast_vis:
                pts = _samples([fi["obj"]], 1500)
                for sid, bv, box in sbvh:
                    n, depth = _penetration(pts, bv, box=box)
                    if n >= 3:
                        pen.append({"a": fi["id"], "b": sid, "points": n, "max_depth_mm": round(depth, 3)})
        row["interpenetrations"] = pen

        floor_z = None
        if shot["floor"]:
            b = _bounds([o for o in vis_objs if o.type == "MESH"])
            floor_z = float(b[0][2]) - 0.02 if b is not None else 0.0
        floating = []
        if assembled:
            for it in solids:
                rest = [o["obj"] for o in visible if o is not it and o["kind"] in ("part", "helper", "fastener")]
                pts = _samples([it["obj"]], 2000)
                d_other = _min_distance(pts, _bvh(rest)) if rest else math.inf
                d_floor = float(pts[:, 2].min() - floor_z) if floor_z is not None and len(pts) else math.inf
                if min(d_other, d_floor) > CONTACT_TOL_MM:
                    floating.append({"id": it["id"], "gap_mm": round(min(d_other, d_floor), 3)})
        row["floating"] = floating

        for o in [o for o in bpy.data.objects if o.name == "floor"]:
            bpy.data.objects.remove(o)
        if floor_z is not None:
            bm = bmesh.new()
            bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30.0 * max(studio.diag, 50.0))
            fl = _link(bpy.data.objects.new("floor", _mesh_from_bm(bm, "floor")))
            fl.data.materials.append(floor_mat)
            fl.location = (0, 0, floor_z)
        _setup_world_and_lights(floor_z is not None, look)
        _set_suns(shot["azimuth"], look)

        # camera
        if isinstance(focus_kind, str):
            fobjs = [i["obj"] for i in studio.items if i["id"] in focus_ids]
            b = _bounds(fobjs)
            pad = max(12.0, 1.2 * float(np.max(b[1] - b[0])))      # keep the surrounding hole/part in frame
            lo, hi = b[0] - pad, b[1] + pad
            frame_pts = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            crop_pts = _samples(fobjs, 20000)
        elif focus_kind is not None:
            frame_pts = crop_pts = focus_kind
        else:
            frame_pts = _samples([o for o in vis_objs if o.type == "MESH"], 200000)
            label_pts = []
            for o in vis_objs:
                if o.type == "FONT":
                    label_pts.extend([list(o.matrix_world @ Vector(c)) for c in o.bound_box])
            if label_pts:
                frame_pts = np.vstack([frame_pts, np.array(label_pts)])
            crop_pts = frame_pts
        for o, _ in studio.labels:
            if not o.hide_render:
                o.rotation_euler = _direction(shot["azimuth"], shot["elevation"]).to_track_quat("Z", "Y").to_euler()
        height = _frame_points(np.asarray(frame_pts, float), shot, width)
        crop = _crop_check(np.asarray(crop_pts, float))
        vis_bvhs = [b for b in (_bvh([o]) for o in vis_objs if o.type == "MESH") if b is not None]
        if isinstance(focus_kind, str):
            row["focus"] = {"ids": focus_ids, "visible_fraction": round(visible_fraction(
                _samples([i["obj"] for i in studio.items if i["id"] in focus_ids], 2000), vis_bvhs), 3)}
        row.update(resolution=[width, height], crop=crop, floor_z=None if floor_z is None else round(floor_z, 3),
                   visible=[i["id"] for i in visible if i["kind"] in ("part", "helper")],
                   fasteners_visible=len(fast_vis))
        if not args.checks_only:
            _render_settings(width, height, samples, device, look, shot.get("exposure"),
                             stamp_note=shot["name"] if quality == "draft" else None)
            path = out_dir / f"{scene['name']}_{shot['name']}.png"
            bpy.context.scene.render.filepath = str(path)
            t0 = time.time()
            bpy.ops.render.render(write_still=True)
            row.update(file=str(path), render_seconds=round(time.time() - t0, 1),
                       image=image_checks(path, background_samples(vis_bvhs)))
            images.append(path)
        problems = []
        if crop["cropped"]:
            problems.append("cropped")
        if pen:
            problems.append("interpenetration")
        if floating:
            problems.append("floating parts")
        if row.get("focus") and row["focus"]["visible_fraction"] < 0.25:
            problems.append("focus hidden")
        if row.get("image", {}).get("overexposed"):
            problems.append("overexposed")
        if row.get("image", {}).get("has_cast"):
            problems.append("colour cast")
        row["problems"] = problems
        shot_rows.append(row)
        print(f"[{shot['name']}] {width}x{height} " + ("ok" if not problems else "; ".join(problems)), flush=True)

    sheet = contact_sheet(images, out_dir / "contact_sheet.png") if images and quality == "draft" else None
    estimated = [{"id": p["id"], "kind": "part", "note": p["note"]} for p in scene["parts"] if p["estimated"]]
    estimated += [{"id": h["id"], "kind": "helper", "note": h["note"]} for h in scene["helpers"] if h["estimated"]]
    estimated += [{"id": f["id"], "kind": "fastener", "note": "screw length estimated (open in BOM)"}
                  for f in scene["fasteners"] if f.get("estimated_length")]
    hole_fail = [r for r in hole_rows if not r.get("passed")]
    shot_fail = [r for r in shot_rows if r["problems"]]
    count_ok = counts["match"] or not counts["has_bom"] and not scene["fasteners"]
    verdict = "pass" if not hole_fail and not shot_fail and count_ok else "fail"
    report = {
        "schema": "engineer-anything/render-report@1",
        "scene": scene["path"], "scene_name": scene["name"], "scene_hash": scene["hash"], "quality": quality,
        "width": width, "samples": samples, "device": device_note, "checks_only": bool(args.checks_only),
        "look": {k: v for k, v in look.items() if k != "suns"} | {"suns": [list(s) for s in look["suns"]]},
        "verdict": verdict,
        "fastener_counts": counts,
        "fastener_hole_checks": hole_rows,
        "shots": shot_rows,
        "contact_sheet": sheet,
        "estimated_bodies": estimated,
        "warnings": scene["warnings"],
        "disclaimer": DISCLAIMER,
        "manual_review": [
            "Open contact_sheet.png (draft) or each image (final) and look at it.",
            "Overexposed highlights? Colour cast? Anything cut off at the frame?",
            "Parts floating or interpenetrating? Every screw and nut next to the right hole?",
            "Screw and nut count equal to the BOM? Estimated bodies named in the hand-over text?",
        ],
        "elapsed_seconds": round(time.time() - t_start, 1),
    }
    (out_dir / "render_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {"verdict": verdict, "report": str(out_dir / "render_report.json"), "contact_sheet": sheet,
               "images": [str(p) for p in images],
               "fasteners": {k: v for k, v in counts["totals"].items()},
               "fastener_hole_failures": [f"{r['id']}: {r.get('reason')}" for r in hole_fail],
               "shot_problems": {r["name"]: r["problems"] for r in shot_fail},
               "estimated_bodies": [e["id"] for e in estimated], "warnings": scene["warnings"]}
    print(json.dumps(summary, indent=2))
    return 0 if verdict == "pass" else 2

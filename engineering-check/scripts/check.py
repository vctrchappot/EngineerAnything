"""Measure delivered CAD files against requirements. Every subcommand prints JSON.

  info       FILE [--bed 180x180x180]          solids, validity, volume, bbox; STL: watertight, on bed, fits
  holes      FILE [--min-d D] [--max-d D]       cylindrical holes and bosses: true axis, diameter, depth
  align      A B [--tol 0.1]                    hole axes of A matched to parallel hole axes of B, offsets
  clearance  PART... --against REF [--min M]    min distance and interference volume per solid pair
  wall       FILE [--min 2] [--samples 4000]    local wall thickness by inward ray casting
  diff       A B [--register]                   symmetric-difference volume relative to B
  fem        STEP --E --nu --fix EXPR --load EXPR --force FX,FY,FZ [--layer-normal NX,NY,NZ] [--mesh S]

Run with a Python that has build123d, trimesh, gmsh and scipy.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np


# --------------------------------------------------------------------------- output


def emit(out):
    """Compact JSON: one top-level key per line, one list item per line."""
    lines = []
    for k, v in out.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            body = ",\n  ".join(json.dumps(i, ensure_ascii=False) for i in v)
            lines.append(f' "{k}": [\n  {body}\n ]')
        else:
            lines.append(f' "{k}": {json.dumps(v, ensure_ascii=False)}')
    print("{\n" + ",\n".join(lines) + "\n}")


# --------------------------------------------------------------------------- loading


def load_shape(path):
    from build123d import import_step, import_stl

    p = str(path)
    if p.lower().endswith((".step", ".stp")):
        return import_step(p)
    if p.lower().endswith(".stl"):
        return import_stl(p)
    raise SystemExit(f"unsupported file type: {p}")


def load_mesh(path):
    import trimesh

    p = str(path)
    if p.lower().endswith(".stl"):
        return trimesh.load_mesh(p, force="mesh")
    from build123d import export_stl

    shape = load_shape(p)
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "m.stl"
        export_stl(shape, str(out), tolerance=0.01, angular_tolerance=0.1)
        return trimesh.load_mesh(str(out), force="mesh")


def solids_of(shape):
    try:
        return list(shape.solids())
    except Exception:  # noqa: BLE001
        return []


def r3(v):
    return [round(float(c), 3) for c in v]


def bbox(shape):
    bb = shape.bounding_box()
    return r3((bb.min.X, bb.min.Y, bb.min.Z)), r3((bb.max.X, bb.max.Y, bb.max.Z))


# --------------------------------------------------------------------------- info


def cmd_info(a):
    out = {"file": a.file}
    if a.file.lower().endswith(".stl"):
        m = load_mesh(a.file)
        ext = (m.bounds[1] - m.bounds[0]).tolist()
        out.update(watertight=bool(m.is_watertight), bodies=len(m.split(only_watertight=False)),
                   volume_mm3=round(float(abs(m.volume)), 2) if m.is_watertight else None,
                   bbox=[r3(m.bounds[0]), r3(m.bounds[1])], extent_mm=r3(ext),
                   on_bed=bool(abs(float(m.bounds[0][2])) < 0.05))
    else:
        s = load_shape(a.file)
        sol = solids_of(s)
        lo, hi = bbox(s)
        out.update(solids=len(sol), valid=bool(s.is_valid), volume_mm3=round(float(s.volume), 2), bbox=[lo, hi],
                   extent_mm=r3(np.array(hi) - np.array(lo)))
    if a.bed:
        bed = sorted(float(v) for v in a.bed.lower().split("x"))
        out["fits_bed"] = all(e <= b for e, b in zip(sorted(out["extent_mm"]), bed))
    emit(out)


# --------------------------------------------------------------------------- holes


def cylinders(shape):
    """Cylindrical faces with their true axis (not Face.center(), which lies on the surface)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder

    found = []
    for f in shape.faces():
        ad = BRepAdaptor_Surface(f.wrapped)
        if ad.GetType() != GeomAbs_Cylinder:
            continue
        cyl = ad.Cylinder()
        ax = cyl.Axis()
        o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
        d = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
        d = d / np.linalg.norm(d)
        # canonical direction: first non-zero component positive
        k = int(np.argmax(np.abs(d) > 1e-9))
        if d[k] < 0:
            d = -d
        pts = np.array([[v.X, v.Y, v.Z] for v in f.vertices()] or [[*o]])
        # sample the face too, vertices alone miss seamless faces
        try:
            for u in (0.0, 0.5, 1.0):
                for w in (0.0, 0.5, 1.0):
                    p = f.position_at(u, w)
                    pts = np.vstack([pts, [p.X, p.Y, p.Z]])
        except Exception:  # noqa: BLE001
            pass
        t = (pts - o) @ d
        # hole or boss: outward face normal points toward the axis for a hole
        c = f.position_at(0.5, 0.5)
        n = f.normal_at(c)
        pc = np.array([c.X, c.Y, c.Z])
        radial = (pc - o) - ((pc - o) @ d) * d
        is_hole = float(np.dot([n.X, n.Y, n.Z], radial)) < 0
        found.append(dict(o=o, d=d, r=float(cyl.Radius()), t0=float(t.min()), t1=float(t.max()), hole=is_hole))
    # merge faces of one cylinder (split seams, interrupted bores share axis and radius)
    groups = []
    for c in found:
        for g in groups:
            if (abs(g["r"] - c["r"]) < 1e-3 and g["hole"] == c["hole"] and abs(abs(g["d"] @ c["d"]) - 1) < 1e-6
                    and _line_dist(g["o"], g["d"], c["o"]) < 1e-3):
                tt = (np.array([c["o"] + c["d"] * c["t0"], c["o"] + c["d"] * c["t1"]]) - g["o"]) @ g["d"]
                g["t0"], g["t1"] = min(g["t0"], tt.min()), max(g["t1"], tt.max())
                break
        else:
            groups.append(dict(c))
    res = []
    for g in groups:
        start, end = g["o"] + g["d"] * g["t0"], g["o"] + g["d"] * g["t1"]
        res.append(dict(kind="hole" if g["hole"] else "boss", diameter=round(2 * g["r"], 3), axis=r3(g["d"]),
                        start=r3(start), end=r3(end), length=round(g["t1"] - g["t0"], 3)))
    res.sort(key=lambda h: (h["kind"], h["diameter"], h["start"]))
    return res


def _line_dist(o, d, p):
    v = p - o
    return float(np.linalg.norm(v - (v @ d) * d))


def cmd_holes(a):
    hs = [h for h in cylinders(load_shape(a.file)) if (a.min_d is None or h["diameter"] >= a.min_d)
          and (a.max_d is None or h["diameter"] <= a.max_d) and (a.all or h["kind"] == "hole")]
    emit({"file": a.file, "count": len(hs), "cylinders": hs})


def cmd_align(a):
    A = [h for h in cylinders(load_shape(a.a)) if h["kind"] == "hole"]
    B = [h for h in cylinders(load_shape(a.b)) if h["kind"] == "hole"]
    rows, worst = [], 0.0
    for h in A:
        d = np.array(h["axis"])
        par = [g for g in B if abs(abs(d @ np.array(g["axis"])) - 1) < 1e-3]
        if not par:
            rows.append(dict(a=h, match=None))
            continue
        best = min(par, key=lambda g: _line_dist(np.array(h["start"]), d, np.array(g["start"])))
        off = _line_dist(np.array(h["start"]), d, np.array(best["start"]))
        rows.append(dict(a_start=h["start"], a_diameter=h["diameter"], b_start=best["start"],
                         b_diameter=best["diameter"], axis_offset=round(off, 3), ok=off <= a.tol))
    offs = [r["axis_offset"] for r in rows if "axis_offset" in r]
    worst = max(offs, default=None)
    emit({"tol": a.tol, "pairs": rows, "max_axis_offset": worst,
                      "all_ok": bool(rows) and all(r.get("ok") for r in rows)})


# --------------------------------------------------------------------------- clearance


def cmd_clearance(a):
    ref = solids_of(load_shape(a.against))
    rows = []
    for pf in a.parts:
        for pi, ps in enumerate(solids_of(load_shape(pf))):
            for ri, rs in enumerate(ref):
                try:
                    iv = ps.intersect(rs)
                    vol = float(iv.volume) if iv else 0.0
                except Exception:  # noqa: BLE001
                    vol = None
                try:
                    dist = float(ps.distance_to(rs))
                except Exception:  # noqa: BLE001
                    dist = None
                rows.append(dict(part=f"{Path(pf).name}#{pi}", ref=f"#{ri}", ref_bbox=bbox(rs),
                                 interference_mm3=None if vol is None else round(vol, 3),
                                 distance_mm=None if dist is None else round(dist, 3)))
    rows.sort(key=lambda r: (r["distance_mm"] is None, r["distance_mm"] or 0))
    out = dict(pairs=rows, min_distance_mm=min((r["distance_mm"] for r in rows if r["distance_mm"] is not None),
                                               default=None),
               any_interference=any((r["interference_mm3"] or 0) >= 0.01 for r in rows))
    if a.min is not None:
        out["below_min"] = [r for r in rows if r["distance_mm"] is not None and r["distance_mm"] < a.min - 1e-3]
    emit(out)


# --------------------------------------------------------------------------- wall


def cmd_wall(a):
    import trimesh

    m = load_mesh(a.file)
    pts, fi = trimesh.sample.sample_surface_even(m, a.samples, seed=1)
    n = m.face_normals[fi]
    origins = pts - n * 1e-3
    loc, idx_ray, _ = m.ray.intersects_location(origins, -n, multiple_hits=False)
    th = np.full(len(pts), np.nan)
    th[idx_ray] = np.linalg.norm(loc - origins[idx_ray], axis=1)
    ok = ~np.isnan(th) & (th > 0.02)  # ignore sliver hits on the own facet
    t = th[ok]
    order = np.argsort(t)
    thin = [dict(at=r3(pts[ok][i]), thickness=round(float(t[i]), 3)) for i in order[:8]]
    out = dict(samples=int(ok.sum()), min=round(float(t.min()), 3), p1=round(float(np.percentile(t, 1)), 3),
               p5=round(float(np.percentile(t, 5)), 3), median=round(float(np.median(t)), 3), thinnest=thin)
    if a.min is not None:
        out["share_below_min"] = round(float((t < a.min - 0.01).mean()), 4)  # 0.01: tessellation
    out["note"] = "Values near edges and fillets can read thin; check the 'thinnest' locations before acting."
    emit(out)


# --------------------------------------------------------------------------- diff


def cmd_diff(a):
    both_step = all(p.lower().endswith((".step", ".stp")) for p in (a.a, a.b))
    if both_step and not a.register:
        A, B = load_shape(a.a), load_shape(a.b)
        sd = float((A - B).volume) + float((B - A).volume)
        emit(dict(method="brep", vol_a=round(float(A.volume), 2), vol_b=round(float(B.volume), 2),
                              sym_diff_mm3=round(sd, 2), sym_diff_rel=round(sd / float(B.volume), 4)))
        return
    import trimesh

    A, B = load_mesh(a.a), load_mesh(a.b)
    T = np.eye(4)
    if a.register:
        T = register(A, B)
        A = A.copy()
        A.apply_transform(T)
    lo = np.minimum(A.bounds[0], B.bounds[0])
    hi = np.maximum(A.bounds[1], B.bounds[1])
    rng = np.random.default_rng(1)
    pts = lo + rng.random((a.points, 3)) * (hi - lo)
    ia, ib = A.contains(pts), B.contains(pts)
    box = float(np.prod(hi - lo))
    sd = float((ia ^ ib).mean()) * box
    vb = float(abs(B.volume))
    dev = np.abs(trimesh.proximity.signed_distance(B, trimesh.sample.sample_surface(A, 2000, seed=1)[0]))
    emit(dict(method="monte-carlo", points=a.points, registered=bool(a.register),
              transform=np.round(T, 4).tolist(), sym_diff_mm3=round(sd, 1), sym_diff_rel=round(sd / vb, 4),
              surface_dev_p50=round(float(np.percentile(dev, 50)), 3),
              surface_dev_p95=round(float(np.percentile(dev, 95)), 3), surface_dev_max=round(float(dev.max()), 3)))


def register(A, B):
    """Rigid pose of mesh A onto mesh B: principal-axis candidates, point ICP each, keep the best, refine on B."""
    import itertools

    import trimesh
    from scipy.spatial import cKDTree

    sa = trimesh.sample.sample_surface_even(A, 3000, seed=1)[0]
    sb = trimesh.sample.sample_surface_even(B, 8000, seed=2)[0]
    tb, ta = cKDTree(sb), cKDTree(trimesh.sample.sample_surface_even(A, 8000, seed=3)[0])
    ca, cb = A.center_mass, B.center_mass
    Ea, Eb = A.principal_inertia_vectors, B.principal_inertia_vectors
    best = None
    for s in itertools.product((1, -1), repeat=3):
        R = Eb.T @ np.diag(s) @ Ea
        if np.linalg.det(R) < 0:
            continue
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = R, cb - R @ ca
        for _ in range(60):
            p = trimesh.transform_points(sa, T)
            _, i = tb.query(p)
            dT, _, _ = trimesh.registration.procrustes(p, sb[i], reflection=False, scale=False, return_cost=True)
            T = dT @ T
            if np.allclose(dT, np.eye(4), atol=1e-7):
                break
        cost = (tb.query(trimesh.transform_points(sa, T))[0].mean()
                + ta.query(trimesh.transform_points(sb[::2], np.linalg.inv(T)))[0].mean())
        if best is None or cost < best[1]:
            best = (T, cost)
    T, _, _ = trimesh.registration.icp(trimesh.sample.sample_surface_even(A, 1500, seed=5)[0], B, initial=best[0],
                                       max_iterations=25)
    return T


# --------------------------------------------------------------------------- fem


def _region(expr, P):
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    return np.asarray(eval(expr, {"__builtins__": {}}, dict(x=x, y=y, z=z, np=np, abs=np.abs)), dtype=bool)


def cmd_fem(a):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fem

    nodes, conn = fem.mesh_step(a.file, a.mesh)
    if len(nodes) > a.max_nodes:
        raise SystemExit(json.dumps(dict(error="mesh too fine", nodes=len(nodes), max_nodes=a.max_nodes,
                                         hint="raise --mesh (about the thinnest wall / 2 is enough for tet10), "
                                              "or pass --max-nodes if minutes of solve time are acceptable")))
    fixed = _region(a.fix, nodes)
    faces = fem.boundary_faces(conn)
    load_faces = faces[_region(a.load, nodes[faces].reshape(-1, 3)).reshape(len(faces), 6).all(axis=1)]
    if not fixed.any() or not len(load_faces):
        raise SystemExit(json.dumps(dict(error="empty region", fixed_nodes=int(fixed.sum()),
                                         load_faces=int(len(load_faces)))))
    F = np.array([float(v) for v in a.force.split(",")])
    U, S, vol = fem.solve(nodes, conn, a.E, a.nu, fixed, load_faces, F)
    w = vol  # per element: worst Gauss point, weighted by element volume (conservative)

    def wp(v, q):
        o = np.argsort(v)
        c = np.cumsum(w[o])
        return float(v[o][np.searchsorted(c, q / 100 * c[-1])])

    vm = fem.von_mises(S).max(axis=1)
    fhat = F / np.linalg.norm(F)
    load_nodes = np.unique(load_faces)
    disp = np.linalg.norm(U, axis=1)
    out = dict(nodes=len(nodes), elements=len(conn), mesh_size=a.mesh, fixed_nodes=int(fixed.sum()),
               load_faces=int(len(load_faces)),
               load_point_deflection_mm=round(float((U[load_nodes] @ fhat).mean()), 4),
               max_displacement_mm=round(float(disp.max()), 4), max_displacement_at=r3(nodes[int(disp.argmax())]),
               von_mises_p99_mpa=round(wp(vm, 99), 3), von_mises_max_mpa=round(float(vm.max()), 3),
               note="Judge stress by p99 (peaks at clamps and sharp corners are singular). Repeat at half the mesh "
                    "size: results should change < 5 %. Linear-elastic, small displacements.")
    if a.layer_normal:
        sn = fem.normal_stress(S, [float(v) for v in a.layer_normal.split(",")]).max(axis=1)
        out.update(layer_tension_p99_mpa=round(wp(sn, 99), 3), layer_tension_max_mpa=round(float(sn.max()), 3))
    emit(out)


# --------------------------------------------------------------------------- main


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info"); p.add_argument("file"); p.add_argument("--bed")
    p = sub.add_parser("holes"); p.add_argument("file"); p.add_argument("--min-d", type=float)
    p.add_argument("--max-d", type=float); p.add_argument("--all", action="store_true", help="include bosses")
    p = sub.add_parser("align"); p.add_argument("a"); p.add_argument("b"); p.add_argument("--tol", type=float, default=0.1)
    p = sub.add_parser("clearance"); p.add_argument("parts", nargs="+"); p.add_argument("--against", required=True)
    p.add_argument("--min", type=float)
    p = sub.add_parser("wall"); p.add_argument("file"); p.add_argument("--min", type=float)
    p.add_argument("--samples", type=int, default=4000)
    p = sub.add_parser("diff"); p.add_argument("a"); p.add_argument("b"); p.add_argument("--register", action="store_true")
    p.add_argument("--points", type=int, default=200000)
    p = sub.add_parser("fem"); p.add_argument("file"); p.add_argument("--E", type=float, required=True)
    p.add_argument("--nu", type=float, required=True); p.add_argument("--fix", required=True)
    p.add_argument("--load", required=True); p.add_argument("--force", required=True)
    p.add_argument("--layer-normal"); p.add_argument("--mesh", type=float, default=3.0)
    p.add_argument("--max-nodes", type=int, default=80000)
    a = ap.parse_args()
    globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    main()

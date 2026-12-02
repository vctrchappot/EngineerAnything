#!/usr/bin/env python3
"""Read engineering features from triangle meshes and prove that a redesign preserves them.

  mesh_features.py analyse part.stl [--axis z] [--section 2.5 10] [--min-circularity 0.97]
  mesh_features.py preserve --reference orig.stl --candidate new.stl [--features holes,patterns]
                            [--tol 0.05] [--tol-d 0.05] [--offset DX DY DZ]

``analyse`` reports bodies, Z levels (heights of horizontal planar faces), holes (circularity >= 0.97,
centre and diameter from a least-squares circle fit of the section vertices, z range, depth, through/blind),
hole patterns (grouped by diameter, axis-aligned rectangles found first, centre-to-centre distances,
mirror symmetry), outer contour (size, rotated size, corner-radius estimate), steps between Z levels.
Holes are taken along ``--axis`` (the mesh is rotated so that axis becomes Z).

``preserve`` checks that every required reference feature exists in the candidate within tolerance and
exits 2 when one is missing or moved. Exit 1 = input error.
"""
import argparse
import json
import math
import sys
from pathlib import Path


def _deps():
    try:
        import numpy as np  # noqa: F401
        import shapely  # noqa: F401
        import trimesh  # noqa: F401
    except ImportError as exc:
        raise SystemExit(f"mesh_features: missing dependency ({exc}); run `python engineer-anything/scripts/"
                         "engineer.py setup --apply` and use the CAD interpreter") from exc


def load_mesh(path, axis="z"):
    import numpy as np
    import trimesh

    mesh = trimesh.load(str(path), force="mesh")
    if axis != "z":
        # rotate so the chosen axis becomes +Z (x -> z: rotate -90 about Y; y -> z: rotate +90 about X)
        rot = {"x": trimesh.transformations.rotation_matrix(-math.pi / 2, [0, 1, 0]),
               "y": trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0])}[axis]
        mesh.apply_transform(rot)
    mesh.merge_vertices()
    return mesh


def fit_circle(pts):
    """Circle through a section loop of a faceted round hole -> (cx, cy, r, rms residual).

    Section points on vertical facet edges lie on the true circle; points on diagonal facet edges lie on
    chords (inside). After a first least-squares fit, the fit is repeated with the outermost 40 % of the
    points, which removes the chord bias independently of the tessellation.
    """
    import numpy as np

    cx, cy, r, _ = _kasa(pts)
    rad = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
    keep = rad >= np.quantile(rad, 0.6)
    if keep.sum() >= 5:
        cx, cy, r, _ = _kasa(pts[keep])
    res = np.hypot(pts[keep, 0] - cx, pts[keep, 1] - cy) - r
    return cx, cy, r, float(np.sqrt((res ** 2).mean()))


def _kasa(pts):
    """Algebraic least-squares circle (Kasa)."""
    import numpy as np

    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([x, y, np.ones_like(x)])
    b = x * x + y * y
    c, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = c[0] / 2, c[1] / 2
    r = math.sqrt(max(c[2] + cx * cx + cy * cy, 0.0))
    res = np.hypot(x - cx, y - cy) - r
    return float(cx), float(cy), float(r), float(np.sqrt((res ** 2).mean()))


def section_loops(mesh, z):
    """Closed XY loops of a horizontal section at ``z`` (list of (n,2) arrays)."""
    import numpy as np

    sec = mesh.section(plane_origin=[0.0, 0.0, z], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        return []
    out = []
    for loop in sec.discrete:
        pts = np.asarray(loop)[:, :2]
        if len(pts) >= 4:
            if np.allclose(pts[0], pts[-1]):
                pts = pts[:-1]
            out.append(pts)
    return out


def classify_loops(loops):
    """Split loops into outer contours and holes (nesting depth parity)."""
    from shapely.geometry import Point, Polygon

    polys = [Polygon(p) for p in loops]
    rows = []
    for i, poly in enumerate(polys):
        if not poly.is_valid:
            poly = poly.buffer(0)
        probe = Point(loops[i][0])
        depth = sum(1 for j, other in enumerate(polys) if j != i and other.area > poly.area and other.contains(probe))
        rows.append({"loop": loops[i], "poly": poly, "hole": depth % 2 == 1})
    return rows


def z_levels(mesh, min_area=0.5, tol=1e-3):
    import numpy as np

    n = mesh.face_normals[:, 2]
    flat = np.abs(n) > 0.9995
    z = np.round(mesh.triangles_center[flat, 2] / tol) * tol
    areas = mesh.area_faces[flat]
    up = n[flat] > 0
    levels = {}
    for zz, a, u in zip(z, areas, up):
        row = levels.setdefault(round(float(zz), 3), {"z_mm": round(float(zz), 3), "area_up_mm2": 0.0, "area_down_mm2": 0.0})
        row["area_up_mm2" if u else "area_down_mm2"] += float(a)
    rows = [r for r in levels.values() if r["area_up_mm2"] + r["area_down_mm2"] >= min_area]
    for r in rows:
        r["area_up_mm2"] = round(r["area_up_mm2"], 2)
        r["area_down_mm2"] = round(r["area_down_mm2"], 2)
    return sorted(rows, key=lambda r: r["z_mm"])


def find_holes(mesh, levels, min_circularity=0.97, max_diameter=None, tol=0.05):
    """Round holes along Z, merged over the bands between consecutive Z levels."""
    zmin, zmax = float(mesh.bounds[0][2]), float(mesh.bounds[1][2])
    edges = sorted({zmin, zmax, *[l["z_mm"] for l in levels if zmin < l["z_mm"] < zmax]})
    bands = [(a, b) for a, b in zip(edges[:-1], edges[1:]) if b - a > 1e-3]
    found = []
    for lo, hi in bands:
        z = (lo + hi) / 2.0
        for row in classify_loops(section_loops(mesh, z)):
            if not row["hole"]:
                continue
            poly = row["poly"]
            circ = 4 * math.pi * poly.area / max(poly.length ** 2, 1e-12)
            if circ < min_circularity:
                continue
            cx, cy, r, rms = fit_circle(row["loop"])
            if max_diameter and 2 * r > max_diameter:
                continue
            found.append({"x": cx, "y": cy, "d": 2 * r, "z_lo": lo, "z_hi": hi, "rms": rms, "circ": circ})
    holes = []
    for h in sorted(found, key=lambda h: (h["z_lo"])):
        for m in holes:
            if (abs(m["x"] - h["x"]) <= tol and abs(m["y"] - h["y"]) <= tol and abs(m["d"] - h["d"]) <= tol
                    and abs(m["z_hi"] - h["z_lo"]) <= 1e-3):
                m["z_hi"] = h["z_hi"]
                m["n"] += 1
                m["x"] += (h["x"] - m["x"]) / m["n"]
                m["y"] += (h["y"] - m["y"]) / m["n"]
                m["d"] += (h["d"] - m["d"]) / m["n"]
                m["rms"] = max(m["rms"], h["rms"])
                break
        else:
            holes.append({**h, "n": 1})
    out = []
    for k, h in enumerate(sorted(holes, key=lambda h: (round(h["d"], 2), round(h["y"], 1), round(h["x"], 1)))):
        out.append({
            "id": f"H{k + 1}",
            "center_mm": [round(h["x"], 4), round(h["y"], 4)],
            "diameter_mm": round(h["d"], 4),
            "z_range_mm": [round(h["z_lo"], 3), round(h["z_hi"], 3)],
            "depth_mm": round(h["z_hi"] - h["z_lo"], 3),
            "through": abs(h["z_lo"] - zmin) < 1e-3 and abs(h["z_hi"] - zmax) < 1e-3,
            "open_bottom": abs(h["z_lo"] - zmin) < 1e-3,
            "open_top": abs(h["z_hi"] - zmax) < 1e-3,
            "circularity": round(h["circ"], 4),
            "fit_rms_mm": round(h["rms"], 5),
        })
    return out


def _mirror_ok(points, center, axis, tol):
    for p in points:
        q = (2 * center[0] - p[0], p[1]) if axis == "x" else (p[0], 2 * center[1] - p[1])
        if not any(abs(q[0] - o[0]) <= tol and abs(q[1] - o[1]) <= tol for o in points):
            return False
    return True


def _pattern(holes, kind, tol):
    pts = [tuple(h["center_mm"]) for h in holes]
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    dists = sorted({round(math.dist(a, b), 3) for i, a in enumerate(pts) for b in pts[i + 1:]})
    row = {
        "kind": kind, "diameter_mm": round(sum(h["diameter_mm"] for h in holes) / len(holes), 4),
        "count": len(holes), "holes": [h["id"] for h in holes], "center_mm": [round(cx, 4), round(cy, 4)],
        "cc_distances_mm": dists,
        "symmetric_about_x_axis": _mirror_ok(pts, (cx, cy), "y", tol),
        "symmetric_about_y_axis": _mirror_ok(pts, (cx, cy), "x", tol),
    }
    if kind == "rectangle":
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        row["pitch_x_mm"] = round(max(xs) - min(xs), 4)
        row["pitch_y_mm"] = round(max(ys) - min(ys), 4)
    return row


def find_patterns(holes, tol=0.05):
    """Group holes by diameter; extract axis-aligned 4-hole rectangles first, the rest as one set."""
    groups = []
    for h in sorted(holes, key=lambda h: h["diameter_mm"]):
        for g in groups:
            if abs(g[0]["diameter_mm"] - h["diameter_mm"]) <= tol:
                g.append(h)
                break
        else:
            groups.append([h])
    patterns = []
    for g in groups:
        if len(g) < 2:
            continue
        left = list(g)
        found = True
        while found and len(left) >= 4:
            found = False
            best = None
            for i, a in enumerate(left):
                for b in left[i + 1:]:
                    ax, ay = a["center_mm"]
                    bx, by = b["center_mm"]
                    if abs(ax - bx) <= tol or abs(ay - by) <= tol:
                        continue
                    c = next((h for h in left if abs(h["center_mm"][0] - ax) <= tol and abs(h["center_mm"][1] - by) <= tol), None)
                    d = next((h for h in left if abs(h["center_mm"][0] - bx) <= tol and abs(h["center_mm"][1] - ay) <= tol), None)
                    if c and d:
                        area = abs(ax - bx) * abs(ay - by)
                        if best is None or area < best[0]:
                            best = (area, [a, b, c, d])
            if best:
                rect = best[1]
                patterns.append(_pattern(sorted(rect, key=lambda h: (h["center_mm"][1], h["center_mm"][0])), "rectangle", tol))
                left = [h for h in left if h not in rect]
                found = True
        if len(left) >= 2:
            patterns.append(_pattern(left, "set", tol))
    for k, p in enumerate(patterns):
        p["id"] = f"P{k + 1}"
    return patterns


def outline(mesh, z=None):
    """Outer contour at ``z`` (default: the band with the largest section area)."""
    from shapely.geometry import Polygon

    levels = [l["z_mm"] for l in z_levels(mesh)]
    zmin, zmax = float(mesh.bounds[0][2]), float(mesh.bounds[1][2])
    if z is None:
        edges = sorted({zmin, zmax, *[v for v in levels if zmin < v < zmax]})
        cands = [(a + b) / 2 for a, b in zip(edges[:-1], edges[1:]) if b - a > 1e-3] or [(zmin + zmax) / 2]
        z = max(cands, key=lambda zz: sum(r["poly"].area for r in classify_loops(section_loops(mesh, zz)) if not r["hole"]))
    outers = [r for r in classify_loops(section_loops(mesh, z)) if not r["hole"]]
    if not outers:
        return None
    poly = max((r["poly"] for r in outers), key=lambda p: p.area)
    hull = Polygon(poly.exterior.coords)
    minx, miny, maxx, maxy = hull.bounds
    rect = hull.minimum_rotated_rectangle
    rx = list(rect.exterior.coords)
    sides = sorted([math.dist(rx[0], rx[1]), math.dist(rx[1], rx[2])])
    deficit = max(rect.area - hull.area, 0.0)
    radius = math.sqrt(deficit / (4 - math.pi)) if deficit > 1e-6 else 0.0
    return {
        "z_mm": round(z, 3), "size_mm": [round(maxx - minx, 4), round(maxy - miny, 4)],
        "center_mm": [round((minx + maxx) / 2, 4), round((miny + maxy) / 2, 4)],
        "rotated_size_mm": [round(sides[1], 4), round(sides[0], 4)],
        "area_mm2": round(hull.area, 3), "vertices": len(rx),
        "corner_radius_estimate_mm": round(radius, 3),
        "corner_radius_note": "equal-corner rounded rectangle assumed; area deficit to the bounding rectangle",
    }


def analyse(path, axis="z", sections=(), min_circularity=0.97, tol=0.05, max_hole_d=None):
    _deps()
    mesh = load_mesh(path, axis)
    bodies = mesh.split(only_watertight=False)
    levels = z_levels(mesh)
    holes = find_holes(mesh, levels, min_circularity, max_hole_d, tol)
    zs = [l["z_mm"] for l in levels]
    report = {
        "file": str(path), "axis": axis,
        "bounds_mm": [[round(float(v), 4) for v in mesh.bounds[0]], [round(float(v), 4) for v in mesh.bounds[1]]],
        "watertight": bool(mesh.is_watertight),
        "bodies": [{"index": i, "extents_mm": [round(float(e), 3) for e in b.extents],
                    "volume_mm3": round(float(abs(b.volume)), 2) if b.is_watertight else None}
                   for i, b in enumerate(bodies)],
        "z_levels": levels,
        "steps_mm": [round(b - a, 4) for a, b in zip(zs[:-1], zs[1:])],
        "holes": holes,
        "patterns": find_patterns(holes, tol),
        "outline": outline(mesh),
        "sections": [],
        "assumptions": [
            f"Holes are round openings along {axis.upper()} with circularity >= {min_circularity}; diameters come "
            "from a least-squares circle through the section vertices (tessellation-independent).",
            "Hole depth is resolved at the Z levels of horizontal planar faces (counterbores, steps).",
        ],
    }
    for z in sections:
        rows = classify_loops(section_loops(mesh, z))
        report["sections"].append({
            "z_mm": z,
            "outer_contours": [{"area_mm2": round(r["poly"].area, 3),
                                "bounds_mm": [round(v, 3) for v in r["poly"].bounds]} for r in rows if not r["hole"]],
            "openings": [{"area_mm2": round(r["poly"].area, 3),
                          "centroid_mm": [round(r["poly"].centroid.x, 3), round(r["poly"].centroid.y, 3)]}
                         for r in rows if r["hole"]],
        })
    return report


def preserve(reference, candidate, features=("holes",), tol=0.05, tol_d=0.05, offset=(0, 0, 0), axis="z"):
    ref = analyse(reference, axis, tol=tol)
    cand = analyse(candidate, axis, tol=tol)
    for h in cand["holes"]:
        h["center_mm"] = [h["center_mm"][0] - offset[0], h["center_mm"][1] - offset[1]]
    checks = []
    if "holes" in features:
        used = set()
        for h in ref["holes"]:
            best = None
            for c in cand["holes"]:
                if c["id"] in used:
                    continue
                dxy = math.dist(h["center_mm"], c["center_mm"])
                dd = abs(h["diameter_mm"] - c["diameter_mm"])
                if best is None or dxy < best[0]:
                    best = (dxy, dd, c)
            ok = bool(best) and best[0] <= tol and best[1] <= tol_d
            if best and ok:
                used.add(best[2]["id"])
            checks.append({
                "feature": "hole", "reference": h["id"], "center_mm": h["center_mm"], "diameter_mm": h["diameter_mm"],
                "match": best[2]["id"] if best else None,
                "delta_xy_mm": round(best[0], 4) if best else None,
                "delta_d_mm": round(best[1], 4) if best else None,
                "pass": ok,
            })
    if "patterns" in features:
        for p in ref["patterns"]:
            match = None
            for q in cand["patterns"]:
                if q["count"] == p["count"] and abs(q["diameter_mm"] - p["diameter_mm"]) <= tol_d and \
                        len(q["cc_distances_mm"]) == len(p["cc_distances_mm"]) and \
                        all(abs(a - b) <= tol for a, b in zip(q["cc_distances_mm"], p["cc_distances_mm"])):
                    match = q
                    break
            checks.append({"feature": "pattern", "reference": p["id"], "kind": p["kind"], "count": p["count"],
                           "match": match["id"] if match else None, "pass": match is not None})
    if "outline" in features and ref["outline"] and cand["outline"]:
        d = [abs(a - b) for a, b in zip(ref["outline"]["size_mm"], cand["outline"]["size_mm"])]
        checks.append({"feature": "outline", "reference_size_mm": ref["outline"]["size_mm"],
                       "candidate_size_mm": cand["outline"]["size_mm"], "pass": max(d) <= tol})
    failed = [c for c in checks if not c["pass"]]
    return {
        "reference": str(reference), "candidate": str(candidate), "features": list(features),
        "tolerance_mm": {"position": tol, "diameter": tol_d}, "offset_mm": list(offset),
        "checked": len(checks), "failed": len(failed), "checks": checks,
        "verdict": "pass" if checks and not failed else "fail",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyse", aliases=["analyze"], help="Read features from a mesh")
    a.add_argument("mesh", type=Path)
    a.add_argument("--axis", choices=("x", "y", "z"), default="z")
    a.add_argument("--section", type=float, nargs="*", default=[], help="Extra section heights (mm)")
    a.add_argument("--min-circularity", type=float, default=0.97)
    a.add_argument("--max-hole-d", type=float, help="Ignore round openings larger than this (mm)")
    a.add_argument("--tol", type=float, default=0.05, help="Grouping tolerance (mm)")
    a.add_argument("--output", type=Path)
    p = sub.add_parser("preserve", help="Check required features of a reference in a candidate")
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--features", default="holes", help="Comma list: holes,patterns,outline")
    p.add_argument("--tol", type=float, default=0.05, help="Position tolerance (mm)")
    p.add_argument("--tol-d", type=float, default=0.05, help="Diameter tolerance (mm)")
    p.add_argument("--offset", type=float, nargs=3, default=(0.0, 0.0, 0.0), metavar=("DX", "DY", "DZ"),
                   help="Candidate origin offset relative to the reference")
    p.add_argument("--axis", choices=("x", "y", "z"), default="z")
    p.add_argument("--output", type=Path)
    args = ap.parse_args(argv)
    try:
        if args.cmd in ("analyse", "analyze"):
            res = analyse(args.mesh, args.axis, args.section, args.min_circularity, args.tol, args.max_hole_d)
            code = 0
        else:
            feats = tuple(f.strip() for f in args.features.split(",") if f.strip())
            unknown = set(feats) - {"holes", "patterns", "outline"}
            if unknown:
                ap.error(f"unknown features {sorted(unknown)}")
            res = preserve(args.reference, args.candidate, feats, args.tol, args.tol_d, args.offset, args.axis)
            code = 0 if res["verdict"] == "pass" else 2
    except (OSError, ValueError) as exc:
        print(f"mesh_features: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(res, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())

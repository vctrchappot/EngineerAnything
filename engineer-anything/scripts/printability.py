#!/usr/bin/env python3
"""FDM printability analysis of an STL in print orientation (Z up, bed at the lowest point).

Layer by layer (trimesh sections + shapely):
* **islands** - polygon pieces with no overlap with the layer below (blocking),
* **bridges** - unsupported regions anchored on several sides; span = 2 x the largest distance from any
  point of the region to its anchors, so a rib across a window reports the window width, not the rib width
  (warning above ``max_bridge_mm``),
* **cantilevers** - unsupported regions anchored on one side only, e.g. a half-lap whose upper layer
  floats above the bed (blocking above ``max_cantilever_mm``),
* **thin walls** - material narrower than ``min_wall_lines`` x line width (erosion test; warning).
Per mesh: steep (non-horizontal) overhang faces beyond ``overhang_deg``, bed contact area, fit in the
build volume including rotation about Z, volume and solid mass from the material preset.

Result: JSON (verdict pass|warn|block, findings with location, metrics, profile used) and optionally a PNG
with the problem areas coloured. Used by ``critique.py printability`` and ``split.py``.
"""
import json
import math
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import fdm_rules  # noqa: E402

DEFAULT_LIMITS = {
    "max_bridge_mm": 10.0,
    "max_cantilever_mm": 2.0,
    "overhang_deg": 45.0,
    "min_wall_lines": 2,
    "min_bed_contact_mm2": 25.0,
    "max_slices": 800,
}


def load_profile(source=None, overrides=None):
    """FDM profile from a project dir (interfaces.json / project.json), a JSON file, or defaults."""
    prof = {}
    if source:
        path = Path(source)
        candidates = [path / "interfaces.json", path / "project.json"] if path.is_dir() else [path]
        for cand in candidates:
            if cand.is_file():
                data = json.loads(cand.read_text(encoding="utf-8"))
                prof = data.get("fabrication", {}).get("fdm", data.get("fdm", data))
                prof = dict(prof, _source=str(cand))
                break
        else:
            raise ValueError(f"No FDM profile found in {source} (expected fabrication.fdm in interfaces.json)")
    merged = fdm_rules.fdm_profile({k: v for k, v in prof.items() if not k.startswith("_")})
    for key, value in DEFAULT_LIMITS.items():
        merged.setdefault(key, value)
    for key, value in (overrides or {}).items():
        if value is not None:
            merged[key] = value
    merged["bed_mm"] = [float(v) for v in merged["bed_mm"]]
    merged["_source"] = prof.get("_source", "defaults")
    return merged


def _polygons_from_loops(loops):
    """Even-odd fill of closed section loops -> shapely (Multi)Polygon."""
    import shapely
    from shapely.geometry import Polygon

    shape = None
    for loop in loops:
        if len(loop) < 3:
            continue
        poly = Polygon(loop).buffer(0)
        if poly.is_empty:
            continue
        shape = poly if shape is None else shapely.symmetric_difference(shape, poly)
    from shapely.geometry import GeometryCollection
    return shape if shape is not None else GeometryCollection()


def layer_polygons(mesh, z):
    import numpy as np

    sec = mesh.section(plane_origin=[0.0, 0.0, z], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        from shapely.geometry import GeometryCollection
        return GeometryCollection()
    return _polygons_from_loops([np.asarray(l)[:, :2] for l in sec.discrete])


def _parts(geom):
    if geom.is_empty:
        return []
    return list(getattr(geom, "geoms", [geom]))


def _max_distance(region, anchors, step=0.25, max_points=20000):
    """Largest distance from a point of ``region`` to ``anchors`` (grid sampled + region vertices)."""
    import numpy as np
    import shapely

    minx, miny, maxx, maxy = region.bounds
    area = max(region.area, 1e-9)
    step = max(step, math.sqrt(area / max_points))
    xs = np.arange(minx + step / 2, maxx, step)
    ys = np.arange(miny + step / 2, maxy, step)
    pts = np.array(np.meshgrid(xs, ys)).reshape(2, -1).T if len(xs) and len(ys) else np.empty((0, 2))
    coords = [pts]
    for part in _parts(region):
        coords.append(np.asarray(part.exterior.coords))
    pts = np.vstack(coords)
    geoms = shapely.points(pts)
    inside = shapely.covers(region.buffer(1e-6), geoms)
    if not inside.any():
        return 0.0, None
    d = shapely.distance(geoms[inside], anchors)
    k = int(np.argmax(d))
    return float(d[k]), pts[inside][k]


def bed_fit(xy, bed):
    """Rotation about Z that fits the bed best (hull-edge angles + 0.5 deg sweep, incl. diagonal placement)."""
    import numpy as np
    from shapely.geometry import MultiPoint

    hull = MultiPoint(xy).convex_hull
    pts = np.asarray(hull.exterior.coords) if hull.geom_type == "Polygon" else np.asarray(xy)
    angles = {math.radians(0.5 * k) for k in range(180)}  # 0.5 deg sweep finds diagonal fits
    for a, b in zip(pts[:-1], pts[1:]):
        angles.add(math.atan2(b[1] - a[1], b[0] - a[0]) % (math.pi / 2))
    best = None
    for ang in sorted(angles):
        c, s = math.cos(-ang), math.sin(-ang)
        r = pts @ np.array([[c, -s], [s, c]]).T
        w, h = (r.max(0) - r.min(0)).tolist()
        for rot, (ww, hh) in ((ang, (w, h)), (ang + math.pi / 2, (h, w))):
            fits = ww <= bed[0] + 1e-6 and hh <= bed[1] + 1e-6
            score = (not fits, max(ww / bed[0], hh / bed[1]))
            if best is None or score < best[0]:
                best = (score, rot, ww, hh, fits)
    _, rot, w, h, fits = best
    deg = round(math.degrees(rot) % 180.0, 2)
    return {"fits_xy": fits, "rotation_deg": deg if abs(deg) > 0.01 and abs(deg - 180) > 0.01 else 0.0,
            "footprint_mm": [round(w, 2), round(h, 2)]}


def analyse(stl_path, profile=None, png=None, layer_step=None):
    """Return the printability report for one STL (dict)."""
    import numpy as np
    import shapely
    import trimesh

    prof = profile or load_profile()
    mesh = trimesh.load(str(stl_path), force="mesh")
    findings = []

    def add(fid, severity, kind, issue, recommendation, **where):
        findings.append({"id": fid, "severity": severity, "type": kind, "issue": issue,
                         "recommendation": recommendation, **{k: v for k, v in where.items() if v is not None}})

    zmin, zmax = float(mesh.bounds[0][2]), float(mesh.bounds[1][2])
    extents = (mesh.bounds[1] - mesh.bounds[0]).tolist()
    bodies = mesh.split(only_watertight=False)
    if not mesh.is_watertight:
        add("PRT-001", "block", "mesh", "Mesh is not watertight; slicing and volume are unreliable",
            "Repair booleans or re-export a closed solid")
    fit = bed_fit(mesh.vertices[:, :2], prof["bed_mm"])
    fit["fits_z"] = extents[2] <= prof["bed_mm"][2] + 1e-6
    fit["fits"] = fit["fits_xy"] and fit["fits_z"]
    if not fit["fits"]:
        add("PRT-002", "block", "build-volume",
            f"Part {[round(e, 1) for e in extents]} mm does not fit the build volume {prof['bed_mm']} mm "
            f"(best rotation about Z: {fit['rotation_deg']} deg -> footprint {fit['footprint_mm']} mm)",
            "Split the part (split.py) or re-orient it")
    elif fit["rotation_deg"]:
        add("PRT-003", "info", "build-volume",
            f"Fits only when rotated {fit['rotation_deg']} deg about Z (footprint {fit['footprint_mm']} mm)",
            "Rotate on the plate in the slicer")

    # Steep, non-horizontal overhang faces (horizontal ceilings are judged layer by layer as bridges)
    normals, areas, centers = mesh.face_normals, mesh.area_faces, mesh.triangles_center
    limit = math.sin(math.radians(prof["overhang_deg"]))
    steep = (normals[:, 2] < -limit - 1e-6) & (normals[:, 2] > -0.98) & (centers[:, 2] > zmin + 0.25)
    steep_area = float(areas[steep].sum())
    if steep_area > 1.0:
        zs = centers[steep, 2]
        add("PRT-010", "warn", "overhang",
            f"{steep_area:.0f} mm2 of sloped faces steeper than {prof['overhang_deg']} deg from vertical "
            f"(z {zs.min():.1f}-{zs.max():.1f} mm)",
            "Use 45 deg chamfers, re-orient, or accept support/rough surface", z_range=[round(float(zs.min()), 2), round(float(zs.max()), 2)])

    # Layer analysis
    dz = float(layer_step or prof["layer_mm"])
    n = max(1, int((zmax - zmin) / dz))
    if n > prof["max_slices"]:
        dz = (zmax - zmin) / prof["max_slices"]
        n = prof["max_slices"]
    allow = dz * math.tan(math.radians(prof["overhang_deg"])) + 0.05
    lw = prof["line_width_mm"]
    min_area = 2.0 * lw * lw
    thin_limit = prof["min_wall_lines"] * lw
    prev = None
    first_layer_area = 0.0
    raw = []
    thin_hits = []
    for k in range(n):
        z = zmin + (k + 0.5) * dz
        cur = layer_polygons(mesh, z)
        if cur.is_empty:
            prev = cur
            continue
        if prev is None or prev.is_empty:
            if k == 0:
                first_layer_area = cur.area
                prev = cur
                continue
        # thin walls (erosion by half the minimum wall removes them)
        thin = cur.difference(cur.buffer(-thin_limit / 2.0 + 1e-3).buffer(thin_limit / 2.0 + 1e-3))
        thin_area = sum(p.area for p in _parts(thin) if p.area > min_area)
        if thin_area > 0:
            thin_hits.append((z, thin_area, thin.centroid))
        if prev is None or prev.is_empty:
            for piece in _parts(cur):
                if piece.area > min_area:
                    raw.append(("island", z, piece, None, piece.area))
            prev = cur
            continue
        zone = prev.buffer(allow)
        for piece in _parts(cur):
            if piece.area <= min_area:
                continue
            if piece.intersection(prev).area <= min_area * 0.5:
                raw.append(("island", z, piece, None, piece.area))
                continue
            unsupported = piece.difference(zone)
            for region in _parts(unsupported):
                if region.area <= min_area:
                    continue
                anchors = region.boundary.intersection(zone.buffer(1e-4))
                if anchors.is_empty:
                    raw.append(("island", z, region, None, region.area))
                    continue
                merged = shapely.line_merge(anchors) if anchors.geom_type != "LineString" else anchors
                pieces = [p for p in _parts(merged) if p.length > lw]
                anchored_len = sum(p.length for p in pieces)
                dist, where = _max_distance(region, anchors)
                multi = len(pieces) >= 2 or anchored_len > 0.5 * region.boundary.length
                kind = "bridge" if multi else "cantilever"
                span = 2.0 * dist if kind == "bridge" else dist
                raw.append((kind, z, region, where, span))
        prev = cur

    # Group per type over consecutive layers and overlapping footprints
    groups = []
    for kind, z, geom, where, value in raw:
        for g in groups:
            if g["type"] == kind and z - g["z_max"] <= 2.5 * dz and g["geom"].buffer(1.0).intersects(geom):
                g["z_max"] = z
                g["geom"] = g["geom"].union(geom)
                g["value"] = max(g["value"], value)
                g["layers"] += 1
                break
        else:
            groups.append({"type": kind, "z_min": z, "z_max": z, "geom": geom, "value": value, "layers": 1,
                           "where": where})
    bridges, islands, cantilevers = [], [], []
    for g in groups:
        c = g["geom"].centroid
        loc = {"z_mm": round(g["z_min"], 2), "xy_mm": [round(c.x, 2), round(c.y, 2)],
               "area_mm2": round(g["geom"].area, 2), "layers": g["layers"]}
        if g["type"] == "island":
            islands.append(loc)
            add("PRT-020", "block", "island",
                f"Floating island at z={loc['z_mm']} mm (area {loc['area_mm2']} mm2): nothing below it",
                "Re-orient, add a 45 deg support rib/chamfer, or split so the island starts on the bed", **loc)
        elif g["type"] == "bridge":
            loc["span_mm"] = round(g["value"], 2)
            bridges.append(loc)
            if g["value"] > prof["max_bridge_mm"] + 1e-6:
                add("PRT-030", "warn", "bridge",
                    f"Bridge spans {loc['span_mm']} mm at z={loc['z_mm']} mm (limit {prof['max_bridge_mm']} mm)",
                    "Shorten the span, add a pillar, or arch/chamfer the ceiling", **loc)
        else:
            loc["overhang_mm"] = round(g["value"], 2)
            cantilevers.append(loc)
            if g["value"] > prof["max_cantilever_mm"] + 1e-6:
                add("PRT-040", "block", "cantilever",
                    f"Unsupported overhang {loc['overhang_mm']} mm deep at z={loc['z_mm']} mm floats above the "
                    "layer below (one-sided)",
                    "Use a vertical tab instead of a floating half-lap, chamfer at 45 deg, or re-orient", **loc)
    if thin_hits:
        zs = [h[0] for h in thin_hits]
        worst = max(thin_hits, key=lambda h: h[1])
        add("PRT-050", "warn", "thin-wall",
            f"Walls thinner than {prof['min_wall_lines']} x {lw} mm = {thin_limit:.2f} mm in {len(thin_hits)} "
            f"slices (z {min(zs):.1f}-{max(zs):.1f} mm)",
            "Thicken to a whole number of line widths (fdm_rules.snap_wall)",
            z_range=[round(min(zs), 2), round(max(zs), 2)], xy_mm=[round(worst[2].x, 2), round(worst[2].y, 2)])
    if first_layer_area < prof["min_bed_contact_mm2"]:
        add("PRT-060", "warn", "bed-contact", f"Small first-layer contact ({first_layer_area:.1f} mm2)",
            "Re-orient onto a larger flat face or add a brim")

    material = prof.get("material")
    density = None
    try:
        mats = json.loads((SCRIPTS.parent / "assets" / "materials.json").read_text(encoding="utf-8"))["materials"]
        key = next((k for k in mats if k.lower() == str(material).lower()), None)
        density = mats[key]["density_g_cm3"] if key else None
    except (OSError, KeyError, ValueError):
        pass
    volume = float(abs(mesh.volume)) if mesh.is_watertight else None
    blockers = sum(f["severity"] == "block" for f in findings)
    warnings = sum(f["severity"] == "warn" for f in findings)
    report = {
        "file": str(stl_path),
        "verdict": "block" if blockers else ("warn" if warnings else "pass"),
        "blocking_count": blockers,
        "warning_count": warnings,
        "findings": findings,
        "metrics": {
            "extents_mm": [round(e, 3) for e in extents],
            "bodies": len(bodies),
            "watertight": bool(mesh.is_watertight),
            "bed_fit": fit,
            "bed_contact_mm2": round(first_layer_area, 2),
            "volume_mm3": None if volume is None else round(volume, 2),
            "solid_mass_g": None if (volume is None or not density) else round(volume / 1000.0 * density, 2),
            "material": material,
            "slices": n,
            "slice_step_mm": round(dz, 4),
            "steep_overhang_area_mm2": round(steep_area, 2),
            "bridges": bridges,
            "islands": islands,
            "cantilevers": cantilevers,
        },
        "profile": {k: v for k, v in prof.items()},
        "assumptions": [
            "STL is already in print orientation: Z up, bed at the lowest point.",
            f"Layers sampled every {dz:.3f} mm; regions smaller than {min_area:.2f} mm2 are ignored as tessellation noise.",
            "Solid mass assumes 100 % infill; slicer estimates with your infill are lower.",
            "Support material is not considered: every blocking finding needs a design change or supports.",
        ],
    }
    if png:
        report["png"] = render_png(mesh, report, png)
    return report


def render_png(mesh, report, path):
    """Iso + top view, overhang faces orange, findings marked (red = block, amber = warn)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    limit = math.sin(math.radians(report["profile"]["overhang_deg"]))
    normals = mesh.face_normals
    light = np.clip(normals @ np.array([0.3, -0.4, 0.85]), 0.1, 1.0)
    colors = np.column_stack([0.55 * light, 0.65 * light, 0.75 * light, np.ones(len(light))])
    over = (normals[:, 2] < -limit) & (mesh.triangles_center[:, 2] > mesh.bounds[0][2] + 0.25)
    colors[over] = [0.95, 0.55, 0.1, 1.0]
    fig = plt.figure(figsize=(12, 6))
    lo, hi = mesh.bounds
    c, r = (lo + hi) / 2, (hi - lo).max() / 2
    for i, (elev, azim, title) in enumerate(((25, -60, "iso"), (90, -90, "top"))):
        ax = fig.add_subplot(1, 2, i + 1, projection="3d")
        ax.computed_zorder = False  # keep finding markers on top of the faces
        ax.add_collection3d(Poly3DCollection(mesh.vertices[mesh.faces], facecolors=colors, edgecolor="none",
                                             zorder=1))
        for f in report["findings"]:
            if "xy_mm" in f:
                z = f.get("z_mm", (f.get("z_range") or [c[2]])[0])
                color = "red" if f["severity"] == "block" else "darkorange"
                ax.scatter([f["xy_mm"][0]], [f["xy_mm"][1]], [z], s=160, marker="X", color=color,
                           edgecolors="black", depthshade=False, zorder=10)
                ax.text(f["xy_mm"][0], f["xy_mm"][1], z + 0.04 * r, f["type"], color=color, zorder=11,
                        fontsize=9, fontweight="bold")
        ax.set_xlim(c[0] - r, c[0] + r)
        ax.set_ylim(c[1] - r, c[1] + r)
        ax.set_zlim(c[2] - r, c[2] + r)
        ax.view_init(elev, azim)
        ax.set_axis_off()
        ax.set_title(title)
    fig.suptitle(f"{Path(report['file']).name}: {report['verdict']} "
                 f"({report['blocking_count']} block, {report['warning_count']} warn)")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=90)
    plt.close(fig)
    return str(path)

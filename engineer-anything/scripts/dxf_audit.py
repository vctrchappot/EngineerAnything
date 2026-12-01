#!/usr/bin/env python3
"""Deterministic CNC / laser / waterjet DXF manufacturing auditor (ezdxf).

Checks: drawing units, closed cut contours (LWPOLYLINE and chained LINE/ARC),
degenerate segments, contour nesting (outer profile vs. pockets/islands),
unfilleted internal corners that a rotating cutter cannot produce, arcs tighter
than the cutter radius, and process-specific minimum hole sizes.

Exit codes: 0 = pass/warn, 2 = block, 1 = unreadable input.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import ezdxf

INSUNITS_NAMES = {0: "unitless", 1: "inches", 2: "feet", 4: "millimeters", 5: "centimeters", 6: "meters"}
SUPPORTED = {"CIRCLE", "LWPOLYLINE", "LINE", "ARC"}
IGNORED = {"TEXT", "MTEXT", "DIMENSION", "INSERT", "HATCH", "POINT", "VIEWPORT"}
SNAP = 1e-3  # mm endpoint coincidence tolerance
SHARP_TURN_DEG = 35.0


def _signed_area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _point_in_polygon(pt, poly):
    x, y = pt
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _bulge_arc_radius(p1, p2, bulge):
    if abs(bulge) < 1e-9:
        return None
    chord = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if chord < 1e-9:
        return None
    return chord / (2.0 * math.sin(2.0 * math.atan(abs(bulge))))


def _key(p):
    return (round(p[0] / SNAP), round(p[1] / SNAP))


def _assemble_loops(segments):
    """Walk LINE/ARC segments sharing endpoints into closed loops.

    Each segment is (start, end, interior_points, curved). Returns contours shaped like
    closed LWPOLYLINEs: {"pts": [...], "bulges": [...]} where a non-zero bulge marks a curved edge.
    Segments that do not close into a loop are left to the dangling-endpoint check.
    """
    by_node = defaultdict(list)
    for idx, (a, b, _, _) in enumerate(segments):
        by_node[_key(a)].append(idx)
        by_node[_key(b)].append(idx)
    used, loops = set(), []
    for seed in range(len(segments)):
        if seed in used:
            continue
        chain, node, cur, closed = [], None, seed, False
        a, b, mid, curved = segments[seed]
        start_key = _key(a)
        while True:
            used.add(cur)
            a, b, mid, curved = segments[cur]
            if node is not None and _key(a) != node:  # traverse reversed
                a, b, mid = b, a, list(reversed(mid))
            chain.append((a, mid, curved))
            node = _key(b)
            if node == start_key:
                closed = True
                break
            nxt = [i for i in by_node[node] if i not in used]
            if len(by_node[node]) != 2 or not nxt:
                break
            cur = nxt[0]
        if not closed or len(chain) < 1:
            continue
        pts, bulges = [], []
        for a, mid, curved in chain:
            pts.append(a)
            bulges.append(1.0 if curved else 0.0)
            for m in mid:
                pts.append(m)
                bulges.append(1.0)
        if len(pts) >= 3:
            loops.append({"pts": pts, "bulges": bulges})
    return loops


HOLE_RATIO_DEFAULT = {"laser": 1.0, "waterjet": 1.5}  # min hole Ø / thickness (references/subtractive-cnc.md)


def audit_dxf(dxf_path, thickness_mm=3.0, min_tool_radius_mm=1.0, min_hole_ratio=None, process="cnc", min_drill_mm=1.0):
    """Audit a 2D cut-profile DXF. `process` is 'cnc' (rotating endmill) or 'laser'/'waterjet'."""
    if min_hole_ratio is None:
        min_hole_ratio = HOLE_RATIO_DEFAULT.get(process, 1.0)
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    insunits = int(doc.header.get("$INSUNITS", 0))
    unit_name = INSUNITS_NAMES.get(insunits, f"code-{insunits}")
    findings = []

    def add(sev, code, msg):
        findings.append({"severity": sev, "code": code, "message": msg})

    if insunits != 4:
        add("block" if insunits == 0 else "warn", "DXF_UNITS",
            f"$INSUNITS is {insunits} ({unit_name}); 4 (millimeters) prevents 25.4x scaling errors.")

    circles, contours, unsupported = [], [], defaultdict(int)
    open_polylines = zero_length = 0
    min_arc_radius = None
    node_degree = defaultdict(int)  # endpoint graph for LINE/ARC chains
    segments = []  # (start, end, interior_points, curved) for loop assembly
    xs, ys = [], []

    def track_arc(r):
        nonlocal min_arc_radius
        min_arc_radius = r if min_arc_radius is None else min(min_arc_radius, r)

    for e in msp:
        t = e.dxftype()
        if t == "CIRCLE":
            cx, cy, r = float(e.dxf.center.x), float(e.dxf.center.y), float(e.dxf.radius)
            circles.append({"center": [round(cx, 3), round(cy, 3)], "diameter_mm": round(2 * r, 4)})
            xs += [cx - r, cx + r]
            ys += [cy - r, cy + r]
        elif t == "LWPOLYLINE":
            raw = list(e.get_points("xyb"))
            if len(raw) < 2:
                continue
            pts = [(float(p[0]), float(p[1])) for p in raw]
            bulges = [float(p[2]) for p in raw]
            ends_meet = math.dist(pts[0], pts[-1]) < SNAP
            closed = bool(e.closed) or ends_meet
            if ends_meet and len(pts) > 2:
                pts, bulges = pts[:-1], bulges[:-1]
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
            n = len(pts)
            for i in range(n if closed else n - 1):
                p1, p2 = pts[i], pts[(i + 1) % n]
                if math.dist(p1, p2) < 1e-4:
                    zero_length += 1
                rad = _bulge_arc_radius(p1, p2, bulges[i])
                if rad is not None:
                    track_arc(rad)
            if closed and n >= 3:
                contours.append({"pts": pts, "bulges": bulges, "layer": e.dxf.layer})
            else:
                open_polylines += 1
                for i in range(n - 1):  # each edge becomes a chainable segment
                    segments.append((pts[i], pts[i + 1], [], abs(bulges[i]) > 1e-6))
        elif t == "LINE":
            p1 = (float(e.dxf.start.x), float(e.dxf.start.y))
            p2 = (float(e.dxf.end.x), float(e.dxf.end.y))
            xs += [p1[0], p2[0]]
            ys += [p1[1], p2[1]]
            if math.dist(p1, p2) < 1e-4:
                zero_length += 1
                continue
            segments.append((p1, p2, [], False))
        elif t == "ARC":
            cx, cy, r = float(e.dxf.center.x), float(e.dxf.center.y), float(e.dxf.radius)
            track_arc(r)
            xs += [cx - r, cx + r]
            ys += [cy - r, cy + r]
            a0, a1 = math.radians(float(e.dxf.start_angle)), math.radians(float(e.dxf.end_angle))
            if a1 <= a0:
                a1 += 2.0 * math.pi
            arc_pts = [(cx + r * math.cos(a0 + (a1 - a0) * k / 8), cy + r * math.sin(a0 + (a1 - a0) * k / 8)) for k in range(9)]
            segments.append((arc_pts[0], arc_pts[-1], arc_pts[1:-1], True))
        elif t not in IGNORED:
            unsupported[t] += 1

    for a, b, _, _ in segments:
        node_degree[_key(a)] += 1
        node_degree[_key(b)] += 1

    # --- Closure of loose LINE/ARC/open-polyline chains: every endpoint must join exactly two segments.
    dangling = sum(1 for d in node_degree.values() if d % 2 == 1)
    if dangling:
        add("block", "DXF_OPEN_CONTOURS",
            f"{dangling} dangling endpoint(s) in LINE/ARC/open-polyline chains; cut profiles must be closed.")
    if open_polylines and not dangling:
        add("info", "DXF_CHAINED_CONTOURS",
            f"{open_polylines} open polyline(s) close only by chaining; join them into closed polylines for CAM.")
    if zero_length:
        add("warn", "DXF_ZERO_LENGTH", f"{zero_length} degenerate zero-length segment(s).")
    if unsupported:
        add("warn", "DXF_UNAUDITED_ENTITIES",
            "Entities not geometrically audited: " + ", ".join(f"{k}x{v}" for k, v in sorted(unsupported.items()))
            + ". Convert splines/ellipses to polylines or arcs before CAM.")

    contours.extend(_assemble_loops(segments))

    # --- Stacked duplicate contours make CAM cut the same path twice (and break nesting).
    unique, seen, duplicates = [], set(), 0
    for c in contours:
        xs_c, ys_c = [q[0] for q in c["pts"]], [q[1] for q in c["pts"]]
        sig = (round(abs(_signed_area(c["pts"])), 1), round(min(xs_c), 2), round(min(ys_c), 2),
               round(max(xs_c), 2), round(max(ys_c), 2))
        if sig in seen:
            duplicates += 1
            continue
        seen.add(sig)
        unique.append(c)
    contours = unique
    if duplicates:
        add("warn", "DXF_DUPLICATE_CONTOURS", f"{duplicates} duplicate stacked contour(s) removed from analysis; delete them before CAM.")

    # --- Nesting: depth 0 = outer profile (material inside), odd = pocket/cutout, even>0 = island.
    for i, c in enumerate(contours):
        probe = c["pts"][0]
        c["depth"] = sum(1 for j, o in enumerate(contours) if j != i and _point_in_polygon(probe, o["pts"]))
        c["area"] = _signed_area(c["pts"])
    for circ in circles:
        circ["depth"] = sum(1 for o in contours if _point_in_polygon(tuple(circ["center"]), o["pts"]))

    # --- Internal (material-concave) corners need a cutter-radius fillet on a CNC router/mill.
    sharp = []
    if process == "cnc" and min_tool_radius_mm > 0:
        for c in contours:
            pts, bulges, n = c["pts"], c["bulges"], len(c["pts"])
            orient = 1.0 if c["area"] > 0 else -1.0
            material_outside = c["depth"] % 2 == 1  # pocket/cutout: material surrounds the contour
            for i in range(n):
                if abs(bulges[(i - 1) % n]) > 1e-6 or abs(bulges[i]) > 1e-6:  # tangent arc/curve joins
                    continue
                a, b, d = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
                v1, v2 = (b[0] - a[0], b[1] - a[1]), (d[0] - b[0], d[1] - b[1])
                l1, l2 = math.hypot(*v1), math.hypot(*v2)
                if l1 < 1e-4 or l2 < 1e-4:
                    continue
                cross = (v1[0] * v2[1] - v1[1] * v2[0]) * orient  # >0 => convex vertex of this polygon
                turn = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))))
                if turn <= SHARP_TURN_DEG or abs(cross) < 1e-9:
                    continue
                convex = cross > 0
                if convex == material_outside:  # reflex corner of a profile, or convex corner of a pocket
                    sharp.append({"point_mm": [round(b[0], 3), round(b[1], 3)], "turn_deg": round(turn, 1),
                                  "contour": "pocket" if material_outside else "profile"})
        if sharp:
            add("warn", "DXF_SHARP_INTERNAL_CORNERS",
                f"{len(sharp)} unfilleted internal corner(s); a Ø{2 * min_tool_radius_mm:.2f} mm cutter leaves "
                f"R{min_tool_radius_mm:.2f} mm. Add fillets >= cutter radius or dogbone reliefs.")
        if min_arc_radius is not None and min_arc_radius + 1e-4 < min_tool_radius_mm:
            add("warn", "DXF_ARC_UNDER_TOOL_RADIUS",
                f"Minimum arc radius {min_arc_radius:.3f} mm < cutter radius {min_tool_radius_mm:.3f} mm "
                "(acceptable only on convex outside corners).")

    # --- Hole size: CNC holes below the cutter diameter are drilled (limit = smallest drill);
    #     thermal & abrasive cutting is limited by sheet thickness.
    drilled = []
    for circ in circles:
        d = circ["diameter_mm"]
        if circ["depth"] == 0 and contours:
            continue  # standalone circle outside every profile = a round outer profile, not a hole
        if process == "cnc":
            if d + 1e-6 < 2.0 * min_tool_radius_mm:
                drilled.append(d)
            limit, why = min_drill_mm, "smallest available drill"
        else:
            limit, why = thickness_mm * min_hole_ratio, f"{min_hole_ratio}x sheet thickness for {process}"
        if d + 1e-6 < limit:
            add("warn", "DXF_SMALL_HOLE", f"Hole Ø{d:.2f} mm at {tuple(circ['center'])} < {limit:.2f} mm ({why}).")

    if drilled:
        add("info", "DXF_DRILLED_HOLES",
            f"{len(drilled)} hole(s) below the Ø{2 * min_tool_radius_mm:.2f} mm cutter must be drilled "
            f"(sizes: {', '.join(f'Ø{v:g}' for v in sorted(set(drilled)))}); mark them as drill ops in CAM.")

    profiles = sum(1 for c in contours if c["depth"] == 0)
    if contours and profiles != 1:
        add("warn", "DXF_PROFILE_COUNT", f"{profiles} outer profiles found; expected 1 part per DXF (nesting is a CAM step).")

    sev = {f["severity"] for f in findings}
    verdict = "block" if "block" in sev else ("warn" if "warn" in sev else "pass")
    bbox = [round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)] if xs else [0.0, 0.0]
    return {
        "dxf_file": str(dxf_path),
        "dxf_version": doc.dxfversion,
        "process": process,
        "units": unit_name,
        "bounding_box_mm": bbox,
        "closed_polylines": len(contours),
        "outer_profiles": profiles,
        "pockets": sum(1 for c in contours if c["depth"] % 2 == 1),
        "open_polylines": open_polylines,
        "dangling_endpoints": dangling,
        "circle_count": len(circles),
        "drilled_hole_count": len(drilled),
        "min_hole_diameter_mm": min((c["diameter_mm"] for c in circles if c["depth"] > 0 or not contours), default=None),
        "min_arc_radius_mm": round(min_arc_radius, 4) if min_arc_radius is not None else None,
        "sharp_internal_corner_count": len(sharp),
        "sharp_internal_corners": sharp[:10],
        "zero_length_segments": zero_length,
        "duplicate_contours": duplicates,
        "verdict": verdict,
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dxf_file", type=Path)
    parser.add_argument("--process", choices=("cnc", "laser", "waterjet"), default="cnc")
    parser.add_argument("--thickness", type=float, default=3.0, help="Stock thickness in mm")
    parser.add_argument("--min-tool-radius", type=float, default=1.0, help="Smallest cutter radius in mm (cnc)")
    parser.add_argument("--min-drill", type=float, default=1.0, help="Smallest drill diameter in mm (cnc)")
    parser.add_argument("--min-hole-ratio", type=float, default=None,
                        help="Min hole diameter / thickness (default: laser 1.0, waterjet 1.5; confirm with your vendor)")
    args = parser.parse_args()
    try:
        report = audit_dxf(args.dxf_file, args.thickness, args.min_tool_radius, args.min_hole_ratio, args.process, args.min_drill)
    except (IOError, ezdxf.DXFStructureError) as exc:
        print(json.dumps({"dxf_file": str(args.dxf_file), "verdict": "error", "error": str(exc)}))
        sys.exit(1)
    print(json.dumps(report, indent=2))
    sys.exit(2 if report["verdict"] == "block" else 0)


if __name__ == "__main__":
    main()

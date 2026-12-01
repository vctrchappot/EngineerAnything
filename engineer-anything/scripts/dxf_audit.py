#!/usr/bin/env python3
"""Deterministic CNC / Laser / Waterjet DXF manufacturing auditor (ezdxf)."""
import argparse
import json
import math
import sys
from pathlib import Path

import ezdxf


INSUNITS_NAMES = {
    0: "unitless",
    1: "inches",
    2: "feet",
    4: "millimeters",
    5: "centimeters",
    6: "meters",
}


def _signed_area(pts):
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _bulge_arc_radius(p1, p2, bulge):
    if abs(bulge) < 1e-9:
        return None
    chord = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if chord < 1e-9:
        return None
    theta = 4.0 * math.atan(abs(bulge))
    return chord / (2.0 * math.sin(theta / 2.0))


def audit_dxf(dxf_path, thickness_mm=3.0, min_tool_radius_mm=1.0, min_hole_ratio=0.8):
    """Audit a 2D CNC/laser DXF for units, closed contours, hole ratios, sharp internal corners, and bounds."""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    insunits = int(doc.header.get("$INSUNITS", 0))
    unit_name = INSUNITS_NAMES.get(insunits, f"code-{insunits}")

    findings = []
    if insunits != 4:
        findings.append({
            "severity": "block" if insunits == 0 else "warn",
            "code": "DXF_UNITS",
            "message": f"DXF $INSUNITS is {insunits} ({unit_name}); 4 (millimeters) is recommended to prevent 25.4x scaling errors.",
        })

    circles = []
    polylines = []
    open_contours = 0
    zero_length_segments = 0
    sharp_corners = []
    min_arc_radius = None
    xs, ys = [], []

    for e in msp:
        etype = e.dxftype()
        if etype == "CIRCLE":
            cx, cy = float(e.dxf.center.x), float(e.dxf.center.y)
            r = float(e.dxf.radius)
            d = 2.0 * r
            circles.append({"center": [round(cx, 3), round(cy, 3)], "diameter_mm": round(d, 4)})
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])
            if d < thickness_mm * min_hole_ratio:
                findings.append({
                    "severity": "warn",
                    "code": "DXF_SMALL_HOLE",
                    "message": f"Hole Ø{d:.2f} mm < {min_hole_ratio}× thickness ({thickness_mm * min_hole_ratio:.2f} mm) at ({cx:.1f}, {cy:.1f}).",
                })
        elif etype == "LWPOLYLINE":
            raw = list(e.get_points("xyb"))
            if len(raw) < 2:
                continue
            pts = [(float(p[0]), float(p[1])) for p in raw]
            bulges = [float(p[2]) for p in raw]
            closed = bool(e.closed) or (math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4)
            if not closed:
                open_contours += 1
            if closed and len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4:
                pts = pts[:-1]
                bulges = bulges[:-1]
            for x, y in pts:
                xs.append(x)
                ys.append(y)

            n = len(pts)
            area = _signed_area(pts) if closed and n >= 3 else 0.0
            polylines.append({"vertices": n, "closed": closed, "signed_area_mm2": round(area, 3)})

            seg_count = n if closed else n - 1
            for i in range(seg_count):
                p1, p2 = pts[i], pts[(i + 1) % n]
                seg_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if seg_len < 1e-4:
                    zero_length_segments += 1
                if abs(bulges[i]) > 1e-6:
                    rad = _bulge_arc_radius(p1, p2, bulges[i])
                    if rad is not None:
                        min_arc_radius = rad if min_arc_radius is None else min(min_arc_radius, rad)

            # Check sharp corners between consecutive straight segments (both bulges == 0)
            if closed and n >= 3 and min_tool_radius_mm > 0:
                ccw = area > 0
                for i in range(n):
                    b_prev = bulges[(i - 1) % n]
                    b_curr = bulges[i]
                    if abs(b_prev) > 1e-6 or abs(b_curr) > 1e-6:
                        continue
                    p_prev, p_curr, p_next = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
                    v1 = (p_curr[0] - p_prev[0], p_curr[1] - p_prev[1])
                    v2 = (p_next[0] - p_curr[0], p_next[1] - p_curr[1])
                    l1, l2 = math.hypot(*v1), math.hypot(*v2)
                    if l1 < 1e-4 or l2 < 1e-4:
                        continue
                    cross = v1[0] * v2[1] - v1[1] * v2[0]
                    dot = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))
                    turn_deg = math.degrees(math.acos(dot))
                    # Concave turn on outer contour OR convex turn on inner pocket = internal cutter corner
                    is_concave_turn = (cross < -1e-6) if ccw else (cross > 1e-6)
                    if turn_deg > 35.0 and is_concave_turn:
                        sharp_corners.append({
                            "point_mm": [round(p_curr[0], 3), round(p_curr[1], 3)],
                            "turn_deg": round(turn_deg, 1),
                        })
        elif etype == "ARC":
            cx, cy = float(e.dxf.center.x), float(e.dxf.center.y)
            r = float(e.dxf.radius)
            min_arc_radius = r if min_arc_radius is None else min(min_arc_radius, r)
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])
        elif etype == "LINE":
            p1, p2 = e.dxf.start, e.dxf.end
            xs.extend([float(p1.x), float(p2.x)])
            ys.extend([float(p1.y), float(p2.y)])
            if math.hypot(p2.x - p1.x, p2.y - p1.y) < 1e-4:
                zero_length_segments += 1

    if open_contours > 0:
        findings.append({
            "severity": "block",
            "code": "DXF_OPEN_CONTOURS",
            "message": f"{open_contours} open LWPOLYLINE contour(s) found; CNC/laser profiles must be closed.",
        })
    if zero_length_segments > 0:
        findings.append({
            "severity": "warn",
            "code": "DXF_ZERO_LENGTH",
            "message": f"{zero_length_segments} degenerate zero-length segment(s) found.",
        })
    if sharp_corners:
        findings.append({
            "severity": "warn",
            "code": "DXF_SHARP_INTERNAL_CORNERS",
            "message": f"{len(sharp_corners)} unfilleted internal corner(s) cannot be machined with R >= {min_tool_radius_mm} mm endmill without dogbone/fillet.",
        })
    if min_arc_radius is not None and min_arc_radius + 1e-4 < min_tool_radius_mm:
        findings.append({
            "severity": "warn",
            "code": "DXF_ARC_UNDER_TOOL_RADIUS",
            "message": f"Minimum arc radius {min_arc_radius:.3f} mm < min tool radius {min_tool_radius_mm:.3f} mm.",
        })

    # Detect inner pocket contours (smaller closed contours with sharp corners)
    if len(polylines) > 1:
        outer_idx = max(range(len(polylines)), key=lambda i: abs(polylines[i]["signed_area_mm2"]))
        # Already captured via area sign; also report outer vs inner counts
    bbox = [round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)] if xs else [0.0, 0.0]

    has_block = any(f["severity"] == "block" for f in findings)
    has_warn = any(f["severity"] == "warn" for f in findings)
    verdict = "block" if has_block else ("warn" if has_warn else "pass")
    return {
        "dxf_file": str(dxf_path),
        "dxf_version": doc.dxfversion,
        "units": unit_name,
        "bounding_box_mm": bbox,
        "closed_polylines": sum(1 for p in polylines if p["closed"]),
        "open_polylines": open_contours,
        "circle_count": len(circles),
        "min_hole_diameter_mm": min((c["diameter_mm"] for c in circles), default=None),
        "min_arc_radius_mm": round(min_arc_radius, 4) if min_arc_radius is not None else None,
        "sharp_internal_corner_count": len(sharp_corners),
        "sharp_internal_corners": sharp_corners[:10],
        "zero_length_segments": zero_length_segments,
        "verdict": verdict,
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dxf_file", type=Path)
    parser.add_argument("--thickness", type=float, default=3.0, help="Stock sheet/plate thickness in mm")
    parser.add_argument("--min-tool-radius", type=float, default=1.0, help="Minimum CNC cutter radius in mm (0 for laser/waterjet)")
    parser.add_argument("--min-hole-ratio", type=float, default=0.8, help="Minimum hole diameter / thickness ratio")
    args = parser.parse_args()
    report = audit_dxf(args.dxf_file, args.thickness, args.min_tool_radius, args.min_hole_ratio)
    print(json.dumps(report, indent=2))
    if report["verdict"] == "block":
        sys.exit(2)


if __name__ == "__main__":
    main()

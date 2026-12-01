#!/usr/bin/env python3
"""Deterministic ISO 2D multi-view technical engineering drawing generator (OCCT HLR + Sections + Centerlines -> SVG)."""
import argparse
import datetime
import json
import math
import os
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from build123d import Plane, ShapeList, import_step, section


def _sample_edges(edges, samples_per_edge=18):
    """Sample projected 2D edges into polylines [(x, y), ...] in viewport XY coordinates."""
    polylines = []
    for edge in edges:
        length = edge.length
        if length < 1e-6:
            continue
        n = 2 if edge.geom_type.name == "LINE" else max(8, min(48, int(length * 1.5) + samples_per_edge))
        pts = []
        for i in range(n + 1):
            p = edge.position_at(i / n)
            pts.append((float(p.X), float(p.Y)))
        polylines.append(pts)
    return polylines


def _circumcircle(a, b, c):
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return None
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def _detect_circles(edges, min_radius=0.4, tol=0.02):
    """Find full circles (cx, cy, r) among projected edges for centerlines and hole callouts.

    OCCT HLR returns projected circles as split ELLIPSE/BSPLINE fragments, so each curved
    fragment is fitted with a circumcircle, verified at a 4th point, clustered by center and
    radius, and accepted only when the cluster covers >= ~260 degrees of arc.
    """
    clusters = []  # [cx, cy, r, covered_length]
    for edge in edges:
        if edge.geom_type.name == "LINE" or edge.length < 1e-6:
            continue
        pts = [(float(q.X), float(q.Y)) for q in (edge.position_at(t) for t in (0.0, 1 / 3, 2 / 3, 0.5))]
        fit = _circumcircle(*pts[:3])
        if fit is None:
            continue
        cx, cy, r = fit
        if r < min_radius or abs(math.hypot(pts[3][0] - cx, pts[3][1] - cy) - r) > tol * max(1.0, r):
            continue
        for cl in clusters:
            if math.hypot(cx - cl[0], cy - cl[1]) < 0.05 and abs(r - cl[2]) < 0.05:
                cl[3] += edge.length
                break
        else:
            clusters.append([cx, cy, r, edge.length])
    return [(cx, cy, r) for cx, cy, r, covered in clusters if covered >= 1.45 * math.pi * r]


ISO_5455_SCALES = (50, 20, 10, 5, 2, 1, 1 / 2, 1 / 5, 1 / 10, 1 / 20, 1 / 50, 1 / 100, 1 / 200, 1 / 500, 1 / 1000)
A3_PX_PER_MM = 1188.0 / 420.0  # SVG viewBox units per sheet millimetre


def _iso_scale(max_px_per_model_mm):
    """Largest ISO 5455 recommended scale that still fits; returns (ratio, label)."""
    limit = max_px_per_model_mm / A3_PX_PER_MM
    ratio = next((r for r in ISO_5455_SCALES if r <= limit + 1e-9), ISO_5455_SCALES[-1])
    label = f"{ratio:g}:1" if ratio >= 1 else f"1:{1 / ratio:g}"
    return ratio, label


def _through_hole_filter(part, circles, center, bb, probes=5):
    """Keep top-view circles that bound empty space (holes, counterbores, blind holes).

    Convex bosses and pads also project as full circles. A ring just inside the circle (0.85 r)
    is void at some depth for a hole, but solid at every depth for a pad, even one with a
    smaller central bore. Top-view viewport coordinates are camera-centred:
    model X = vx + centre.X, model Y = vy + centre.Y.
    """
    holes = []
    z0, z1 = float(bb.min.Z), float(bb.max.Z)
    zs = [z0 + (z1 - z0) * (k + 0.5) / probes for k in range(probes)]
    angles = [math.radians(a) for a in (0, 90, 180, 270)]
    for vx, vy, r in circles:
        X, Y = vx + float(center.X), vy + float(center.Y)
        ring = [(X + 0.85 * r * math.cos(a), Y + 0.85 * r * math.sin(a)) for a in angles]
        try:
            if any(all(not part.is_inside((px, py, z)) for px, py in ring) for z in zs):
                holes.append((vx, vy, r))
        except Exception:
            holes.append((vx, vy, r))  # undecidable -> keep (callout is reviewable, omission is not)
    return holes


def _polylines_bounds(polys):
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    if not xs:
        return 0.0, 0.0, 1.0, 1.0
    return min(xs), min(ys), max(xs), max(ys)


def _format_pts(poly, ox, oy, scale, cx, cy):
    """Map model viewport (x, y) [Y-up] to SVG (sx, sy) [Y-down] centered at (ox, oy)."""
    return " ".join(
        f"{ox + (x - cx) * scale:.2f},{oy - (y - cy) * scale:.2f}"
        for x, y in poly
    )


def _dim_line_h(x1, x2, y, label, tick_y_from):
    """Horizontal SVG dimension line with extension lines, arrows, and centered label."""
    mid = 0.5 * (x1 + x2)
    return (
        f'<g class="dim">'
        f'<line x1="{x1:.2f}" y1="{tick_y_from:.2f}" x2="{x1:.2f}" y2="{y - 4:.2f}" stroke="#475569" stroke-width="0.45"/>'
        f'<line x1="{x2:.2f}" y1="{tick_y_from:.2f}" x2="{x2:.2f}" y2="{y - 4:.2f}" stroke="#475569" stroke-width="0.45"/>'
        f'<line x1="{x1:.2f}" y1="{y:.2f}" x2="{x2:.2f}" y2="{y:.2f}" stroke="#0f172a" stroke-width="0.65" marker-start="url(#arr)" marker-end="url(#arr)"/>'
        f'<rect x="{mid - 18:.2f}" y="{y - 5.5:.2f}" width="36" height="10" fill="#ffffff"/>'
        f'<text x="{mid:.2f}" y="{y + 2.5:.2f}" text-anchor="middle" font-size="8.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(label)}</text>'
        f'</g>'
    )


def _dim_line_v(x, y1, y2, label, tick_x_from):
    """Vertical SVG dimension line with extension lines, arrows, and rotated label."""
    mid = 0.5 * (y1 + y2)
    return (
        f'<g class="dim">'
        f'<line x1="{tick_x_from:.2f}" y1="{y1:.2f}" x2="{x + 4:.2f}" y2="{y1:.2f}" stroke="#475569" stroke-width="0.45"/>'
        f'<line x1="{tick_x_from:.2f}" y1="{y2:.2f}" x2="{x + 4:.2f}" y2="{y2:.2f}" stroke="#475569" stroke-width="0.45"/>'
        f'<line x1="{x:.2f}" y1="{y1:.2f}" x2="{x:.2f}" y2="{y2:.2f}" stroke="#0f172a" stroke-width="0.65" marker-start="url(#arr)" marker-end="url(#arr)"/>'
        f'<rect x="{x - 6:.2f}" y="{mid - 16:.2f}" width="12" height="32" fill="#ffffff"/>'
        f'<text x="{x + 2.5:.2f}" y="{mid:.2f}" text-anchor="middle" font-size="8.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a" transform="rotate(-90 {x + 2.5:.2f} {mid:.2f})">{escape(label)}</text>'
        f'</g>'
    )


def _centerline_cross(sx, sy, r_px):
    """ISO dash-dot centerlines crossing a projected circle center."""
    ext = max(r_px + 5.0, 9.0)
    return (
        f'<g class="centerline">'
        f'<line x1="{sx - ext:.2f}" y1="{sy:.2f}" x2="{sx + ext:.2f}" y2="{sy:.2f}" '
        f'stroke="#dc2626" stroke-width="0.45" stroke-dasharray="6,2,1.5,2"/>'
        f'<line x1="{sx:.2f}" y1="{sy - ext:.2f}" x2="{sx:.2f}" y2="{sy + ext:.2f}" '
        f'stroke="#dc2626" stroke-width="0.45" stroke-dasharray="6,2,1.5,2"/>'
        f'</g>'
    )


def _extract_section_loops(part, axis, pos):
    """Slice a build123d solid with an axis-aligned cutting plane and return 2D hatched face paths [(outer, [holes]), ...]."""
    axis = axis.upper()
    if axis == "X":
        plane = Plane(origin=(pos, 0.0, 0.0), x_dir=(0.0, 1.0, 0.0), z_dir=(1.0, 0.0, 0.0))
        proj = lambda p: (float(p.Y), float(p.Z))
    elif axis == "Y":
        plane = Plane(origin=(0.0, pos, 0.0), x_dir=(1.0, 0.0, 0.0), z_dir=(0.0, -1.0, 0.0))
        proj = lambda p: (float(p.X), float(p.Z))
    elif axis == "Z":
        plane = Plane(origin=(0.0, 0.0, pos), x_dir=(1.0, 0.0, 0.0), z_dir=(0.0, 0.0, 1.0))
        proj = lambda p: (float(p.X), float(p.Y))
    else:
        raise ValueError(f"Unsupported section axis {axis!r}; expected X, Y, or Z")

    sec = section(part, section_by=plane)
    faces = sec.faces() if hasattr(sec, "faces") else ShapeList()
    loops = []
    for face in faces:
        def _wire_pts(wire):
            pts = []
            for e in wire.edges():
                n = 2 if e.geom_type.name == "LINE" else max(10, min(40, int(e.length * 1.5) + 10))
                for i in range(n):
                    pts.append(proj(e.position_at(i / n)))
            return pts

        outer = _wire_pts(face.outer_wire())
        inners = [_wire_pts(w) for w in face.inner_wires()]
        if len(outer) >= 3:
            loops.append((outer, sorted(inners, key=lambda h: (round(min(q[0] for q in h), 4), round(min(q[1] for q in h), 4)))))
    # OCCT returns section faces in run-dependent order; sort for byte-identical SVG output.
    loops.sort(key=lambda lp: (round(min(q[0] for q in lp[0]), 4), round(min(q[1] for q in lp[0]), 4)))
    return loops


def _section_path_d(outer, inners, ox, oy, sc, cx, cy):
    """Build an SVG compound path (evenodd fill rule) for a hatched cross-section face with inner holes."""
    def _ring(pts):
        coords = [f"{ox + (x - cx) * sc:.2f},{oy - (y - cy) * sc:.2f}" for x, y in pts]
        return "M " + " L ".join(coords) + " Z"

    parts = [_ring(outer)] + [_ring(hole) for hole in inners if len(hole) >= 3]
    return " ".join(parts)


def generate_iso_drawing(
    part,
    output_svg,
    title="Engineering Part",
    part_number="EA-001",
    revision="1.0.0",
    material="6061-T6 / PETG",
    tolerance="ISO 2768-mK",
    density_g_cm3=None,
    projection="third",
    section_plane=None,
    notes=None,
    auto_holes=True,
    drawing_date=None,
):
    """Project a build123d Part into an A3 ISO technical drawing SVG with HLR, centerlines, optional hatched section & title block."""
    bb = part.bounding_box()
    sx, sy, sz = float(bb.size.X), float(bb.size.Y), float(bb.size.Z)
    vol_mm3 = float(part.volume)
    mass_str = f"{vol_mm3 * density_g_cm3 / 1000.0:.1f} g" if density_g_cm3 else f"{vol_mm3:.1f} mm³"
    dist = max(sx, sy, sz, 10.0) * 5.0
    center = bb.center()

    # Optional hatched cross-section replaces Right view with SECTION A-A
    section_loops = []
    section_axis = None
    section_pos = None
    if section_plane is not None:
        section_axis, section_pos = section_plane[0].upper(), float(section_plane[1])
        section_loops = _extract_section_loops(part, section_axis, section_pos)

    side_label = f"SECTION A-A ({section_axis}={section_pos:g})" if section_loops else None
    if projection.lower() == "first":
        # ISO E (first-angle): plan view BELOW the front view, view-from-left placed to its RIGHT.
        view_defs = [
            ("top", "TOP VIEW (XY)", (center.X, center.Y, center.Z + dist), (0, 1, 0), (310, 565), (420, 250), True),
            ("front", "FRONT VIEW (XZ)", (center.X, center.Y - dist, center.Z), (0, 0, 1), (310, 225), (420, 275), True),
            ("side", side_label or "LEFT VIEW (YZ)", (center.X - dist, center.Y, center.Z), (0, 0, 1), (825, 225), (380, 275), True),
            ("iso", "ISOMETRIC VIEW", (center.X + dist, center.Y - dist, center.Z + dist * 0.85), (0, 0, 1), (825, 550), (420, 240), False),
        ]
    else:
        # ISO A / ASME (third-angle): plan view ABOVE the front view, right view to its RIGHT.
        view_defs = [
            ("top", "TOP VIEW (XY)", (center.X, center.Y, center.Z + dist), (0, 1, 0), (310, 225), (420, 275), True),
            ("front", "FRONT VIEW (XZ)", (center.X, center.Y - dist, center.Z), (0, 0, 1), (310, 565), (420, 250), True),
            ("side", side_label or "RIGHT VIEW (YZ)", (center.X + dist, center.Y, center.Z), (0, 0, 1), (825, 550), (380, 240), True),
            ("iso", "ISOMETRIC VIEW", (center.X + dist, center.Y - dist, center.Z + dist * 0.85), (0, 0, 1), (825, 225), (420, 295), False),
        ]

    projected = []
    ortho_scales = []
    all_detected_holes = []
    for role, label, origin, up, pos_xy, box_wh, is_ortho in view_defs:
        if role == "side" and section_loops:
            sec_polys = [outer for outer, _ in section_loops] + [h for _, inners in section_loops for h in inners]
            x0, y0, x1, y1 = _polylines_bounds(sec_polys)
            w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
            fit_scale = min((box_wh[0] * 0.72) / w, (box_wh[1] * 0.72) / h)
            ortho_scales.append(fit_scale)
            projected.append((role, label, [], [], [], (x0, y0, x1, y1), pos_xy, fit_scale, True, True))
            continue

        # look_at must be the bbox centre used for the camera origins; build123d defaults to the centre
        # of mass, which tilts the 'orthographic' views of asymmetric parts.
        vis_edges, hid_edges = part.project_to_viewport(origin, viewport_up=up, look_at=(center.X, center.Y, center.Z))
        vis_polys = _sample_edges(vis_edges)
        hid_polys = _sample_edges(hid_edges) if is_ortho else []
        circles = _detect_circles(vis_edges) if is_ortho else []
        if is_ortho:
            all_detected_holes.extend(round(2.0 * r, 2) for _, _, r in circles)
        x0, y0, x1, y1 = _polylines_bounds(vis_polys + hid_polys)
        w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
        fit_scale = min((box_wh[0] * 0.72) / w, (box_wh[1] * 0.72) / h)
        if is_ortho:
            ortho_scales.append(fit_scale)
        projected.append((role, label, vis_polys, hid_polys, circles, (x0, y0, x1, y1), pos_xy, fit_scale, is_ortho, False))

    scale_ratio, scale_label = _iso_scale(min(ortho_scales) if ortho_scales else A3_PX_PER_MM)
    uniform_ortho_scale = scale_ratio * A3_PX_PER_MM  # orthographic views are true to the stated scale

    svg_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="1188" height="840" viewBox="0 0 1188 840">',
        '<defs>'
        '<marker id="arr" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#0f172a"/></marker>'
        '<pattern id="hatch45" width="7" height="7" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">'
        '<line x1="0" y1="0" x2="0" y2="7" stroke="#334155" stroke-width="0.7"/>'
        '</pattern>'
        '</defs>',
        '<rect x="0" y="0" width="1188" height="840" fill="#ffffff"/>',
        # Outer ISO 5457 frame & zone grid border
        '<rect x="18" y="18" width="1152" height="804" fill="none" stroke="#0f172a" stroke-width="1.6"/>',
        '<rect x="34" y="34" width="1120" height="772" fill="none" stroke="#0f172a" stroke-width="0.9"/>',
    ]

    # ISO zone labels (1..5 horizontal, A..D vertical)
    for col in range(5):
        zx = 34 + (col + 0.5) * (1120 / 5)
        svg_parts.append(f'<text x="{zx:.1f}" y="29" text-anchor="middle" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">{col + 1}</text>')
        svg_parts.append(f'<text x="{zx:.1f}" y="817" text-anchor="middle" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">{col + 1}</text>')
        if col > 0:
            tick_x = 34 + col * (1120 / 5)
            svg_parts.append(f'<line x1="{tick_x:.1f}" y1="18" x2="{tick_x:.1f}" y2="34" stroke="#0f172a" stroke-width="0.7"/>')
            svg_parts.append(f'<line x1="{tick_x:.1f}" y1="806" x2="{tick_x:.1f}" y2="822" stroke="#0f172a" stroke-width="0.7"/>')
    for row, letter in enumerate(("A", "B", "C", "D")):
        zy = 34 + (row + 0.5) * (772 / 4)
        svg_parts.append(f'<text x="26" y="{zy + 3:.1f}" text-anchor="middle" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">{letter}</text>')
        svg_parts.append(f'<text x="1162" y="{zy + 3:.1f}" text-anchor="middle" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">{letter}</text>')
        if row > 0:
            tick_y = 34 + row * (772 / 4)
            svg_parts.append(f'<line x1="18" y1="{tick_y:.1f}" x2="34" y2="{tick_y:.1f}" stroke="#0f172a" stroke-width="0.7"/>')
            svg_parts.append(f'<line x1="1154" y1="{tick_y:.1f}" x2="1170" y2="{tick_y:.1f}" stroke="#0f172a" stroke-width="0.7"/>')

    # Quadrant guide lines
    svg_parts.append('<line x1="585" y1="34" x2="585" y2="695" stroke="#e2e8f0" stroke-width="0.7" stroke-dasharray="4,4"/>')
    svg_parts.append('<line x1="34" y1="398" x2="1154" y2="398" stroke="#e2e8f0" stroke-width="0.7" stroke-dasharray="4,4"/>')

    total_vis = total_hid = total_centerlines = 0
    hole_callouts = []
    for idx, (role, label, vis_polys, hid_polys, circles, (x0, y0, x1, y1), (ox, oy), fit_scale, is_ortho, is_section) in enumerate(projected):
        sc = uniform_ortho_scale if is_ortho else fit_scale
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        total_vis += len(vis_polys)
        total_hid += len(hid_polys)

        svg_parts.append(f'<g id="view-{idx}">')
        if is_section:
            for outer, inners in section_loops:
                d_str = _section_path_d(outer, inners, ox, oy, sc, cx, cy)
                svg_parts.append(
                    f'<path d="{d_str}" fill="url(#hatch45)" fill-rule="evenodd" '
                    f'stroke="#0f172a" stroke-width="1.35" stroke-linejoin="round"/>'
                )
        else:
            for poly in hid_polys:
                svg_parts.append(
                    f'<polyline points="{_format_pts(poly, ox, oy, sc, cx, cy)}" '
                    f'fill="none" stroke="#64748b" stroke-width="0.65" stroke-dasharray="3.5,2.5"/>'
                )
            for poly in vis_polys:
                svg_parts.append(
                    f'<polyline points="{_format_pts(poly, ox, oy, sc, cx, cy)}" '
                    f'fill="none" stroke="#0f172a" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"/>'
                )
            for ccx, ccy, rr in circles:
                scx = ox + (ccx - cx) * sc
                scy = oy - (ccy - cy) * sc
                svg_parts.append(_centerline_cross(scx, scy, rr * sc))
                total_centerlines += 1

        # Draw cutting plane line A-A on Top View when a Y or X section is active
        bw, bh = (x1 - x0) * sc, (y1 - y0) * sc
        sx1, sx2 = ox - bw / 2.0, ox + bw / 2.0
        sy1, sy2 = oy - bh / 2.0, oy + bh / 2.0
        if role == "top" and section_loops and section_axis in ("X", "Y"):
            if section_axis == "Y":
                cy_sec = oy - ((section_pos - center.Y) - cy) * sc  # viewport frame is camera-centred
                svg_parts.append(
                    f'<g class="cut-plane">'
                    f'<line x1="{sx1 - 24:.2f}" y1="{cy_sec:.2f}" x2="{sx2 + 44:.2f}" y2="{cy_sec:.2f}" '
                    f'stroke="#b91c1c" stroke-width="1.2" stroke-dasharray="10,3,2,3"/>'
                    f'<text x="{sx1 - 30:.2f}" y="{cy_sec - 5:.2f}" font-size="10" font-weight="bold" fill="#b91c1c">A</text>'
                    f'<text x="{sx2 + 38:.2f}" y="{cy_sec - 5:.2f}" font-size="10" font-weight="bold" fill="#b91c1c">A</text>'
                    f'</g>'
                )
            elif section_axis == "X":
                cx_sec = ox + ((section_pos - center.X) - cx) * sc
                svg_parts.append(
                    f'<g class="cut-plane">'
                    f'<line x1="{cx_sec:.2f}" y1="{sy1 - 22:.2f}" x2="{cx_sec:.2f}" y2="{sy2 + 22:.2f}" '
                    f'stroke="#b91c1c" stroke-width="1.2" stroke-dasharray="10,3,2,3"/>'
                    f'<text x="{cx_sec + 5:.2f}" y="{sy1 - 18:.2f}" font-size="10" font-weight="bold" fill="#b91c1c">A</text>'
                    f'<text x="{cx_sec + 5:.2f}" y="{sy2 + 22:.2f}" font-size="10" font-weight="bold" fill="#b91c1c">A</text>'
                    f'</g>'
                )

        if role == "top":  # TOP VIEW: width X, depth Y
            svg_parts.append(_dim_line_h(sx1, sx2, sy1 - 20, f"{sx:.2f}", sy1 - 3))
            svg_parts.append(_dim_line_v(sx2 + 22, sy1, sy2, f"{sy:.2f}", sx2 + 3))
            holes = _through_hole_filter(part, circles, center, bb) if auto_holes else []
            if holes:
                circles = holes
                diam_counts = Counter(round(2.0 * r, 2) for _, _, r in circles)  # visible top-view holes
                # Annotate up to 4 hole groups; each leader starts on the hole edge nearest its label side.
                side_count = {"left": 0, "right": 0}
                for diam, cnt in sorted(diam_counts.items())[:4]:
                    group = [c for c in circles if round(2.0 * c[2], 2) == diam]
                    left_hole = min(group, key=lambda c: c[0])
                    right_hole = max(group, key=lambda c: c[0])
                    side = "left" if (left_hole[0] - x0) <= (x1 - right_hole[0]) else "right"
                    hcx, hcy, hr = left_hole if side == "left" else right_hole
                    hx, hy, hr_px = ox + (hcx - cx) * sc, oy - (hcy - cy) * sc, hr * sc
                    slot = side_count[side]
                    side_count[side] += 1
                    ly = sy1 + 14 + slot * 18
                    lx = sx1 - 14 if side == "left" else sx2 + 58
                    ang = math.atan2(ly - hy, lx - hx)
                    ex, ey = hx + hr_px * math.cos(ang), hy + hr_px * math.sin(ang)
                    shelf = lx - 48 if side == "left" else lx + 48
                    lbl = f"{cnt}x Ø{diam:.2f}" if cnt > 1 else f"Ø{diam:.2f}"
                    hole_callouts.append(lbl)
                    anchor, tx_lbl = ("end", shelf - 2) if side == "left" else ("start", shelf + 2)
                    svg_parts.append(
                        f'<g class="hole-callout">'
                        f'<polyline points="{ex:.2f},{ey:.2f} {lx:.2f},{ly:.2f} {shelf:.2f},{ly:.2f}" '
                        f'fill="none" stroke="#0f172a" stroke-width="0.6" marker-start="url(#arr)"/>'
                        f'<text x="{tx_lbl:.2f}" y="{ly + 2.5:.2f}" text-anchor="{anchor}" font-size="8.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(lbl)}</text>'
                        f'</g>'
                    )
        elif role == "front":  # FRONT VIEW: height Z
            svg_parts.append(_dim_line_v(sx2 + 22, sy1, sy2, f"{sz:.2f}", sx2 + 3))
        elif role == "side":  # SIDE / SECTION VIEW: width/height
            svg_parts.append(_dim_line_h(sx1, sx2, sy1 - 20, f"{(x1 - x0):.2f}", sy1 - 3))
            svg_parts.append(_dim_line_v(sx2 + 22, sy1, sy2, f"{(y1 - y0):.2f}", sx2 + 3))

        svg_parts.append(
            f'<text x="{ox:.1f}" y="{sy2 + 22:.1f}" text-anchor="middle" font-size="9.5" '
            f'font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#334155">{escape(label)}</text>'
        )
        svg_parts.append('</g>')

    # Engineering notes block (bottom-left)
    default_notes = [
        "1. ALL DIMENSIONS IN MILLIMETERS UNLESS NOTED.",
        f"2. GENERAL TOLERANCE: {tolerance}.",
        "3. BREAK ALL SHARP EDGES 0.3 x 45°; DEBURR CLEANLY.",
    ]
    note_lines = list(notes) if notes else default_notes
    nx, ny = 46, 718
    svg_parts.append('<g id="notes-block">')
    svg_parts.append(f'<text x="{nx}" y="{ny}" font-size="8.5" font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">ENGINEERING NOTES:</text>')
    for i, line in enumerate(note_lines[:5]):
        svg_parts.append(f'<text x="{nx}" y="{ny + 14 + i * 12}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#334155">{escape(line)}</text>')
    svg_parts.append('</g>')

    # ISO Title block (bottom-right)
    tx, ty, tw, th = 674, 696, 480, 110
    today = drawing_date or _default_date()
    proj_symbol = (
        # First-angle: trapezoid left, concentric circles right
        f'<polygon points="{tx + 14},{ty + 81} {tx + 36},{ty + 86} {tx + 36},{ty + 96} {tx + 14},{ty + 101}" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
        f'<circle cx="{tx + 56}" cy="{ty + 91}" r="10" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
        f'<circle cx="{tx + 56}" cy="{ty + 91}" r="5" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
        if projection.lower() == "first"
        else
        # Third-angle: concentric circles left, trapezoid right
        f'<circle cx="{tx + 28}" cy="{ty + 91}" r="10" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
        f'<circle cx="{tx + 28}" cy="{ty + 91}" r="5" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
        f'<polygon points="{tx + 46},{ty + 86} {tx + 68},{ty + 81} {tx + 68},{ty + 101} {tx + 46},{ty + 96}" fill="none" stroke="#0f172a" stroke-width="0.9"/>'
    )
    svg_parts.extend([
        '<g id="title-block">',
        f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" fill="#f8fafc" stroke="#0f172a" stroke-width="1.2"/>',
        f'<line x1="{tx}" y1="{ty + 34}" x2="{tx + tw}" y2="{ty + 34}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx}" y1="{ty + 72}" x2="{tx + tw}" y2="{ty + 72}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx + 240}" y1="{ty + 34}" x2="{tx + 240}" y2="{ty + th}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx + 360}" y1="{ty + 34}" x2="{tx + 360}" y2="{ty + th}" stroke="#0f172a" stroke-width="0.9"/>',
        proj_symbol,
        f'<text x="{tx + 12}" y="{ty + 22}" font-size="13" font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(title)}</text>',
        f'<text x="{tx + 12}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">MATERIAL</text>',
        f'<text x="{tx + 12}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(material)}</text>',
        f'<text x="{tx + 248}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">PART NO. / REV</text>',
        f'<text x="{tx + 248}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(part_number)} / {escape(revision)}</text>',
        f'<text x="{tx + 368}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">MASS / VOL</text>',
        f'<text x="{tx + 368}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(mass_str)}</text>',
        f'<text x="{tx + 84}" y="{ty + 87}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">GENERAL TOLERANCE</text>',
        f'<text x="{tx + 84}" y="{ty + 101}" font-size="9.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(tolerance)} (MM)</text>',
        f'<text x="{tx + 248}" y="{ty + 87}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">SCALE ({projection.upper()}-ANGLE)</text>',
        f'<text x="{tx + 248}" y="{ty + 101}" font-size="9.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(scale_label)} (A3)</text>',
        f'<text x="{tx + 368}" y="{ty + 87}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">DATE</text>',
        f'<text x="{tx + 368}" y="{ty + 101}" font-size="9.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{today}</text>',
        '</g>',
        '</svg>',
    ])

    out_path = Path(output_svg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(svg_parts) + "\n", encoding="utf-8")
    return {
        "svg_file": str(out_path),
        "dimensions_mm": [round(sx, 4), round(sy, 4), round(sz, 4)],
        "views": [v[1] for v in view_defs],
        "visible_edge_count": total_vis,
        "hidden_edge_count": total_hid,
        "centerline_count": total_centerlines,
        "hole_callouts": hole_callouts,
        "section_face_count": len(section_loops),
        "projection": projection,
        "scale": scale_label,
        "scale_ratio": scale_ratio,
        "hole_count": sum(int(n) for n in (lbl.split("x ")[0] if "x " in lbl else 1 for lbl in hole_callouts)),
        "tolerance": tolerance,
    }


def _default_date():
    """Honour SOURCE_DATE_EPOCH so that rebuilt drawings are byte-identical."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return datetime.datetime.fromtimestamp(int(epoch), tz=datetime.timezone.utc).date().isoformat()
    return datetime.date.today().isoformat()


def _parse_section_arg(spec):
    if not spec:
        return None
    if "=" not in spec:
        raise ValueError("Section plane must be AXIS=VALUE, e.g. Y=0 or X=15")
    axis, val = spec.split("=", 1)
    return (axis.strip().upper(), float(val))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step_file", type=Path, help="Input STEP file")
    parser.add_argument("output_svg", type=Path, help="Output 2D ISO SVG drawing")
    parser.add_argument("--title", default="Engineering Part")
    parser.add_argument("--part-number", default="EA-001")
    parser.add_argument("--revision", default="1.0.0")
    parser.add_argument("--material", default="6061-T6 Aluminum")
    parser.add_argument("--tolerance", default="ISO 2768-mK")
    parser.add_argument("--density", type=float, help="Material density in g/cm3 for mass calculation")
    parser.add_argument("--projection", choices=("third", "first"), default="third")
    parser.add_argument("--section", help="Optional cross-section plane AXIS=POS (e.g. Y=0) replacing Right view with hatched Section A-A")
    parser.add_argument("--note", action="append", help="Custom engineering note line (repeatable)")
    parser.add_argument("--date", help="Drawing date (YYYY-MM-DD); defaults to SOURCE_DATE_EPOCH or today")
    parser.add_argument("--no-auto-holes", action="store_true", help="Disable automatic hole diameter leader callouts")
    args = parser.parse_args()
    part = import_step(args.step_file)
    res = generate_iso_drawing(
        part, args.output_svg,
        title=args.title, part_number=args.part_number,
        revision=args.revision, material=args.material,
        tolerance=args.tolerance, density_g_cm3=args.density,
        projection=args.projection,
        section_plane=_parse_section_arg(args.section),
        notes=args.note,
        auto_holes=not args.no_auto_holes,
        drawing_date=args.date,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

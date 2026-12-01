#!/usr/bin/env python3
"""Deterministic ISO 2D multi-view technical engineering drawing generator (OCCT HLR -> SVG)."""
import argparse
import datetime
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from build123d import import_step


def _sample_edges(edges, samples_per_edge=18):
    """Sample projected 2D edges into polylines [(x, y), ...] in viewport XY coordinates."""
    polylines = []
    for edge in edges:
        length = edge.length
        if length < 1e-6:
            continue
        # Straight line needs only endpoints; curved edge gets smooth polyline samples
        n = 2 if edge.geom_type.name == "LINE" else max(8, min(48, int(length * 1.5) + samples_per_edge))
        pts = []
        for i in range(n + 1):
            p = edge.position_at(i / n)
            pts.append((float(p.X), float(p.Y)))
        polylines.append(pts)
    return polylines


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
        f'<rect x="{mid - 16:.2f}" y="{y - 5.5:.2f}" width="32" height="10" fill="#ffffff"/>'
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
        f'<rect x="{x - 6:.2f}" y="{mid - 14:.2f}" width="12" height="28" fill="#ffffff"/>'
        f'<text x="{x + 2.5:.2f}" y="{mid:.2f}" text-anchor="middle" font-size="8.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a" transform="rotate(-90 {x + 2.5:.2f} {mid:.2f})">{escape(label)}</text>'
        f'</g>'
    )


def generate_iso_drawing(
    part,
    output_svg,
    title="Engineering Part",
    part_number="EA-001",
    revision="1.0.0",
    material="6061-T6 / PETG",
    tolerance="ISO 2768-mK",
    density_g_cm3=None,
):
    """Project a build123d Part into a 4-view ISO technical drawing SVG (A3 landscape 1188x840 px)."""
    bb = part.bounding_box()
    sx, sy, sz = float(bb.size.X), float(bb.size.Y), float(bb.size.Z)
    vol_mm3 = float(part.volume)
    mass_str = f"{vol_mm3 * density_g_cm3 / 1000.0:.1f} g" if density_g_cm3 else f"{vol_mm3:.1f} mm³"
    dist = max(sx, sy, sz, 10.0) * 5.0
    center = bb.center()

    view_defs = [
        ("TOP VIEW (XY)", (center.X, center.Y, center.Z + dist), (0, 1, 0), (310, 235), (420, 290), True),
        ("FRONT VIEW (XZ)", (center.X, center.Y - dist, center.Z), (0, 0, 1), (310, 585), (420, 260), True),
        ("RIGHT VIEW (YZ)", (center.X + dist, center.Y, center.Z), (0, 0, 1), (825, 585), (380, 260), True),
        ("ISOMETRIC VIEW", (center.X + dist, center.Y - dist, center.Z + dist * 0.85), (0, 0, 1), (825, 235), (420, 310), False),
    ]

    projected = []
    # Compute one uniform orthographic scale across TOP/FRONT/RIGHT so views align cleanly
    ortho_scales = []
    for label, origin, up, pos_xy, box_wh, is_ortho in view_defs:
        vis_edges, hid_edges = part.project_to_viewport(origin, viewport_up=up)
        vis_polys = _sample_edges(vis_edges)
        hid_polys = _sample_edges(hid_edges) if is_ortho else []
        x0, y0, x1, y1 = _polylines_bounds(vis_polys + hid_polys)
        w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
        fit_scale = min((box_wh[0] * 0.72) / w, (box_wh[1] * 0.72) / h)
        if is_ortho:
            ortho_scales.append(fit_scale)
        projected.append((label, vis_polys, hid_polys, (x0, y0, x1, y1), pos_xy, fit_scale, is_ortho))

    uniform_ortho_scale = min(ortho_scales) if ortho_scales else 1.0
    # Human-readable scale ratio (e.g. 1:1, 2:1, 1:2) based on 1 mm ~= 2.8346 SVG px
    mm_scale = uniform_ortho_scale / 2.8346
    scale_label = f"{mm_scale:.2f}:1" if mm_scale >= 1.0 else f"1:{(1.0 / mm_scale):.2f}"

    svg_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="1188" height="840" viewBox="0 0 1188 840">',
        '<defs><marker id="arr" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#0f172a"/></marker></defs>',
        '<rect x="0" y="0" width="1188" height="840" fill="#ffffff"/>',
        # Outer ISO sheet frame & zone ticks
        '<rect x="24" y="24" width="1140" height="792" fill="none" stroke="#0f172a" stroke-width="1.6"/>',
        '<rect x="34" y="34" width="1120" height="772" fill="none" stroke="#0f172a" stroke-width="0.8"/>',
    ]

    # Subtle quadrant guide lines separating views
    svg_parts.append('<line x1="585" y1="34" x2="585" y2="695" stroke="#e2e8f0" stroke-width="0.7" stroke-dasharray="4,4"/>')
    svg_parts.append('<line x1="34" y1="415" x2="1154" y2="415" stroke="#e2e8f0" stroke-width="0.7" stroke-dasharray="4,4"/>')

    total_vis = total_hid = 0
    for idx, (label, vis_polys, hid_polys, (x0, y0, x1, y1), (ox, oy), fit_scale, is_ortho) in enumerate(projected):
        sc = uniform_ortho_scale if is_ortho else fit_scale
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        total_vis += len(vis_polys)
        total_hid += len(hid_polys)

        svg_parts.append(f'<g id="view-{idx}">')
        # Hidden dashed lines first
        for poly in hid_polys:
            svg_parts.append(
                f'<polyline points="{_format_pts(poly, ox, oy, sc, cx, cy)}" '
                f'fill="none" stroke="#64748b" stroke-width="0.65" stroke-dasharray="3.5,2.5"/>'
            )
        # Visible solid contours
        for poly in vis_polys:
            svg_parts.append(
                f'<polyline points="{_format_pts(poly, ox, oy, sc, cx, cy)}" '
                f'fill="none" stroke="#0f172a" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"/>'
            )

        # Bounding box in SVG coords for dimension callouts
        bw, bh = (x1 - x0) * sc, (y1 - y0) * sc
        sx1, sx2 = ox - bw / 2.0, ox + bw / 2.0
        sy1, sy2 = oy - bh / 2.0, oy + bh / 2.0
        if idx == 0:  # TOP VIEW: width X, depth Y
            svg_parts.append(_dim_line_h(sx1, sx2, sy1 - 20, f"{sx:.2f}", sy1 - 3))
            svg_parts.append(_dim_line_v(sx2 + 22, sy1, sy2, f"{sy:.2f}", sx2 + 3))
        elif idx == 1:  # FRONT VIEW: height Z
            svg_parts.append(_dim_line_v(sx2 + 22, sy1, sy2, f"{sz:.2f}", sx2 + 3))
        elif idx == 2:  # RIGHT VIEW: depth Y
            svg_parts.append(_dim_line_h(sx1, sx2, sy1 - 20, f"{sy:.2f}", sy1 - 3))

        svg_parts.append(
            f'<text x="{ox:.1f}" y="{sy2 + 24:.1f}" text-anchor="middle" font-size="9.5" '
            f'font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#334155">{escape(label)}</text>'
        )
        svg_parts.append('</g>')

    # ISO Title block (bottom-right)
    tx, ty, tw, th = 674, 696, 480, 110
    today = datetime.date.today().isoformat()
    svg_parts.extend([
        f'<g id="title-block">',
        f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" fill="#f8fafc" stroke="#0f172a" stroke-width="1.2"/>',
        f'<line x1="{tx}" y1="{ty + 34}" x2="{tx + tw}" y2="{ty + 34}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx}" y1="{ty + 72}" x2="{tx + tw}" y2="{ty + 72}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx + 240}" y1="{ty + 34}" x2="{tx + 240}" y2="{ty + th}" stroke="#0f172a" stroke-width="0.9"/>',
        f'<line x1="{tx + 360}" y1="{ty + 34}" x2="{tx + 360}" y2="{ty + th}" stroke="#0f172a" stroke-width="0.9"/>',
        # Third-angle projection symbol (left side of bottom row)
        f'<circle cx="{tx + 28}" cy="{ty + 91}" r="10" fill="none" stroke="#0f172a" stroke-width="0.9"/>',
        f'<circle cx="{tx + 28}" cy="{ty + 91}" r="5" fill="none" stroke="#0f172a" stroke-width="0.9"/>',
        f'<polygon points="{tx + 46},{ty + 86} {tx + 68},{ty + 81} {tx + 68},{ty + 101} {tx + 46},{ty + 96}" fill="none" stroke="#0f172a" stroke-width="0.9"/>',
        # Title block text
        f'<text x="{tx + 12}" y="{ty + 22}" font-size="13" font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(title)}</text>',
        f'<text x="{tx + 12}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">MATERIAL</text>',
        f'<text x="{tx + 12}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(material)}</text>',
        f'<text x="{tx + 248}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">PART NO. / REV</text>',
        f'<text x="{tx + 248}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(part_number)} / {escape(revision)}</text>',
        f'<text x="{tx + 368}" y="{ty + 49}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">MASS / VOL</text>',
        f'<text x="{tx + 368}" y="{ty + 64}" font-size="10" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(mass_str)}</text>',
        f'<text x="{tx + 84}" y="{ty + 87}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">GENERAL TOLERANCE</text>',
        f'<text x="{tx + 84}" y="{ty + 101}" font-size="9.5" font-family="Helvetica, Arial, sans-serif" fill="#0f172a">{escape(tolerance)} (UNITS: MM)</text>',
        f'<text x="{tx + 248}" y="{ty + 87}" font-size="8" font-family="Helvetica, Arial, sans-serif" fill="#475569">SCALE</text>',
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
        "views": [v[0] for v in view_defs],
        "visible_edge_count": total_vis,
        "hidden_edge_count": total_hid,
        "scale": scale_label,
        "tolerance": tolerance,
    }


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
    args = parser.parse_args()
    part = import_step(args.step_file)
    res = generate_iso_drawing(
        part, args.output_svg,
        title=args.title, part_number=args.part_number,
        revision=args.revision, material=args.material,
        tolerance=args.tolerance, density_g_cm3=args.density,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

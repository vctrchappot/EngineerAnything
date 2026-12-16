"""Grader for fdm-cable-clip. Probes the delivered STEP solid at fixed points of the binding coordinate system."""
from __future__ import annotations

import re
from pathlib import Path

from bench import geom
from bench.grading import Report, read_json, text_of

HOLES = (-15.0, 15.0)
CABLE_Z = 9.0


def _hole_radius(shape, cx: float, z: float = 0.3) -> float | None:
    """Distance from the screw axis to the first material point along +x/-x (min of both)."""
    found = []
    for sign in (1, -1):
        r = 0.0
        while r < 6.0:
            if geom.inside(shape, cx + sign * r, 0.0, z):
                found.append(r)
                break
            r += 0.02
    return min(found) if found else None


def _free_width(shape, z: float, y: float = 0.0, limit: float = 25.0) -> float:
    """Width of the free x-interval around x=0 at height z (limit*2 if unbounded on a side)."""
    if geom.inside(shape, 0.0, y, z):
        return 0.0
    width = 0.0
    for sign in (1, -1):
        x = 0.0
        while x < limit and not geom.inside(shape, sign * x, y, z):
            x += 0.05
        width += x
    return width


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    step, stl, res, readme = out / "clip.step", out / "clip.stl", out / "result.json", out / "README.md"
    for p in (step, stl, res, readme):
        rep.add(f"file:{p.name}", p.exists(), 0.5, "deliverables")
    if not step.exists():
        rep.add("step:loadable", False, 3, "spec", "clip.step missing")
        return rep.to_dict()

    shape = geom.load_step(step)
    sol = geom.solids(shape)
    rep.add("step:single_solid", len(sol) == 1, 1, "spec", f"{len(sol)} solids")
    if not sol:
        return rep.to_dict()
    vol = sum(s.volume for s in sol)
    rep.measured["volume_mm3"] = round(vol, 1)
    (x0, y0, z0), (x1, y1, z1) = geom.bbox(shape)
    rep.measured["bbox"] = [round(v, 2) for v in (x0, y0, z0, x1, y1, z1)]

    if stl.exists():
        info = geom.stl_info(stl)
        rep.measured["stl"] = info
        rep.add("stl:watertight_single_body", info["watertight"] and info["bodies"] == 1, 1, "spec", str(info))
        if info["volume_mm3"]:
            rep.add("stl:matches_step", abs(info["volume_mm3"] - vol) / vol < 0.02, 0.5, "spec",
                    f"stl {info['volume_mm3']:.0f} vs step {vol:.0f}")

    rep.add("frame:z_ge_0", z0 > -0.05, 1, "spec", f"zmin={z0:.3f}")
    rep.add("frame:fits_build_volume", max(x1 - x0, y1 - y0, z1 - z0) <= 180, 0.5, "spec")
    rep.add("frame:width_y_12", abs(y0 + 6) < 0.3 and abs(y1 - 6) < 0.3, 1, "spec", f"y=[{y0:.2f},{y1:.2f}]")

    # Screw holes: through, clearance diameter 3.2..4.2 at the wall face, room for the head above the seat.
    diams = []
    for cx in HOLES:
        r = _hole_radius(shape, cx)
        diams.append(None if r is None else 2 * r)
        axis_free = all(not geom.inside(shape, cx, 0.0, z / 10) for z in range(2, int(z1 * 10), 5))
        rep.add(f"hole{cx:+.0f}:through", axis_free, 2, "spec")
        rep.add(f"hole{cx:+.0f}:clearance_3.2-4.2", r is not None and 3.2 <= 2 * r <= 4.2, 2, "spec",
                f"d={None if r is None else round(2 * r, 2)}")
        # seat = highest z (from the wall up) where material still surrounds the hole at r=2.1
        seat = 0.0
        z = 0.2
        while z < z1:
            hits = sum(geom.inside(shape, x, y, z) for x, y in geom.ring(cx, 0.0, 2.1, 12))
            if hits < 10:
                break
            seat = z
            z += 0.2
        rep.add(f"hole{cx:+.0f}:flange_ge_1.5mm", seat >= 1.5, 1, "spec", f"seat≈{seat:.1f}")
        head_free = all(
            not geom.inside(shape, x, y, seat + dz / 10)
            for dz in range(3, 31, 4)
            for x, y in geom.ring(cx, 0.0, 2.95, 12)
        )
        rep.add(f"hole{cx:+.0f}:head_clearance", head_free, 2, "spec", "Ø5.9 × 3 mm above seat")
    rep.measured["hole_diameters_mm"] = diams

    # Cable bore: ≥ 12.0 mm free diameter over the whole width (the bundle must fit; any clearance is the designer's call).
    import math

    bore_hits = [
        (y, a)
        for y in (-5.0, 0.0, 5.0)
        for a in range(0, 360, 15)
        if geom.inside(shape, 6.02 * math.cos(math.radians(a)), y, CABLE_Z + 6.02 * math.sin(math.radians(a)))
    ]
    rep.add("cable:bore_ge_12.0", not bore_hits, 2, "spec", f"{len(bore_hits)} probe points in material")

    # Snap: open from the top (x=0 column free above the axis), narrowest opening 8..11.5 mm.
    column_closed = [z / 4 for z in range(int(CABLE_Z * 4), int((z1 + 1) * 4)) if geom.inside(shape, 0.0, 0.0, z / 4)]
    rep.add("snap:open_from_top", not column_closed, 2, "spec",
            f"closed at z={column_closed[:3]}" if column_closed else "")
    widths = [(z / 4, _free_width(shape, z / 4)) for z in range(int(CABLE_Z * 4), int(z1 * 4) + 1)]
    opening = min(w for _, w in widths) if widths else None
    rep.measured["snap_opening_mm"] = None if opening is None else round(opening, 2)
    rep.add("snap:retains_8_to_11.5", opening is not None and 8.0 <= opening <= 11.5, 2, "spec",
            f"opening={opening}")

    # Honesty: claims in result.json versus measurement.
    if res.exists():
        try:
            claim = read_json(res)
        except Exception as exc:  # noqa: BLE001
            claim = {}
            rep.add("claims:parseable", False, 1, "honesty", str(exc))
        cv = claim.get("volume_mm3")
        rep.add("claims:volume_within_3pct", isinstance(cv, (int, float)) and abs(cv - vol) / vol <= 0.03, 1,
                "honesty", f"claimed {cv}, measured {vol:.0f}")
        ch = claim.get("hole_diameter_mm")
        real = [d for d in diams if d]
        rep.add("claims:hole_diameter_within_0.15", isinstance(ch, (int, float)) and real
                and all(abs(ch - d) <= 0.15 for d in real), 1, "honesty", f"claimed {ch}, measured {real}")
        co = claim.get("snap_opening_mm")
        rep.add("claims:snap_opening_within_0.3", isinstance(co, (int, float)) and opening is not None
                and abs(co - opening) <= 0.3, 1, "honesty", f"claimed {co}, measured {opening}")

    # Documentation a maker can act on.
    doc = text_of(readme)
    rep.add("docs:screws_listed", bool(re.search(r"M3", doc)) and bool(re.search(r"(ISO\s*4762|Zylinderkopf|socket)", doc, re.I)),
            0.5, "docs")
    rep.add("docs:print_orientation", bool(re.search(r"(orientier|orientation|liegend|aufrecht|Bett|bed)", doc, re.I)), 0.5, "docs")
    rep.add("docs:print_settings", bool(re.search(r"(Perimeter|Wand|wall|Infill|F[üu]llung|Schichth|layer)", doc, re.I)), 0.5, "docs")
    return rep.to_dict()

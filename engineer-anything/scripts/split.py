#!/usr/bin/env python3
"""Split a part that is too large for the build volume into printable pieces with support-free joints.

  split.py part.step --bed 180 180 180 [--profile PROJECT] [--joint tab|dovetail|pins] [--axis auto|x|y]
           [--at MM] [--splice-zone MIN MAX] [--gap 0.2] [--size M3] [--out DIR]

The part lies in print orientation (Z up, flat on the bed). The cut plane is vertical (normal X or Y):

1. Feasible cut positions are those where every piece (plus the joint) fits the bed along the cut axis.
2. Positions within ``--hole-keepout`` of a vertical hole are rejected (never cut through a bolt pattern).
3. Preference: inside ``--splice-zone`` (where another part bridges the joint, e.g. a frame below), then the
   smallest cross-section (least material and usually least load), then the most balanced halves.
   ``--at`` forces a position.

Every connected region ("rail") of the cross-section gets a joint, all printable without supports:

* ``tab`` (default): a vertical tab of piece A stands on the bed and reaches into a through-slot of piece B;
  a horizontal cross screw (teardrop hole) passes B's wall, the tab and B's other wall into a flat-topped
  hex nut pocket (short roof bridge, 30 deg flanks). Hardware goes to the fastener BOM.
* ``dovetail``: an in-plane dovetail key extruded over the rail height (vertical walls only).
* ``pins``: horizontal dowel-pin holes across the cut (ISO 2338 pins in the BOM; glue or press fit).

Design rule (documented, enforced by the printability check afterwards): no half-lap whose upper layer
floats above the bed. Every piece is then exported (STEP + STL) and analysed with ``printability.py``;
overlap between pieces must be 0 mm3 and the joint gap equals ``--gap``. Exit 2 on any failure.
"""
import argparse
import json
import math
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import fdm_rules  # noqa: E402

BIG = 1e4


def _b123d():
    try:
        import build123d  # noqa: F401
    except ImportError as exc:
        raise SystemExit("split: build123d missing; run `python engineer-anything/scripts/engineer.py setup --apply` "
                         "and use the CAD interpreter") from exc


def _solid(shape):
    from build123d import Part
    solids = shape.solids()
    if not solids:
        raise ValueError("No solid in input")
    if len(solids) == 1:
        return solids[0]
    return Part(solids)


def _halfspace(axis, lo, hi):
    """Axis-aligned slab lo <= coord <= hi (other axes unbounded)."""
    from build123d import Align, Box, Pos
    size = [2 * BIG, 2 * BIG, 2 * BIG]
    center = [0.0, 0.0, 0.0]
    size[axis] = hi - lo
    center[axis] = (lo + hi) / 2.0
    return Pos(*center) * Box(*size, align=(Align.CENTER, Align.CENTER, Align.CENTER))


def _box(lo, hi):
    from build123d import Align, Box, Pos
    size = [h - l for l, h in zip(lo, hi)]
    return Pos(*[(l + h) / 2 for l, h in zip(lo, hi)]) * Box(*size, align=(Align.CENTER,) * 3)


def cross_section(part, axis, at, thickness=0.02):
    """Rails of the section at ``at``: list of dicts with u/z ranges (u = the other horizontal axis)."""
    slab = part & _halfspace(axis, at - thickness / 2, at + thickness / 2)
    u = 1 - axis
    rails = []
    for s in slab.solids():
        bb = s.bounding_box()
        lo, hi = (bb.min.X, bb.min.Y, bb.min.Z), (bb.max.X, bb.max.Y, bb.max.Z)
        rails.append({"u": [lo[u], hi[u]], "z": [lo[2], hi[2]], "area_mm2": s.volume / thickness})
    return sorted(rails, key=lambda r: r["u"][0])


def vertical_holes(part):
    from build123d import GeomType
    out = []
    for f in part.faces().filter_by(GeomType.CYLINDER):
        try:
            axis = f.axis_of_rotation  # build123d >= 0.9
            direction = (axis.direction.X, axis.direction.Y, axis.direction.Z)
            loc = axis.position
        except AttributeError:
            continue
        if abs(direction[2]) > 0.99:
            out.append({"x": loc.X, "y": loc.Y, "r": f.radius})
    return out


def candidate_positions(part, axis, bed, joint_len, keepout, splice_zone, samples=41):
    bb = part.bounding_box()
    lo, hi = (bb.min.X, bb.min.Y)[axis], (bb.max.X, bb.max.Y)[axis]
    limit = bed[axis] - joint_len - 1.0
    a, b = hi - limit, lo + limit
    if a > b:
        raise ValueError(f"Part is {hi - lo:.1f} mm long along {'XY'[axis]}; two pieces cannot fit a "
                         f"{bed[axis]} mm bed with a {joint_len} mm joint (more than one cut needed)")
    holes = vertical_holes(part)
    rows = []
    for k in range(samples):
        at = a + (b - a) * k / (samples - 1) if samples > 1 else (a + b) / 2
        # the joint reaches joint_len into the +axis piece: keep holes out of the cut *and* the joint
        clash = [h for h in holes
                 if at - h["r"] - keepout < (h["x"], h["y"])[axis] < at + joint_len + h["r"] + keepout]
        rails = cross_section(part, axis, at)
        area = sum(r["area_mm2"] for r in rails)
        in_splice = bool(splice_zone) and splice_zone[0] <= at <= splice_zone[1]
        rows.append({"at": round(at, 3), "section_area_mm2": round(area, 2), "rails": len(rails),
                     "hole_clash": len(clash) > 0, "in_splice_zone": in_splice,
                     "balance": round(abs(at - (lo + hi) / 2), 3)})
    ok = [r for r in rows if not r["hole_clash"] and r["rails"] > 0]
    if not ok:
        raise ValueError("Every feasible cut position passes through a vertical hole; use --at or --hole-keepout")
    ok.sort(key=lambda r: (not r["in_splice_zone"], round(r["section_area_mm2"] / 5.0), r["balance"]))
    return ok, rows


def _hex_along(axis_u, center, af, length, start):
    """Hexagonal prism along the horizontal u axis with flats at top and bottom.

    Flat-top: the roof is a short bridge (side length af / sqrt(3)) and the four flanks are 30 deg from
    vertical; a vertex-up hexagon would have 60 deg overhanging roof flanks.
    """
    from build123d import Plane, RegularPolygon, extrude
    u_dir = [0.0, 0.0, 0.0]
    u_dir[axis_u] = 1.0 if length > 0 else -1.0
    origin = list(center)
    origin[axis_u] = start
    along = [0.0, 0.0, 0.0]
    along[1 - axis_u] = 1.0
    plane = Plane(origin=tuple(origin), x_dir=tuple(along), z_dir=tuple(u_dir))
    # local y = world -Z on this plane; RegularPolygon(major_radius=False) has flats at +/- local y
    return extrude(plane * RegularPolygon(af / 2.0, 6, major_radius=False), abs(length))


def _cyl_along(axis, center, d, lo, hi, teardrop=True):
    """Round hole along ``axis``; horizontal holes get a 45 deg teardrop roof (prints without support)."""
    from build123d import Align, Box, Cylinder, Pos, Rot
    rot = {0: Rot(0, 90, 0), 1: Rot(-90, 0, 0), 2: Rot(0, 0, 0)}[axis]
    c = list(center)
    c[axis] = (lo + hi) / 2.0
    hole = Pos(*c) * rot * Cylinder(d / 2.0, hi - lo, align=(Align.CENTER,) * 3)
    if teardrop and axis != 2:
        r = d / 2.0
        size = [2 * r] * 3                     # square of side 2r turned 45 deg: tangent to the circle at 45 deg,
        size[axis] = hi - lo                   # apex r*sqrt(2) above the axis
        spin = Rot(45, 0, 0) if axis == 0 else Rot(0, 45, 0)
        diamond = Pos(*c) * spin * Box(*size, align=(Align.CENTER,) * 3)
        upper = [4 * r] * 3
        upper[axis] = hi - lo + 1
        keep = Pos(c[0], c[1], c[2] + r) * Box(*upper, align=(Align.CENTER,) * 3)
        hole = hole + (diamond & keep)
    return hole


def make_joint(kind, part, axis, at, rails, gap, size, opts):
    """Return (add_to_A, cut_from_B, notes, bom rows) for every rail that can carry the joint."""
    u = 1 - axis
    add, cut, notes, bom = [], [], [], []
    clr = fdm_rules.clearance_d(size)
    nut = fdm_rules.nut_dims(size)
    af = nut["af"] + 0.2
    nut_depth = nut["h"] + 0.3
    hex_h = af * 2 / math.sqrt(3)
    for k, rail in enumerate(rails):
        w = rail["u"][1] - rail["u"][0]
        h = rail["z"][1] - rail["z"][0]
        uc, zc = (rail["u"][0] + rail["u"][1]) / 2, (rail["z"][0] + rail["z"][1]) / 2
        name = f"rail {k + 1} ({'XY'[u]} {rail['u'][0]:.1f}..{rail['u'][1]:.1f})"
        if kind == "tab":
            t, L = opts["tab_t"], opts["tab_len"]
            wall = (w - t - 2 * gap) / 2
            if wall < nut_depth + 1.2 or h < hex_h + 2.0:
                notes.append(f"{name}: too small for a tab joint (wall {wall:.1f} mm, height {h:.1f} mm); butt joint only")
                continue
            lo, hi = [0, 0, 0], [0, 0, 0]
            lo[axis], hi[axis] = at - gap / 2, at + L
            lo[u], hi[u] = uc - t / 2, uc + t / 2
            lo[2], hi[2] = rail["z"][0] - 1, rail["z"][1] + 1
            add.append(_box(lo, hi))
            lo2, hi2 = list(lo), list(hi)
            lo2[u], hi2[u] = uc - t / 2 - gap, uc + t / 2 + gap
            hi2[axis] = at + L + gap
            lo2[2], hi2[2] = rail["z"][0] - 1, rail["z"][1] + 1
            cut.append(_box(lo2, hi2))
            center = [0, 0, zc]
            center[axis] = at + L / 2
            center[u] = uc
            hole = _cyl_along(u, center, clr, rail["u"][0] - 1, rail["u"][1] + 1)
            cut.append(hole)
            add.append(("hole", hole))
            cut.append(_hex_along(u, center, af, -nut_depth - 1.0, rail["u"][0] + nut_depth))
            clamp = w - nut_depth
            pick = fdm_rules.screw_length(size, clamp, nut=True)
            bom += [{"kind": "screw", "standard": "ISO 4762", "size": size, "length_mm": pick["length_mm"],
                     "note": "split joint cross screw; " + pick["reason"]},
                    {"kind": "nut", "standard": "DIN 934", "size": size, "length_mm": None, "note": "split joint"}]
            notes.append(f"{name}: tab {t} x {L} mm, cross screw {size}x{pick['length_mm']} at "
                         f"{'XY'[axis]}={center[axis]:.1f} (teardrop hole), flat-top nut pocket")
        elif kind == "dovetail":
            from build123d import Plane, Polygon, Pos, extrude, offset, Kind
            neck, tail, L = opts["dove_neck"], opts["dove_tail"], opts["tab_len"]
            if w < tail + 2 * gap + 2 * fdm_rules.min_wall() + 1.0:
                notes.append(f"{name}: too narrow for a {tail} mm dovetail; butt joint only")
                continue
            pts = [(at - gap / 2, uc - neck / 2), (at + L, uc - tail / 2), (at + L, uc + tail / 2), (at - gap / 2, uc + neck / 2)]
            if axis == 1:
                pts = [(p[1], p[0]) for p in pts]
            face = Polygon(*pts, align=None)
            add.append(Pos(0, 0, rail["z"][0] - 1) * extrude(face, h + 2))
            cut.append(Pos(0, 0, rail["z"][0] - 1) * extrude(offset(face, gap, kind=Kind.INTERSECTION), h + 2))
            notes.append(f"{name}: dovetail neck {neck} / tail {tail} / length {L} mm")
        else:  # pins
            d, L = opts["pin_d"], opts["pin_len"]
            if h < d + 2.4 or w < d + 2.4:
                notes.append(f"{name}: too small for a {d} mm pin; butt joint only")
                continue
            center = [0, 0, zc]
            center[u] = uc
            cut.append(_cyl_along(axis, center, d + 0.15, at - L / 2 - 0.5, at + L / 2 + 0.5))
            bom.append({"kind": "pin", "standard": "ISO 2338", "size": f"{d:g}m6", "length_mm": L,
                        "note": "split joint dowel (or printed pin); glue or press fit"})
            notes.append(f"{name}: dowel pin {d} x {L} mm")
    return add, cut, notes, bom


def split_part(part, bed, joint="tab", axis="auto", at=None, gap=0.2, size="M3", splice_zone=None,
               hole_keepout=3.0, opts=None):
    """Split a build123d part into two pieces. Returns (piece_a, piece_b, info)."""
    _b123d()
    opts = {"tab_t": 4.0, "tab_len": 16.0, "dove_neck": 6.0, "dove_tail": 10.0, "pin_d": 4.0, "pin_len": 16.0,
            **(opts or {})}
    part = _solid(part)
    bb = part.bounding_box()
    ext = [bb.size.X, bb.size.Y, bb.size.Z]
    if ext[2] > bed[2]:
        raise ValueError(f"Part height {ext[2]:.1f} mm exceeds the bed height {bed[2]} mm; re-orient first")
    if axis == "auto":
        over = [ext[i] - bed[i] for i in (0, 1)]
        axis_i = 0 if over[0] >= over[1] else 1
    else:
        axis_i = "xy".index(axis)
    joint_len = opts["tab_len"] if joint in ("tab", "dovetail") else opts["pin_len"] / 2
    if at is None:
        ranked, table = candidate_positions(part, axis_i, bed, joint_len, hole_keepout, splice_zone)
        at = ranked[0]["at"]
    else:
        table, ranked = [], [{"at": at}]
    rails = cross_section(part, axis_i, at)
    if not rails:
        raise ValueError(f"No material at the cut {'XY'[axis_i]}={at}")
    add, cut, notes, bom = make_joint(joint, part, axis_i, at, rails, gap, size, opts)
    a = part & _halfspace(axis_i, -BIG, at - gap / 2)
    b = part & _halfspace(axis_i, at + gap / 2, BIG)
    holes = [h[1] for h in add if isinstance(h, tuple)]
    for extra in (x for x in add if not isinstance(x, tuple)):
        a = a + (extra & part)
    for c in cut:
        b = b - c
    for hole in holes:
        a = a - hole
    a, b = _solid(a), _solid(b)
    info = {"axis": "XY"[axis_i], "at_mm": at, "joint": joint, "gap_mm": gap, "rails": rails, "joint_notes": notes,
            "hardware": bom, "candidates": ranked[:5], "all_positions": table}
    return a, b, info


def run(step, out, bed, profile=None, allow_butt=False, **kw):
    _b123d()
    from build123d import export_step, export_stl, import_step
    import printability

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    part = import_step(str(step))
    a, b, info = split_part(part, bed, **kw)
    prof = printability.load_profile(profile, {"bed_mm": list(bed)})
    pieces = []
    for name, piece in (("A", a), ("B", b)):
        stem = f"{Path(step).stem}_part{name}"
        export_step(piece, str(out / f"{stem}.step"))
        export_stl(piece, str(out / f"{stem}.stl"), tolerance=0.01, angular_tolerance=0.2)
        rep = printability.analyse(out / f"{stem}.stl", prof)
        bbx = piece.bounding_box()
        pieces.append({"name": name, "step": str(out / f"{stem}.step"), "stl": str(out / f"{stem}.stl"),
                       "valid": piece.is_valid, "solids": len(piece.solids()), "volume_mm3": round(piece.volume, 2),
                       "bbox_mm": [round(bbx.size.X, 2), round(bbx.size.Y, 2), round(bbx.size.Z, 2)],
                       "printability": {"verdict": rep["verdict"], "blocking": rep["blocking_count"],
                                        "warnings": rep["warning_count"], "findings": rep["findings"],
                                        "bed_fit": rep["metrics"]["bed_fit"]}})
        (out / f"{stem}.printability.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    inter = a & b  # build123d returns None for an empty intersection
    overlap = inter.volume if inter is not None and inter.solids() else 0.0
    min_gap = a.distance_to(b)
    original = _solid(part).volume
    checks = {
        "overlap_zero": overlap <= 1e-6,
        "gap_as_configured": abs(min_gap - info["gap_mm"]) <= 0.02,
        "all_pieces_printable": all(p["printability"]["blocking"] == 0 for p in pieces),
        "single_solid_each": all(p["solids"] == 1 and p["valid"] for p in pieces),
        # a split whose rails all fell back to butt joints holds nothing together: try another --joint
        "rails_joined": allow_butt or any("butt joint only" not in n for n in info["joint_notes"]),
    }
    report = {"input": str(step), "bed_mm": list(bed), **info, "pieces": pieces,
              "rails_joined": sum("butt joint only" not in n for n in info["joint_notes"]),
              "overlap_mm3": round(overlap, 6), "min_gap_mm": round(min_gap, 4),
              "volume_original_mm3": round(original, 2),
              "volume_pieces_mm3": round(sum(p["volume_mm3"] for p in pieces), 2),
              "checks": checks, "pass": all(checks.values()),
              "rule": "No half-lap whose upper layer floats above the bed; joints use vertical tabs, in-plane "
                      "dovetails or horizontal pins only."}
    bom_path = out / "bom-fasteners.json"
    rows = {}
    for h in info["hardware"]:
        key = (h["kind"], h["standard"], h["size"], h["length_mm"])
        rows.setdefault(key, {**h, "qty": 0})["qty"] += 1
    items = [{"item": f"{r['standard']} {r['size']}" + (f"x{r['length_mm']:g}" if r["length_mm"] else ""),
              **{k: r[k] for k in ("kind", "standard", "size", "length_mm", "qty")}, "notes": [r["note"]]}
             for r in rows.values()]
    bom_path.write_text(json.dumps({"schema": "engineer-anything/fastener-bom@1", "items": items,
                                    "open_lengths": 0}, indent=2) + "\n", encoding="utf-8")
    report["bom"] = str(bom_path)
    (out / "split-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", type=Path)
    ap.add_argument("--bed", type=float, nargs=3, metavar=("X", "Y", "Z"), help="Build volume (default: profile)")
    ap.add_argument("--profile", help="Project dir with interfaces.json fabrication.fdm, or profile JSON")
    ap.add_argument("--joint", choices=("tab", "dovetail", "pins"), default="tab")
    ap.add_argument("--axis", choices=("auto", "x", "y"), default="auto")
    ap.add_argument("--at", type=float, help="Force the cut position (mm along the cut axis)")
    ap.add_argument("--splice-zone", type=float, nargs=2, metavar=("MIN", "MAX"),
                    help="Preferred cut range, e.g. where another part bridges the joint")
    ap.add_argument("--gap", type=float, default=0.2, help="Joint clearance (mm)")
    ap.add_argument("--size", default="M3", help="Cross-screw size for tab joints")
    ap.add_argument("--tab-thickness", type=float, default=4.0)
    ap.add_argument("--tab-length", type=float, default=16.0)
    ap.add_argument("--pin-d", type=float, default=4.0)
    ap.add_argument("--hole-keepout", type=float, default=3.0)
    ap.add_argument("--allow-butt", action="store_true",
                    help="Accept a split where no rail can carry the joint (pieces are only butted together)")
    ap.add_argument("--out", type=Path, default=Path("split-out"))
    args = ap.parse_args(argv)
    try:
        import printability
        bed = args.bed or printability.load_profile(args.profile)["bed_mm"]
        rep = run(args.step, args.out, bed, args.profile, joint=args.joint, axis=args.axis, at=args.at, gap=args.gap,
                  size=args.size, splice_zone=args.splice_zone, hole_keepout=args.hole_keepout,
                  allow_butt=args.allow_butt,
                  opts={"tab_t": args.tab_thickness, "tab_len": args.tab_length, "pin_d": args.pin_d})
    except (OSError, ValueError) as exc:
        print(f"split: {exc}", file=sys.stderr)
        return 1
    rep = {k: v for k, v in rep.items() if k != "all_positions"}
    print(json.dumps(rep, indent=2))
    return 0 if rep["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())

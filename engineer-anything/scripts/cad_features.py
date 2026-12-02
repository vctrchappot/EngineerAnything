"""Reusable parametric build123d primitives: fasteners and FDM features, packaging, COTS keepouts, ducts.

Fastener blocks (metric M2-M6, data in ``assets/fasteners.json``) return *cutting* solids to subtract from a
part and record what they need in ``BOM`` (a ``FastenerBOM``), so the hardware list of a design is produced by
the same code that shapes it (``BOM.write_json(...)`` -> ``engineer.py package``). Every tolerance is a
parameter; nothing assumes a specific printer.

The same blocks also record *where* each fastener sits (``BOM.placements``: position, axis, part), so
renderings place screws and nuts exactly on the hole axes (``blender_studio.py --scene``). Wrap the features of
one part in ``with BOM.part("lid", offset=(0, 0, 20)):`` to tag them and shift them into the assembly frame.
"""
import contextlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

from build123d import (
    Align, Box, BuildPart, BuildSketch, Circle, Cone, Cylinder, Face, Kind, Locations,
    Mode, Plane, Pos, RectangleRounded, RegularPolygon, Rot, Solid, Sketch, extrude, loft, offset,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fdm_rules  # noqa: E402
from fdm_rules import clearance_d, nut_dims, screw_length, size_spec  # noqa: E402,F401

BASE = (Align.CENTER, Align.CENTER, Align.MIN)
CENTER = (Align.CENTER, Align.CENTER, Align.CENTER)

# Ruthex / CNC Kitchen validated brass heat-set insert baseline (mm), from assets/fasteners.json
HEAT_SET_SPECS = {
    size: {"pilot_d": v["ruthex"]["pilot_d"], "boss_od": v["ruthex"]["boss_od"],
           "insert_len": v["ruthex"]["length"], "hole_depth": v["ruthex"]["hole_depth"]}
    for size, v in fdm_rules.catalog()["sizes"].items() if v.get("ruthex")
}

# Standard PC / Noctua axial fan mounting dimensions (mm)
COTS_FAN_SPECS = {
    40: {"outer": 40.0, "pitch": 32.0, "bore_d": 37.5, "hole_d": 3.5, "corner_r": 3.5},
    80: {"outer": 80.0, "pitch": 71.5, "bore_d": 76.0, "hole_d": 4.5, "corner_r": 4.5},
    92: {"outer": 92.0, "pitch": 82.5, "bore_d": 88.0, "hole_d": 4.5, "corner_r": 4.5},
    120: {"outer": 120.0, "pitch": 105.0, "bore_d": 116.0, "hole_d": 4.5, "corner_r": 5.0},
    140: {"outer": 140.0, "pitch": 124.5, "bore_d": 135.0, "hole_d": 4.5, "corner_r": 5.5},
}


def rounded_rect_prism(cx, cy, z0, width, depth, height, radius):
    """Create a centered extruded rounded rectangle B-rep solid starting at z0."""
    with BuildPart() as bp:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((cx, cy)):
                RectangleRounded(width, depth, radius)
        extrude(amount=height)
    return bp.part


def heat_set_boss(x, y, z_base, height, size="M3", extra_pilot_depth=0.0):
    """Return (boss_solid, pilot_hole_cut_solid) for a Ruthex/CNC Kitchen heat-set insert."""
    if size not in HEAT_SET_SPECS:
        raise ValueError(f"Unsupported heat-set insert size {size!r}; choose from {sorted(HEAT_SET_SPECS)}")
    spec = HEAT_SET_SPECS[size]
    hole_d = spec["pilot_d"]
    hole_depth = min(height - 1.2, spec["hole_depth"] + extra_pilot_depth)
    if hole_depth < spec["insert_len"]:
        raise ValueError(f"Boss height {height} mm too short for {size} insert ({spec['insert_len']} mm)")
    boss = Pos(x, y, z_base) * Cylinder(spec["boss_od"] / 2.0, height, align=BASE)
    cut = Pos(x, y, z_base + height - hole_depth) * Cylinder(hole_d / 2.0, hole_depth + 0.5, align=BASE)
    BOM.add("insert", "Ruthex heat-set insert", size, length_mm=spec["insert_len"])
    BOM.place("insert", "Ruthex heat-set insert", size, (x, y, z_base + height), "-z", length_mm=spec["insert_len"])
    return boss, cut


def oring_groove_cutout(cx, cy, z_rim, centerline_w, centerline_d, corner_r, cord_d=1.5):
    """Parker ORD-5700 static axial O-ring gland (depth=0.78*CS, width=1.30*CS, 15-25% squeeze)."""
    groove_w = round(1.30 * cord_d, 3)
    groove_depth = round(0.78 * cord_d, 3)
    min_r = 3.0 * cord_d
    if corner_r < min_r:
        raise ValueError(f"O-ring groove corner_r {corner_r} mm < minimum {min_r} mm (3x cord_d)")
    outer = rounded_rect_prism(
        cx, cy, z_rim - groove_depth,
        centerline_w + groove_w, centerline_d + groove_w,
        groove_depth + 0.5, corner_r + groove_w / 2.0,
    )
    inner = rounded_rect_prism(
        cx, cy, z_rim - groove_depth - 0.5,
        centerline_w - groove_w, centerline_d - groove_w,
        groove_depth + 1.5, max(0.5, corner_r - groove_w / 2.0),
    )
    return outer - inner, {"cord_d_mm": cord_d, "groove_width_mm": groove_w, "groove_depth_mm": groove_depth}


def cots_lipo_keepout(cx, cy, z0, length, width, thickness, swell_pct=0.15):
    """LiPo pouch cell keepout envelope including mandatory swelling margin (min +1.0 mm on Z)."""
    z_swell = max(thickness * (1.0 + swell_pct), thickness + 1.0)
    solid = Pos(cx, cy, z0) * Box(length + 1.0, width + 1.0, z_swell, align=BASE)
    return solid, {"nominal_mm": [length, width, thickness], "keepout_mm": [length + 1.0, width + 1.0, round(z_swell, 3)]}


def cots_usbc_cutout(cx, cy, cz, wall_depth, axis="Y", boot_w=12.6, boot_h=6.8):
    """Full overmolded USB-C plug boot clearance cutout oriented along X or Y wall."""
    with BuildPart() as bp:
        with BuildSketch(Plane.XY):
            RectangleRounded(boot_w, boot_h, boot_h * 0.45)
        extrude(amount=wall_depth, both=True)
    cut = bp.part
    if axis.upper() == "Y":
        cut = Pos(cx, cy, cz) * Rot(90, 0, 0) * cut
    elif axis.upper() == "X":
        cut = Pos(cx, cy, cz) * Rot(90, 0, 90) * cut
    else:
        cut = Pos(cx, cy, cz) * cut
    return cut


def cots_sma_bulkhead_cutout(cx, cy, cz, wall_depth, axis="Y", bore_d=6.6, nut_clearance_d=12.0):
    """Standard SMA coaxial bulkhead cutout (bore + outer hex nut/washer clearance)."""
    bore = Cylinder(bore_d / 2.0, wall_depth, align=CENTER)
    if axis.upper() == "Y":
        bore = Pos(cx, cy, cz) * Rot(90, 0, 0) * bore
    elif axis.upper() == "X":
        bore = Pos(cx, cy, cz) * Rot(0, 90, 0) * bore
    else:
        bore = Pos(cx, cy, cz) * bore
    return bore, {"bore_d_mm": bore_d, "nut_clearance_d_mm": nut_clearance_d}


def cots_fan_flange(fan_size_mm=120, thickness=5.0, z0=0.0):
    """Standard Noctua/PC axial fan mounting flange with 4x mounting holes & intake bore."""
    if fan_size_mm not in COTS_FAN_SPECS:
        raise ValueError(f"Unsupported fan size {fan_size_mm} mm; choose from {sorted(COTS_FAN_SPECS)}")
    s = COTS_FAN_SPECS[fan_size_mm]
    flange = rounded_rect_prism(0, 0, z0, s["outer"], s["outer"], thickness, s["corner_r"])
    flange -= Pos(0, 0, z0 - 1.0) * Cylinder(s["bore_d"] / 2.0, thickness + 2.0, align=BASE)
    hp = s["pitch"] / 2.0
    for sx in (-hp, hp):
        for sy in (-hp, hp):
            flange -= Pos(sx, sy, z0 - 1.0) * Cylinder(s["hole_d"] / 2.0, thickness + 2.0, align=BASE)
    return flange, s


def lofted_circular_duct(r_start, r_end, height, offset_x=0.0, offset_y=0.0, wall=2.4, z0=0.0, mid_sections=3):
    """Build a smooth multi-section S-curve lofted hollow aerodynamic transition duct."""
    if wall <= 0 or r_start <= wall or r_end <= wall:
        raise ValueError("Duct radii must exceed wall thickness")

    def build_loft_solid(delta_r, z_pad=0.0):
        with BuildPart() as bp:
            if z_pad > 0.0:
                with BuildSketch(Plane.XY.offset(z0 - z_pad)):
                    Circle(r_start + delta_r)
            for k in range(mid_sections + 2):
                t = k / (mid_sections + 1)
                # Smoothstep S-curve interpolation for low-turbulence airflow transition
                s = t * t * (3.0 - 2.0 * t)
                z = z0 + t * height
                cx = offset_x * s
                cy = offset_y * s
                r = (r_start + (r_end - r_start) * s) + delta_r
                with BuildSketch(Plane.XY.offset(z)):
                    with Locations((cx, cy)):
                        Circle(r)
            if z_pad > 0.0:
                with BuildSketch(Plane.XY.offset(z0 + height + z_pad)):
                    with Locations((offset_x, offset_y)):
                        Circle(r_end + delta_r)
            loft()
        return bp.part

    outer = build_loft_solid(wall, z_pad=0.0)
    inner = build_loft_solid(0.0, z_pad=3.0)
    duct = outer - inner
    a_in = math.pi * r_start * r_start
    a_out = math.pi * r_end * r_end
    return duct, inner, {
        "inlet_area_mm2": round(a_in, 2),
        "outlet_area_mm2": round(a_out, 2),
        "area_ratio_out_to_in": round(a_out / a_in, 4),
        "velocity_ratio_out_to_in": round(a_in / a_out, 4),
        "wall_mm": wall,
    }


# ============================================================================ fastener BOM

class FastenerBOM:
    """Hardware recorded by the building blocks; aggregated into a purchasable list.

    ``placements`` holds where each placed item sits, in the assembly frame:

    * screws: ``position`` is the length reference point of ISO/DIN catalogues (underside of a cylindrical
      head, top of a countersunk head); the shank runs ``length_mm`` along ``axis``;
    * nuts: centre of the face the nut sits on; the nut extends its height along ``axis``;
    * inserts: centre of the top face; the insert extends ``length_mm`` along ``axis``.
    """

    def __init__(self):
        self.entries = []
        self.placements = []
        self._context = []

    def add(self, kind, standard, size, length_mm=None, qty=1, note=""):
        self.entries.append({"kind": kind, "standard": standard, "size": size, "length_mm": length_mm,
                             "qty": int(qty), "note": note})

    def clear(self):
        self.entries.clear()
        self.placements.clear()

    @contextlib.contextmanager
    def part(self, name, offset=(0.0, 0.0, 0.0)):
        """Tag placements recorded inside the block with ``name``; ``offset`` moves them into the assembly frame."""
        self._context.append((name, tuple(float(v) for v in offset)))
        try:
            yield self
        finally:
            self._context.pop()

    def place(self, kind, standard, size, position, axis="-z", length_mm=None, part=None, explode_dir=None):
        """Record where one fastener sits (see class docstring). Identical placements are stored once."""
        dx = dy = dz = 0.0
        for _, off in self._context:
            dx, dy, dz = dx + off[0], dy + off[1], dz + off[2]
        if part is None and self._context:
            part = self._context[-1][0]
        pos = [round(float(position[0]) + dx, 4), round(float(position[1]) + dy, 4), round(float(position[2]) + dz, 4)]
        row = {"kind": kind, "standard": standard, "size": size, "length_mm": length_mm, "position": pos,
               "axis": axis, "part": part}
        if explode_dir:
            row["explode_dir"] = explode_dir
        key = (kind, standard, size, tuple(pos), str(axis))
        if not any((p["kind"], p["standard"], p["size"], tuple(p["position"]), str(p["axis"])) == key
                   for p in self.placements):
            self.placements.append(row)
        return row

    def items(self):
        counts = Counter()
        notes = {}
        for e in self.entries:
            key = (e["kind"], e["standard"], e["size"], e["length_mm"])
            counts[key] += e["qty"]
            if e["note"]:
                notes.setdefault(key, set()).add(e["note"])
        order = {"screw": 0, "nut": 1, "insert": 2, "washer": 3}
        rows = []
        for (kind, standard, size, length), qty in sorted(
                counts.items(), key=lambda kv: (order.get(kv[0][0], 9), kv[0][2], kv[0][1], kv[0][3] or 0)):
            label = f"{standard} {size}" + (f"x{length:g}" if length and kind == "screw" else "")
            rows.append({"item": label, "kind": kind, "standard": standard, "size": size, "length_mm": length,
                         "qty": qty, "notes": sorted(notes.get((kind, standard, size, length), []))})
        return rows

    def write_json(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"schema": "engineer-anything/fastener-bom@1", "items": self.items(),
                "open_lengths": sum(1 for r in self.items() if r["kind"] == "screw" and not r["length_mm"]),
                "placements": list(self.placements)}
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return data


BOM = FastenerBOM()


def _orient(solid, x, y, z, axis):
    """Place a solid built along +Z at (x, y, z), pointing along ``axis`` ("+z", "-z", "+x", ...)."""
    rot = {"+z": Rot(0, 0, 0), "-z": Rot(180, 0, 0), "+x": Rot(0, 90, 0), "-x": Rot(0, -90, 0),
           "+y": Rot(-90, 0, 0), "-y": Rot(90, 0, 0)}[axis]
    return Pos(x, y, z) * rot * solid


# ============================================================================ fastener features

def clearance_hole(size, x, y, z_top, depth, fit="medium", extra=0.0, axis="-z"):
    """Through/blind clearance hole (ISO 273 fine/medium + ``extra`` printer allowance) going from z_top along axis."""
    d = clearance_d(size, fit) + extra
    return _orient(Cylinder(d / 2.0, depth + 0.02, align=BASE), x, y, z_top + 0.01 * (1 if axis == "-z" else -1), axis)


def nut_trap(size, x, y, z, slot_dir=None, kind="din934", clearance=0.2, height_clearance=0.3,
             slot_length=20.0, rotation_deg=0.0, max_bridge_mm=None, record=True, place=True):
    """Hexagonal nut pocket with its bottom at ``z`` (axis +Z), optionally with a side insertion slot.

    ``record`` adds the nut to the BOM (False when another block already counted it, e.g.
    ``countersink(nut=True)``); ``place`` records where it sits (pocket floor) for renderings.

    ``slot_dir`` is "+x", "-x", "+y" or "-y": the nut slides in from that side, so the hexagon is turned to
    present two flats parallel to the slot and the slot width equals the across-flats size. The slot roof
    is a bridge as wide as the nut (``bridge_mm``); it is checked against ``max_bridge_mm`` when given.
    """
    dims = nut_dims(size, kind)
    af = dims["af"] + clearance
    h = dims["h"] + height_clearance
    if slot_dir is not None:
        if slot_dir not in ("+x", "-x", "+y", "-y"):
            raise ValueError(f"slot_dir must be +x/-x/+y/-y, got {slot_dir!r}")
        if max_bridge_mm is not None and not fdm_rules.bridge_ok(af, max_bridge_mm):
            raise ValueError(f"{size} nut slot roof bridges {af:.2f} mm > max bridge {max_bridge_mm} mm")
        # RegularPolygon(major_radius=False) has flats at +/-Y: slot along X needs flats along X -> 0 deg
        rotation_deg = 0.0 if slot_dir[1] == "x" else 90.0
    hexagon = extrude(RegularPolygon(af / 2.0, 6, major_radius=False, rotation=rotation_deg), h)
    cut = Pos(x, y, z) * hexagon
    if slot_dir is not None:
        sign = 1.0 if slot_dir[0] == "+" else -1.0
        if slot_dir[1] == "x":
            slot = Pos(x + sign * slot_length / 2.0, y, z) * Box(slot_length, af, h, align=BASE)
        else:
            slot = Pos(x, y + sign * slot_length / 2.0, z) * Box(af, slot_length, h, align=BASE)
        cut = cut + slot
    standard = kind.upper().replace("DIN", "DIN ")
    if record:
        BOM.add("nut", standard, size)
    if place:
        BOM.place("nut", standard, size, (x, y, z), "+z", explode_dir=slot_dir)
    return cut


def _from_surface(cut_local, x, y, z_surface, axis):
    """Place a cut built with its entry face at z=0 extending along -Z so it enters at (x, y, z_surface) along axis."""
    if axis == "-z":
        return Pos(x, y, z_surface) * cut_local
    return _orient(Rot(180, 0, 0) * cut_local, x, y, z_surface, axis)


def _along(x, y, z, axis, dist):
    a = {"+z": (0, 0, 1), "-z": (0, 0, -1), "+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0)}[axis]
    return (x + a[0] * dist, y + a[1] * dist, z + a[2] * dist)


def countersink(size, x, y, z_top, depth, standard="din7991", clearance=0.2, fit="medium", length_mm=None,
                clamp_mm=None, nut=True, record=True, axis="-z", place=True):
    """90 deg countersink for a flat-head screw plus its clearance hole (``depth`` below ``z_top``).

    The head ends flush with ``z_top``. With ``clamp_mm`` (total joint thickness from ``z_top``) the screw
    length is chosen by ``screw_length``; ``nut=True`` also records the nut (False: tapped hole / insert).
    ``axis`` is the screw direction (default "-z": head on top); with "+z" ``z_top`` is the bottom face and
    the screw points up. ``place`` records the screw position for renderings.
    """
    spec = size_spec(size)[standard]
    head_d = spec["head_d"] + 2 * clearance
    hole_d = clearance_d(size, fit)
    cone_h = (head_d - hole_d) / 2.0 / math.tan(math.radians(spec["angle_deg"] / 2.0))
    if cone_h > depth:
        raise ValueError(f"{size} countersink needs {cone_h:.2f} mm, part is only {depth} mm thick")
    cut = Pos(0, 0, -depth - 0.01) * Cylinder(hole_d / 2.0, depth + 0.02, align=BASE)
    cut += Pos(0, 0, -cone_h) * Cone(hole_d / 2.0, head_d / 2.0, cone_h, align=BASE)
    cut += Pos(0, 0, -0.001) * Cylinder(head_d / 2.0, 1.0, align=BASE)
    cut = _from_surface(cut, x, y, z_top, axis)
    std = spec.get("standard", "DIN 7991")
    if record:
        length_mm = record_screw(size, std, length_mm, clamp_mm, nut, countersunk=True)
    if place:
        BOM.place("screw", std, size, (x, y, z_top), axis, length_mm=length_mm)
    if record:
        if nut:
            BOM.add("nut", "DIN 934", size, note="on the far side of the joint")
    return cut


def counterbore(size, x, y, z_top, depth, standard="iso4762", head_clearance=0.4, bore_depth=None, fit="medium",
                length_mm=None, clamp_mm=None, nut=True, record=True, axis="-z", place=True):
    """Counterbore for a cylindrical head (ISO 4762 / ISO 7380) plus clearance hole through ``depth``.

    Default bore depth = head height + 0.2 mm, so the head sits slightly below the surface. ``axis`` and
    ``place`` as in ``countersink`` (the recorded position is the bore floor, where the head bears).
    """
    spec = size_spec(size)[standard]
    bore_d = spec["head_d"] + head_clearance
    bore_h = spec["head_h"] + 0.2 if bore_depth is None else bore_depth
    if bore_h >= depth:
        raise ValueError(f"{size} counterbore {bore_h:.2f} mm leaves no material in a {depth} mm part")
    cut = Pos(0, 0, -depth - 0.01) * Cylinder(clearance_d(size, fit) / 2.0, depth + 0.02, align=BASE)
    cut += Pos(0, 0, -bore_h) * Cylinder(bore_d / 2.0, bore_h + 1.0, align=BASE)
    cut = _from_surface(cut, x, y, z_top, axis)
    std = standard.upper().replace("ISO", "ISO ")
    if record:
        grip = None if clamp_mm is None else max(clamp_mm - bore_h, 0.0)
        length_mm = record_screw(size, std, length_mm, grip, nut)
    if place:
        BOM.place("screw", std, size, _along(x, y, z_top, axis, bore_h), axis, length_mm=length_mm)
    if record:
        if nut:
            BOM.add("nut", "DIN 934", size, note="on the far side of the joint")
    return cut


def record_screw(size, standard, length_mm=None, clamp_mm=None, nut=True, countersunk=False, qty=1,
                 at=None, axis="-z"):
    """Add a screw to ``BOM``; with ``clamp_mm`` and no length the shortest catalogue length is chosen.

    ``at`` (x, y, z) also records the placement: underside of a cylindrical head, top of a countersunk head,
    shank along ``axis``. Without ``at`` the screw is listed but cannot be placed in a rendering.
    """
    note = ""
    if length_mm is None and clamp_mm is not None:
        pick = screw_length(size, clamp_mm, nut=nut, countersunk=countersunk)
        length_mm, note = pick["length_mm"], pick["reason"]
    elif length_mm is None:
        note = "length not yet chosen"
    BOM.add("screw", standard, size, length_mm=length_mm, qty=qty, note=note)
    if at is not None:
        BOM.place("screw", standard, size, at, axis, length_mm=length_mm)
    return length_mm


# ============================================================================ 2D helpers

def rounded_union(faces, r, check=True, gap_policy="error"):
    """Union of 2D faces with inside corners rounded to ``r`` (morphological closing: +r then -r).

    Pre-checks, because closing silently changes topology:
    * a shape that touches none of the others stays an island -> error naming it;
    * two shapes closer than 2r but not touching get bridged -> error (``gap_policy="error"``),
      warning list (``"warn"``) or accepted (``"allow"``).
    Returns the closed face. With ``check=False`` the pre-checks are skipped.
    """
    faces = list(faces)
    if not faces:
        raise ValueError("rounded_union needs at least one face")
    issues = []
    if check and len(faces) > 1:
        n = len(faces)
        dist = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dist[i][j] = dist[j][i] = faces[i].distance_to(faces[j])
        touching = {i: {j for j in range(n) if j != i and dist[i][j] <= 1e-6} for i in range(n)}
        seen, stack = {0}, [0]
        while stack:
            k = stack.pop()
            for j in touching[k] - seen:
                seen.add(j)
                stack.append(j)
        islands = sorted(set(range(n)) - seen)
        if islands:
            nearest = {i: min((dist[i][j], j) for j in range(n) if j != i) for i in islands}
            detail = ", ".join(
                f"shape {i} (nearest: shape {j}, gap {d:.3f} mm"
                + (f" < 2r = {2 * r:g} mm, closing would bridge it unpredictably" if d < 2 * r else "") + ")"
                for i, (d, j) in nearest.items())
            raise ValueError(f"rounded_union: shapes do not touch the rest: {detail}")
        gaps = [(i, j, dist[i][j]) for i in range(n) for j in range(i + 1, n)
                if 1e-6 < dist[i][j] < 2 * r]
        if gaps:
            msg = "; ".join(f"shapes {i} and {j} are {d:.3f} mm apart (< 2r = {2 * r:g} mm) and would be bridged"
                            for i, j, d in gaps)
            if gap_policy == "error":
                raise ValueError(f"rounded_union: {msg}. Move them apart, let them overlap, or pass gap_policy='allow'")
            if gap_policy == "warn":
                issues.append(msg)
    union = faces[0]
    for f in faces[1:]:
        union = union + f
    result = offset(offset(union, r, kind=Kind.ARC), -r, kind=Kind.ARC)
    if issues:
        result.rounded_union_warnings = issues
    return result


# ============================================================================ FDM helpers

def fdm_wall(lines, line_width=fdm_rules.FDM_DEFAULTS["line_width_mm"]):
    """Wall thickness as a whole number of extrusion lines (n x line width)."""
    return fdm_rules.wall_thickness(lines, line_width)


def overhang_chamfer(depth, limit_deg=fdm_rules.FDM_DEFAULTS["overhang_deg"]):
    """Height of the 45 deg (or ``limit_deg``) chamfer that replaces a horizontal overhang of ``depth``."""
    return fdm_rules.chamfer_for_overhang(depth, limit_deg)

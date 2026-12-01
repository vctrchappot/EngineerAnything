"""Reusable parametric build123d mechanical packaging, COTS keepout, and aerodynamic duct primitives."""
import math
from build123d import (
    Align, Box, BuildPart, BuildSketch, Circle, Cylinder, Face, Locations,
    Mode, Plane, Pos, RectangleRounded, Rot, Solid, extrude, loft,
)

BASE = (Align.CENTER, Align.CENTER, Align.MIN)
CENTER = (Align.CENTER, Align.CENTER, Align.CENTER)

# Ruthex / CNC Kitchen validated brass heat-set insert baseline (mm)
HEAT_SET_SPECS = {
    "M2": {"pilot_d": 3.2, "boss_od": 6.4, "insert_len": 4.0, "hole_depth": 5.0},
    "M2.5": {"pilot_d": 4.0, "boss_od": 7.6, "insert_len": 5.7, "hole_depth": 6.7},
    "M3": {"pilot_d": 4.0, "boss_od": 8.0, "insert_len": 5.7, "hole_depth": 6.8},
    "M4": {"pilot_d": 5.6, "boss_od": 10.5, "insert_len": 8.1, "hole_depth": 9.5},
    "M5": {"pilot_d": 6.4, "boss_od": 12.5, "insert_len": 9.5, "hole_depth": 11.0},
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

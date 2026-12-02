#!/usr/bin/env python3
"""FDM design rules and fastener catalogue helpers (stdlib only, shared by CAD, printability and packaging).

Everything machine- or material-specific is a parameter or comes from the project profile
(``interfaces.json`` -> ``fabrication.fdm``); the constants below are only fallbacks.
"""
import json
import math
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"

FDM_DEFAULTS = {
    "bed_mm": [220.0, 220.0, 220.0],
    "nozzle_mm": 0.4,
    "line_width_mm": 0.45,
    "layer_mm": 0.2,
    "material": "PETG",
    "max_bridge_mm": 10.0,
    "overhang_deg": 45.0,
    "min_wall_lines": 2,
}


def fdm_profile(overrides=None):
    """Defaults merged with a ``fabrication.fdm`` dict (unknown keys are kept)."""
    prof = dict(FDM_DEFAULTS)
    for key, value in (overrides or {}).items():
        if value is not None:
            prof[key] = value
    prof["bed_mm"] = [float(v) for v in prof["bed_mm"]]
    return prof


def wall_thickness(lines, line_width=FDM_DEFAULTS["line_width_mm"]):
    """Wall made of ``lines`` perimeters: n x line width."""
    if lines < 1:
        raise ValueError("A wall needs at least one line")
    return round(lines * line_width, 4)


def snap_wall(thickness, line_width=FDM_DEFAULTS["line_width_mm"], min_lines=FDM_DEFAULTS["min_wall_lines"]):
    """Round a wall up to a whole number of lines (no thin infill gaps). Returns (thickness, lines)."""
    lines = max(min_lines, math.ceil(thickness / line_width - 1e-9))
    return wall_thickness(lines, line_width), lines


def min_wall(line_width=FDM_DEFAULTS["line_width_mm"], min_lines=FDM_DEFAULTS["min_wall_lines"]):
    return wall_thickness(min_lines, line_width)


def overhang_ok(angle_from_vertical_deg, limit_deg=FDM_DEFAULTS["overhang_deg"]):
    """True when a face leaning ``angle_from_vertical_deg`` away from vertical prints without support."""
    return angle_from_vertical_deg <= limit_deg + 1e-9


def chamfer_for_overhang(depth_mm, limit_deg=FDM_DEFAULTS["overhang_deg"]):
    """Vertical height a chamfer needs so a ``depth_mm`` horizontal step stays within the overhang limit."""
    return round(depth_mm / math.tan(math.radians(limit_deg)), 4)


def bridge_ok(span_mm, max_bridge_mm=FDM_DEFAULTS["max_bridge_mm"]):
    return span_mm <= max_bridge_mm + 1e-9


def snap_layers(height_mm, layer_mm=FDM_DEFAULTS["layer_mm"]):
    """Nearest whole number of layers (feature heights that do not land on a layer get rounded by the slicer)."""
    n = max(1, round(height_mm / layer_mm))
    return round(n * layer_mm, 4), n


# --------------------------------------------------------------------------- fasteners

_CATALOG = None


def catalog():
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = json.loads((ASSETS / "fasteners.json").read_text(encoding="utf-8"))
    return _CATALOG


def size_spec(size):
    spec = catalog()["sizes"].get(size)
    if spec is None:
        raise ValueError(f"Unsupported fastener size {size!r}; choose from {sorted(catalog()['sizes'])}")
    return spec


def nominal_d(size):
    return float(size.lstrip("Mm"))


def clearance_d(size, fit="medium"):
    return size_spec(size)["clearance"][fit]


def nut_dims(size, kind="din934"):
    dims = size_spec(size).get(kind)
    if not dims:
        raise ValueError(f"No {kind} nut for {size}")
    return dims


def screw_length(size, clamp_mm, nut=True, nut_kind="din934", washer_mm=0.0, engagement_mm=None,
                 countersunk=False, protrusion_pitches=2):
    """Shortest catalogue length that holds the joint, with the reasoning.

    ``clamp_mm`` is the grip length below the head (for countersunk screws the full length counts from the
    top surface, so pass the material thickness). With a nut the screw must pass the full nut height plus
    ``protrusion_pitches`` threads (thread fully engaged, nylon ring gripped). Without a nut the thread must
    engage at least 1 x d (``engagement_mm`` overrides, e.g. a heat-set insert length).
    """
    d = nominal_d(size)
    pitch = size_spec(size)["pitch"]
    clamp = float(clamp_mm) + float(washer_mm)
    if nut:
        h = nut_dims(size, nut_kind)["h"]
        required = clamp + h + protrusion_pitches * pitch
        reason = (f"clamp {clamp:g} mm + {nut_kind.upper()} nut {h:g} mm + {protrusion_pitches} x pitch "
                  f"{pitch:g} mm protrusion")
    else:
        engage = float(engagement_mm) if engagement_mm is not None else d
        required = clamp + engage
        reason = f"clamp {clamp:g} mm + thread engagement {engage:g} mm (>= 1 x d = {d:g} mm)"
        if engagement_mm is not None and engage < d:
            reason += " WARNING: engagement below 1 x d"
    lengths = [L for L in catalog()["standard_lengths"] if L >= catalog()["min_length"].get(size, 0)]
    chosen = next((L for L in lengths if L >= required - 1e-9), None)
    if chosen is None:
        raise ValueError(f"No standard {size} length >= {required:.1f} mm")
    result = {"size": size, "length_mm": chosen, "required_mm": round(required, 2),
              "head": "countersunk" if countersunk else "cylindrical", "reason": reason}
    if nut:
        result["max_protrusion_mm"] = round(chosen - clamp - nut_dims(size, nut_kind)["h"], 2)
    return result


# --------------------------------------------------------------------------- stdlib STL checks

def read_stl_points(path):
    """Vertices of a binary or ASCII STL as a list of (x, y, z) (stdlib only)."""
    import struct

    data = Path(path).read_bytes()
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * count == len(data):
            pts = []
            for k in range(count):
                vals = struct.unpack_from("<12f", data, 84 + 50 * k)
                pts.extend((vals[3:6], vals[6:9], vals[9:12]))
            return pts
    pts = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "vertex":
            pts.append(tuple(float(v) for v in parts[1:]))
    if not pts:
        raise ValueError(f"{path}: not a readable STL")
    return pts


def convex_hull_xy(points):
    """Andrew's monotone chain on XY."""
    pts = sorted(set((round(p[0], 6), round(p[1], 6)) for p in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def fit_in_bed(points, bed):
    """Does a part fit the build volume, allowing rotation about Z? Stdlib twin of printability.bed_fit."""
    zs = [p[2] for p in points]
    height = max(zs) - min(zs)
    hull = convex_hull_xy(points)
    angles = {math.radians(0.5 * k) for k in range(180)}
    for a, b in zip(hull, hull[1:] + hull[:1]):
        angles.add(math.atan2(b[1] - a[1], b[0] - a[0]) % (math.pi / 2))
    best = None
    for ang in angles:
        c, s = math.cos(ang), math.sin(ang)
        xs = [x * c + y * s for x, y in hull]
        ys = [-x * s + y * c for x, y in hull]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        for rot, ww, hh in ((ang, w, h), (ang + math.pi / 2, h, w)):
            fits = ww <= bed[0] + 1e-6 and hh <= bed[1] + 1e-6
            score = (not fits, max(ww / bed[0], hh / bed[1]))
            if best is None or score < best[0]:
                best = (score, rot, ww, hh, fits)
    _, rot, w, h, fits_xy = best
    deg = round(math.degrees(rot) % 180.0, 2)
    return {"fits": fits_xy and height <= bed[2] + 1e-6, "fits_xy": fits_xy, "fits_z": height <= bed[2] + 1e-6,
            "rotation_deg": 0.0 if deg in (0.0, 180.0) else deg, "footprint_mm": [round(w, 2), round(h, 2)],
            "height_mm": round(height, 3)}


def validate_fdm_profile(fdm):
    """Raise ValueError for an unusable ``fabrication.fdm`` block; return the merged profile."""
    prof = fdm_profile(fdm)
    bed = prof["bed_mm"]
    if len(bed) != 3 or any(not isinstance(v, (int, float)) or v <= 0 for v in bed):
        raise ValueError("fabrication.fdm.bed_mm must be three positive numbers [x, y, z]")
    for key in ("nozzle_mm", "line_width_mm", "layer_mm", "max_bridge_mm", "overhang_deg"):
        if not isinstance(prof[key], (int, float)) or prof[key] <= 0:
            raise ValueError(f"fabrication.fdm.{key} must be a positive number")
    if prof["layer_mm"] > prof["nozzle_mm"]:
        raise ValueError("fabrication.fdm.layer_mm exceeds nozzle_mm")
    return prof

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

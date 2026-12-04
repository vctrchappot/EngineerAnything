#!/usr/bin/env python3
"""Product-rendering scene description (stdlib only): schema, look/shot presets, fastener expansion.

``blender_studio.py --scene scene.json`` turns a scene into Cycles renderings; everything that does not need
Blender lives here so it can be validated and unit-tested anywhere:

    python render_scene.py scene.json            # validate, print the normalised scene + fastener counts

Scene file (units: mm, Z up, assembly frame; every path is relative to the scene file)::

    {
      "schema": "engineer-anything/render-scene@1",
      "name": "demo",
      "parts": [{"id": "base", "file": "base.stl", "group": "housing", "material": "plastic",
                 "color": [38, 112, 128], "position": [0, 0, 0], "explode": [0, 0, -30],
                 "cover": false, "estimated": false, "print_rotation": [0, 0, 0], "label": "Base"}],
      "fasteners": {"bom": ["bom-fasteners.json"], "items": [...], "explode_gap": null},
      "helpers": [{"id": "display", "type": "box", "center": [0, 0, 30], "size": [120, 80, 6],
                   "material": "glass", "estimated": true, "note": "dimensions from the datasheet drawing"}],
      "labels": [{"text": "M4 x 12", "position": [0, 40, 30], "size": 5, "shots": ["exploded"]}],
      "shots": [{"preset": "hero"}, {"preset": "detail", "focus": {"fastener": 0}}]
    }

Fasteners come from the BOM written by ``cad_features`` (``BOM.write_json``: items + placements recorded by the
same calls that cut the holes) and/or explicit ``items`` (``positions`` list, ``axis`` = shank direction).
Positions are never estimated here: an item without a position is reported as unplaced.
"""
import hashlib
import json
import math
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SCHEMA = "engineer-anything/render-scene@1"

# ----------------------------------------------------------------------------- look (tested start values, mm)
LOOK = {
    "engine": "CYCLES",
    "denoise": True,
    "view_transform": "Standard",
    "exposure": -0.4,
    "world_color": (0.82, 0.83, 0.86),
    "world_strength": 0.6,
    # (euler deg relative to a camera at azimuth -62 deg, strength, angular diameter deg): key, fill, rim
    "suns": (((38.0, 0.0, -35.0), 2.6, 18.0), ((55.0, 0.0, 70.0), 0.9, 40.0), ((-50.0, 0.0, 10.0), 0.7, 25.0)),
    "reference_azimuth": -62.0,
    "floor_rgb": (236, 236, 238),
    "floor_roughness": 0.75,
    "backdrop_rgb_linear": (0.9, 0.9, 0.92),     # camera-only backdrop when there is no floor (exploded view)
    "backdrop_strength": 1.1,
    "sharp_angle_deg": 32.0,
}
# Scene-level corrections after the draft review ("look": {...}); a shot may also set "exposure".
LOOK_OVERRIDES = ("exposure", "world_strength", "sun_scale", "floor_rgb", "floor_roughness")
QUALITY = {
    "draft": {"width": 700, "samples": 12},
    "final": {"width": 2200, "samples": 128},
}
LENS_RANGE = (85.0, 110.0)

# ----------------------------------------------------------------------------- materials
MATERIALS = {
    # name: base colour (sRGB 0-255, None = part/group colour), roughness, metallic, coat, alpha
    "plastic": {"rgb": None, "roughness": 0.43, "metallic": 0.0},
    "plastic-gloss": {"rgb": None, "roughness": 0.42, "metallic": 0.0, "coat": 0.15},
    "plastic-matte": {"rgb": None, "roughness": 0.45, "metallic": 0.0},
    "steel": {"rgb": (200, 203, 208), "roughness": 0.28, "metallic": 1.0},
    "black-oxide": {"rgb": (52, 54, 58), "roughness": 0.34, "metallic": 1.0},
    "brass": {"rgb": (214, 170, 88), "roughness": 0.32, "metallic": 1.0},
    "aluminium": {"rgb": (196, 199, 204), "roughness": 0.35, "metallic": 1.0},
    "aluminium-blasted": {"rgb": (188, 191, 196), "roughness": 0.52, "metallic": 1.0},   # bead-blasted / anodised
    "powder-coat": {"rgb": None, "roughness": 0.6, "metallic": 0.0},                     # matte coated sheet metal
    "rubber": {"rgb": (40, 41, 44), "roughness": 0.8, "metallic": 0.0},
    "pcb": {"rgb": (24, 82, 168), "roughness": 0.35, "metallic": 0.0, "coat": 0.3},
    "glass": {"rgb": (8, 9, 12), "roughness": 0.06, "metallic": 0.0, "coat": 0.6},
    "screen": {"rgb": (10, 30, 80), "roughness": 0.1, "metallic": 0.0, "emission": 1.0},
    "transparent": {"rgb": (120, 135, 150), "roughness": 0.15, "metallic": 0.0, "alpha": 0.22},
    "original": {},   # keep the materials of a glTF/OBJ file
}
MATERIALS["aluminum"] = MATERIALS["aluminium"]
MATERIALS["aluminum-blasted"] = MATERIALS["aluminium-blasted"]
# One clearly distinguishable colour per group (sRGB). Kept away from steel grey and brass on purpose.
GROUP_PALETTE = [
    (232, 112, 32),   # signal orange
    (38, 112, 128),   # petrol
    (62, 68, 78),     # graphite
    (52, 98, 170),    # blue
    (86, 146, 72),    # green
    (176, 52, 52),    # red
    (118, 84, 150),   # violet
    (226, 226, 220),  # off-white
]
FASTENER_MATERIAL = {"screw": "steel", "washer": "steel", "nut": "brass", "insert": "brass"}

# ----------------------------------------------------------------------------- shots
SHOT_PRESETS = {
    "hero": {"azimuth": -62.0, "elevation": 34.0, "lens": 85.0, "margin": 1.06, "floor": True,
             "hide_covers": False, "explode": 0.0, "fastener_explode": 0.0},
    "open": {"azimuth": -58.0, "elevation": 52.0, "lens": 85.0, "margin": 1.06, "floor": True,
             "hide_covers": True, "explode": 0.0, "fastener_explode": 0.0},
    "exploded": {"azimuth": -60.0, "elevation": 22.0, "lens": 110.0, "margin": 1.04, "floor": False,
                 "hide_covers": False, "explode": 1.0, "fastener_explode": 1.0},
    "detail": {"azimuth": -40.0, "elevation": 36.0, "lens": 100.0, "margin": 1.0, "floor": True,
               "hide_covers": False, "explode": 0.0, "fastener_explode": 0.6},
    "print-beds": {"azimuth": -90.0, "elevation": 58.0, "lens": 100.0, "margin": 1.03, "floor": True,
                   "hide_covers": False, "explode": 0.0, "fastener_explode": 0.0},
}
DEFAULT_SHOTS = ("hero", "open", "exploded", "detail", "print-beds")
ASPECT_RANGE = (0.6, 1.3)

# ----------------------------------------------------------------------------- fastener catalogue
STANDARD_KEYS = {
    "ISO 4762": ("screw", "iso4762", "socket"),
    "ISO 7380": ("screw", "iso7380", "button"),
    "DIN 7991": ("screw", "din7991", "countersunk"),
    "DIN 965": ("screw", "din7991", "countersunk"),
    "ISO 10642": ("screw", "din7991", "countersunk"),
    "DIN 934": ("nut", "din934", "hex"),
    "ISO 4032": ("nut", "din934", "hex"),
    "DIN 985": ("nut", "din985", "nyloc"),
    "Ruthex heat-set insert": ("insert", "ruthex", "insert"),
}
AXES = {"+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0),
        "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}

_CATALOG = None


def catalog():
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = json.loads((ASSETS / "fasteners.json").read_text(encoding="utf-8"))
    return _CATALOG


def nominal_d(size):
    return float(size.lstrip("Mm"))


def axis_vector(axis):
    """``"+z"`` / ``"-x"`` / ``[x, y, z]`` -> unit tuple."""
    if isinstance(axis, str):
        if axis.lower() not in AXES:
            raise ValueError(f"axis must be one of {sorted(AXES)} or a vector, got {axis!r}")
        return AXES[axis.lower()]
    v = [float(c) for c in axis]
    if len(v) != 3:
        raise ValueError(f"axis vector needs 3 components, got {axis!r}")
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-9:
        raise ValueError("axis vector has zero length")
    return tuple(c / n for c in v)


def fastener_geometry(kind, standard, size, length_mm=None):
    """Dimensions the renderer needs, straight from ``assets/fasteners.json``."""
    if standard not in STANDARD_KEYS:
        raise ValueError(f"Unknown fastener standard {standard!r}; known: {sorted(STANDARD_KEYS)}")
    expected_kind, key, shape = STANDARD_KEYS[standard]
    if kind != expected_kind:
        raise ValueError(f"{standard} is a {expected_kind}, not a {kind}")
    sizes = catalog()["sizes"]
    if size not in sizes:
        raise ValueError(f"Unsupported fastener size {size!r}; choose from {sorted(sizes)}")
    spec = sizes[size]
    data = spec.get(key)
    if not data:
        raise ValueError(f"{standard} has no catalogue entry for {size}")
    d = nominal_d(size)
    geo = {"kind": kind, "standard": standard, "size": size, "shape": shape, "d": d, "pitch": spec["pitch"],
           "clearance_d": spec["clearance"]["medium"]}
    if kind == "screw":
        geo.update(head_d=data["head_d"], key_af=data.get("key_af"))
        if shape == "countersunk":
            geo["head_h"] = (data["head_d"] - d) / 2.0 / math.tan(math.radians(data["angle_deg"] / 2.0))
        else:
            geo["head_h"] = data["head_h"]
        geo["length_mm"] = float(length_mm) if length_mm else None
    elif kind == "nut":
        geo.update(af=data["af"], h=data["h"])
    else:
        geo.update(od=data["pilot_d"] * 1.1, length_mm=float(length_mm or data["length"]))
    return geo


def default_screw_length(geo):
    """Fallback when a BOM leaves the length open: shortest catalogue length >= 2.5 d (flagged as estimated)."""
    want = 2.5 * geo["d"]
    return float(next(L for L in catalog()["standard_lengths"] if L >= want))


# ----------------------------------------------------------------------------- colour helpers
def _lab(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def delta_e(a, b):
    """CIE76 colour difference of two sRGB triples (0-255); < 20 reads as 'the same colour' in a rendering."""
    la, lb = _lab(a), _lab(b)
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(la, lb)))


def srgb_to_linear(rgb):
    out = []
    for c in rgb:
        c = c / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def parse_color(value):
    if value is None:
        return None
    if isinstance(value, str):
        h = value.lstrip("#")
        if len(h) != 6:
            raise ValueError(f"colour {value!r} must be #rrggbb")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    if len(value) != 3:
        raise ValueError(f"colour {value!r} must have 3 components")
    rgb = [float(c) for c in value]
    if all(c <= 1.0 for c in rgb) and any(c > 0 for c in rgb) and not all(float(c).is_integer() for c in rgb):
        rgb = [c * 255.0 for c in rgb]
    return tuple(int(round(min(255.0, max(0.0, c)))) for c in rgb)


# ----------------------------------------------------------------------------- loading
def _vec3(value, name, default=(0.0, 0.0, 0.0)):
    if value is None:
        return tuple(default)
    if len(value) != 3:
        raise ValueError(f"{name} needs 3 numbers, got {value!r}")
    return tuple(float(v) for v in value)


def _shot(raw, index):
    raw = {"preset": raw} if isinstance(raw, str) else dict(raw)
    preset = raw.get("preset", "hero")
    if preset not in SHOT_PRESETS:
        raise ValueError(f"shot {index}: unknown preset {preset!r}; choose from {sorted(SHOT_PRESETS)}")
    shot = {**SHOT_PRESETS[preset], "preset": preset, "name": raw.get("name", preset)}
    for key in ("azimuth", "elevation", "lens", "margin", "explode", "fastener_explode", "exposure"):
        if key in raw:
            shot[key] = float(raw[key])
    for key in ("floor", "hide_covers"):
        if key in raw:
            shot[key] = bool(raw[key])
    if "aspect" in raw:
        shot["aspect"] = float(raw["aspect"])
    shot["hide"] = list(raw.get("hide", []))
    shot["show_only"] = list(raw.get("show_only", [])) or None
    shot["focus"] = raw.get("focus")
    if not LENS_RANGE[0] <= shot["lens"] <= LENS_RANGE[1]:
        shot.setdefault("warnings", []).append(
            f"lens {shot['lens']:g} mm outside the tested {LENS_RANGE[0]:g}-{LENS_RANGE[1]:g} mm range")
    if shot["margin"] < 1.0:
        raise ValueError(f"shot {shot['name']}: margin must be >= 1.0")
    return shot


def load_scene(path):
    """Read, validate and normalise a scene file. Raises ``ValueError`` listing every problem."""
    path = Path(path).resolve()
    raw = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    errors, warnings = [], []
    if raw.get("schema", SCHEMA) != SCHEMA:
        errors.append(f"schema must be {SCHEMA!r}")
    if raw.get("units", "mm") != "mm":
        errors.append("units must be 'mm'")

    parts, ids = [], set()
    groups = []
    for i, p in enumerate(raw.get("parts", [])):
        try:
            pid = str(p.get("id") or Path(p["file"]).stem)
            if pid in ids:
                raise ValueError(f"duplicate part id {pid!r}")
            ids.add(pid)
            f = (base / p["file"]).resolve()
            if not f.is_file():
                raise ValueError(f"part {pid}: file not found: {p['file']}")
            if f.suffix.lower() not in (".stl", ".obj", ".ply", ".glb", ".gltf"):
                raise ValueError(f"part {pid}: unsupported format {f.suffix}")
            mat = p.get("material", "plastic")
            if mat not in MATERIALS:
                raise ValueError(f"part {pid}: unknown material {mat!r}; choose from {sorted(MATERIALS)}")
            group = str(p.get("group", pid))
            if group not in groups:
                groups.append(group)
            parts.append({
                "id": pid, "file": str(f), "material": mat, "group": group,
                "color": parse_color(p.get("color")),
                "position": _vec3(p.get("position"), f"part {pid} position"),
                "rotation": _vec3(p.get("rotation"), f"part {pid} rotation"),
                "explode": _vec3(p.get("explode"), f"part {pid} explode") if p.get("explode") is not None else None,
                "cover": bool(p.get("cover", False)),
                "printable": bool(p.get("printable", True)),
                "estimated": bool(p.get("estimated", False)),
                "note": p.get("note", ""),
                "label": p.get("label", pid),
                "print_rotation": _vec3(p.get("print_rotation"), f"part {pid} print_rotation"),
                "smooth": bool(p.get("smooth", True)),
            })
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"parts[{i}]: {exc}")
    if not parts:
        errors.append("scene needs at least one part")

    # one distinguishable colour per group
    group_color, used = {}, 0
    for part in parts:
        if part["color"] is not None:
            group_color.setdefault(part["group"], part["color"])
    for g in groups:
        if g not in group_color:
            while used < len(GROUP_PALETTE) and any(delta_e(GROUP_PALETTE[used], c) < 20 for c in group_color.values()):
                used += 1
            group_color[g] = GROUP_PALETTE[used % len(GROUP_PALETTE)]
            used += 1
    for part in parts:
        if part["color"] is None:
            part["color"] = group_color[part["group"]]
    plastic_groups = sorted({p["group"] for p in parts if p["material"].startswith("plastic")})
    for a_i, a in enumerate(plastic_groups):
        for b in plastic_groups[a_i + 1:]:
            de = delta_e(group_color[a], group_color[b])
            if de < 20:
                warnings.append(f"groups {a!r} and {b!r} have nearly the same colour (dE {de:.0f} < 20)")

    helpers = []
    for i, h in enumerate(raw.get("helpers", [])):
        try:
            hid = str(h.get("id", f"helper{i}"))
            kind = h.get("type", "box")
            mat = h.get("material", "plastic")
            if mat not in MATERIALS:
                raise ValueError(f"unknown material {mat!r}")
            row = {"id": hid, "type": kind, "material": mat, "color": parse_color(h.get("color")) or (150, 152, 158),
                   "estimated": bool(h.get("estimated", True)), "note": h.get("note", ""),
                   "cover": bool(h.get("cover", False)), "group": h.get("group", hid),
                   "explode": _vec3(h.get("explode"), "explode") if h.get("explode") is not None else None}
            if kind == "box":
                row.update(center=_vec3(h["center"], "center"), size=_vec3(h["size"], "size"),
                           bevel=float(h.get("bevel", 0.0)))
            elif kind == "cylinder":
                row.update(center=_vec3(h["center"], "center"), radius=float(h["radius"]), height=float(h["height"]),
                           axis=axis_vector(h.get("axis", "+z")))
            elif kind == "file":
                f = (base / h["file"]).resolve()
                if not f.is_file():
                    raise ValueError(f"file not found: {h['file']}")
                row.update(file=str(f), position=_vec3(h.get("position"), "position"))
            else:
                raise ValueError(f"helper type must be box, cylinder or file, got {kind!r}")
            helpers.append(row)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"helpers[{i}]: {exc}")

    labels = []
    for i, lab in enumerate(raw.get("labels", [])):
        try:
            labels.append({"text": str(lab["text"]), "position": _vec3(lab["position"], "position"),
                           "size": float(lab.get("size", 6.0)),
                           "shots": lab.get("shots") or [s for s in DEFAULT_SHOTS if s != "print-beds"]})
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"labels[{i}]: {exc}")

    shots = []
    for i, s in enumerate(raw.get("shots") or DEFAULT_SHOTS):
        try:
            shot = _shot(s, i)
            warnings.extend(f"shot {shot['name']}: {w}" for w in shot.pop("warnings", []))
            shots.append(shot)
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))
    names = [s["name"] for s in shots]
    if len(set(names)) != len(names):
        errors.append(f"shot names must be unique: {names}")

    fasteners, bom_items, bom_files = [], [], []
    fraw = raw.get("fasteners") or {}
    part_by_id = {p["id"]: p for p in parts}
    try:
        boms = fraw.get("bom") or []
        boms = [boms] if isinstance(boms, str) else boms
        for b in boms:
            bf = (base / b).resolve()
            if not bf.is_file():
                raise ValueError(f"fastener BOM not found: {b}")
            bom_files.append(str(bf))
            data = json.loads(bf.read_text(encoding="utf-8"))
            bom_items.extend(data.get("items", []))
            for pl in data.get("placements", []):
                fasteners.append({**pl, "source": bf.name})
        for i, item in enumerate(fraw.get("items", [])):
            positions = item.get("positions") or ([item["position"]] if "position" in item else [])
            if not positions:
                raise ValueError(f"fasteners.items[{i}]: needs 'position' or 'positions' (never guessed)")
            for pos in positions:
                fasteners.append({"kind": item["kind"], "standard": item["standard"], "size": item["size"],
                                  "length_mm": item.get("length_mm"), "position": pos,
                                  "axis": item.get("axis", "-z"), "part": item.get("part"),
                                  "explode_dir": item.get("explode_dir"), "source": "scene"})
            if item.get("count_in_bom", True):
                bom_items.append({"kind": item["kind"], "standard": item["standard"], "size": item["size"],
                                  "length_mm": item.get("length_mm"), "qty": len(positions),
                                  "item": f"{item['standard']} {item['size']}"})
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(str(exc))

    normalised = []
    for i, f in enumerate(fasteners):
        try:
            geo = fastener_geometry(f["kind"], f["standard"], f["size"], f.get("length_mm"))
            estimated_length = False
            if f["kind"] == "screw" and not geo["length_mm"]:
                geo["length_mm"] = default_screw_length(geo)
                estimated_length = True
            pos = _vec3(f["position"], "position")
            part = f.get("part")
            if part is not None and part not in part_by_id:
                warnings.append(f"fastener {i}: part {part!r} is not in the scene; placed without part offset")
                part = None
            if part is not None:
                off = part_by_id[part]["position"]
                pos = tuple(a + b for a, b in zip(pos, off))
            normalised.append({"index": i, "id": f"{f['kind']}-{i:02d}", **geo, "position": pos,
                               "axis": axis_vector(f.get("axis", "-z")), "part": part,
                               "explode_dir": axis_vector(f["explode_dir"]) if f.get("explode_dir") else None,
                               "estimated_length": estimated_length, "source": f.get("source")})
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"fastener {i}: {exc}")

    if errors:
        raise ValueError("invalid scene " + str(path) + ":\n  - " + "\n  - ".join(errors))

    look = dict(LOOK)
    for key, value in (raw.get("look") or {}).items():
        if key not in LOOK_OVERRIDES:
            errors.append(f"look: {key!r} cannot be overridden; allowed: {sorted(LOOK_OVERRIDES)}")
        elif key == "floor_rgb":
            look[key] = parse_color(value)
        elif key == "sun_scale":
            look["suns"] = tuple((r, st * float(value), a) for r, st, a in LOOK["suns"])
            look[key] = float(value)
        else:
            look[key] = float(value)
    if errors:
        raise ValueError("invalid scene " + str(path) + ":\n  - " + "\n  - ".join(errors))

    gap = fraw.get("explode_gap")
    return {
        "look": look,
        "path": str(path), "name": raw.get("name", path.stem), "parts": parts, "groups": group_color,
        "helpers": helpers, "labels": labels, "shots": shots, "fasteners": normalised,
        "fastener_explode_gap": float(gap) if gap is not None else None,
        "bom_items": bom_items, "bom_files": bom_files, "print_bed": raw.get("print_bed"),
        "warnings": warnings, "hash": scene_hash(path, [p["file"] for p in parts] + bom_files
                                                 + [h["file"] for h in helpers if "file" in h]),
    }


def scene_hash(scene_path, files):
    h = hashlib.sha256(Path(scene_path).read_bytes())
    for f in sorted(set(files)):
        h.update(Path(f).read_bytes())
    return h.hexdigest()


# ----------------------------------------------------------------------------- counts
def fastener_key(kind, standard, size, length_mm):
    length = float(length_mm) if (kind == "screw" and length_mm) else None
    return f"{kind}|{standard}|{size}|{length if length is not None else '-'}"


def count_check(scene):
    """Compare placed fasteners with the BOM quantities (per kind/standard/size/length)."""
    bom, placed = {}, {}
    for item in scene["bom_items"]:
        if item.get("kind") not in ("screw", "nut", "insert", "washer"):
            continue
        k = fastener_key(item["kind"], item["standard"], item["size"], item.get("length_mm"))
        bom[k] = bom.get(k, 0) + int(item.get("qty", 1))
    for f in scene["fasteners"]:
        length = None if f.get("estimated_length") else f.get("length_mm")
        k = fastener_key(f["kind"], f["standard"], f["size"], length)
        placed[k] = placed.get(k, 0) + 1
    rows = []
    for k in sorted(set(bom) | set(placed)):
        rows.append({"item": k, "bom_qty": bom.get(k, 0), "placed": placed.get(k, 0),
                     "match": bom.get(k, 0) == placed.get(k, 0)})
    totals = {}
    for kind in ("screw", "nut", "insert", "washer"):
        b = sum(r["bom_qty"] for r in rows if r["item"].startswith(kind + "|"))
        p = sum(r["placed"] for r in rows if r["item"].startswith(kind + "|"))
        if b or p:
            totals[kind] = {"bom_qty": b, "placed": p}
    return {"rows": rows, "totals": totals, "match": all(r["match"] for r in rows) and bool(scene["bom_items"]),
            "has_bom": bool(scene["bom_items"])}


def auto_explode(parts_bounds, gap_mm=None):
    """Default explosion when no part has ``explode``: stack parts along +Z by the order of their centres.

    ``parts_bounds`` = {id: (min_xyz, max_xyz)}. Returns {id: (dx, dy, dz)}.
    """
    order = sorted(parts_bounds, key=lambda k: (parts_bounds[k][0][2] + parts_bounds[k][1][2]) / 2.0)
    heights = {k: parts_bounds[k][1][2] - parts_bounds[k][0][2] for k in order}
    span = max(max(b[1][i] - b[0][i] for b in parts_bounds.values()) for i in range(3)) if parts_bounds else 0
    gap = gap_mm if gap_mm is not None else max(10.0, 0.18 * span)
    out, dz = {}, 0.0
    for i, k in enumerate(order):
        if i:
            dz += 0.35 * heights[order[i - 1]] + gap
        out[k] = (0.0, 0.0, dz)
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        raise SystemExit("usage: render_scene.py scene.json")
    scene = load_scene(argv[0])
    out = {k: v for k, v in scene.items() if k not in ("bom_items",)}
    out["fastener_counts"] = count_check(scene)
    print(json.dumps(out, indent=2, default=list))


if __name__ == "__main__":
    main()

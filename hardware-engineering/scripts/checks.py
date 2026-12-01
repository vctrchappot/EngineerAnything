#!/usr/bin/env python3
"""Deterministic stdlib-only engineering calculations and artifact auditors."""
import argparse
import configparser
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import deque
from pathlib import Path


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --- 1. Tolerance stack-up (worst-case & RSS) ---

def tolerance_stack(spec):
    """Evaluate a 1D linear tolerance chain.

    spec = {
      "name": "...",
      "units": "mm",
      "min_clearance": 0.2,
      "max_clearance": 2.0,  # optional
      "contributors": [
        {"name": "enclosure_cavity", "sign": 1, "nominal": 34.0, "plus": 0.2, "minus": 0.2},
        {"name": "pcb_width", "sign": -1, "nominal": 32.0, "plus": 0.15, "minus": 0.15}
      ]
    }
    """
    contributors = spec.get("contributors")
    if not contributors:
        raise ValueError("Tolerance spec requires non-empty contributors")
    nominal = 0.0
    wc_min = 0.0
    wc_max = 0.0
    rss_mean = 0.0
    rss_var = 0.0
    for item in contributors:
        sign = item["sign"]
        if sign not in (-1, 1):
            raise ValueError(f"Contributor {item['name']!r}: sign must be +1 or -1")
        nom = float(item["nominal"])
        plus = float(item["plus"])
        minus = float(item["minus"])
        if plus < 0 or minus < 0:
            raise ValueError(f"Contributor {item['name']!r}: tolerances must be >= 0")
        low = nom - minus
        high = nom + plus
        mid = 0.5 * (low + high)
        half = 0.5 * (high - low)
        nominal += sign * nom
        rss_mean += sign * mid
        rss_var += half * half
        if sign > 0:
            wc_min += low
            wc_max += high
        else:
            wc_min -= high
            wc_max -= low
    rss_half = math.sqrt(rss_var)
    rss_min = rss_mean - rss_half
    rss_max = rss_mean + rss_half

    min_req = spec.get("min_clearance")
    max_req = spec.get("max_clearance")
    wc_pass = True
    rss_pass = True
    if min_req is not None:
        wc_pass = wc_pass and (wc_min >= float(min_req) - 1e-9)
        rss_pass = rss_pass and (rss_min >= float(min_req) - 1e-9)
    if max_req is not None:
        wc_pass = wc_pass and (wc_max <= float(max_req) + 1e-9)
        rss_pass = rss_pass and (rss_max <= float(max_req) + 1e-9)
    return {
        "name": spec.get("name", "stackup"),
        "units": spec.get("units", "mm"),
        "nominal": round(nominal, 6),
        "worst_case_min": round(wc_min, 6),
        "worst_case_max": round(wc_max, 6),
        "rss_min": round(rss_min, 6),
        "rss_max": round(rss_max, 6),
        "min_clearance_required": min_req,
        "max_clearance_required": max_req,
        "worst_case_pass": wc_pass,
        "rss_pass": rss_pass,
    }


# --- 2. Deterministic electrical checks (divider + IPC-2221 ampacity) ---

def ipc2221_max_current_a(trace_width_mm, copper_oz=1.0, temp_rise_c=10.0, external=True):
    """IPC-2221 approximate trace current capacity (A).

    Area (mils^2) = width_mils * thickness_mils (1 oz ~= 1.378 mils).
    I = k * (dT ^ 0.44) * (A ^ 0.725), k=0.048 external, k=0.024 internal.
    """
    if trace_width_mm <= 0 or copper_oz <= 0 or temp_rise_c <= 0:
        raise ValueError("Trace width, copper weight, and temperature rise must be positive")
    width_mils = trace_width_mm / 0.0254
    thickness_mils = copper_oz * 1.378
    area_mils2 = width_mils * thickness_mils
    k = 0.048 if external else 0.024
    return k * (temp_rise_c ** 0.44) * (area_mils2 ** 0.725)


def circuit_divider_check(spec):
    """Deterministic DC divider, worst-case tolerance, derating, and IPC-2221 check."""
    vin = float(spec["vin_v"])
    r1 = float(spec["r1_ohm"])
    r2 = float(spec["r2_ohm"])
    tol = float(spec.get("resistor_tolerance_pct", 1.0)) / 100.0
    rated_w = float(spec.get("resistor_rated_w", 0.25))
    derating = float(spec.get("power_derating_factor", 0.5))
    trace_mm = float(spec.get("trace_width_mm", 0.35))
    copper_oz = float(spec.get("copper_oz", 1.0))
    temp_rise_c = float(spec.get("temp_rise_c", 10.0))
    external = bool(spec.get("external_layer", True))
    if vin <= 0 or r1 <= 0 or r2 <= 0 or rated_w <= 0:
        raise ValueError("Voltage, resistances, and power rating must be positive")

    ratio_nom = r2 / (r1 + r2)
    vout_nom = vin * ratio_nom
    r1_min, r1_max = r1 * (1.0 - tol), r1 * (1.0 + tol)
    r2_min, r2_max = r2 * (1.0 - tol), r2 * (1.0 + tol)
    vout_min = vin * r2_min / (r1_max + r2_min)
    vout_max = vin * r2_max / (r1_min + r2_max)

    i_nom = vin / (r1 + r2)
    i_max = vin / (r1_min + r2_min)
    p_r1_max = (i_max ** 2) * r1_max
    p_r2_max = (i_max ** 2) * r2_max
    max_resistor_p = max(p_r1_max, p_r2_max)
    derated_limit_w = rated_w * derating
    trace_ampacity_a = ipc2221_max_current_a(trace_mm, copper_oz, temp_rise_c, external)
    thevenin_r_ohm = (r1 * r2) / (r1 + r2)

    passed = (max_resistor_p <= derated_limit_w) and (i_max <= trace_ampacity_a)
    if "expected_vout_v" in spec and "vout_tolerance_v" in spec:
        exp = float(spec["expected_vout_v"])
        vtol = float(spec["vout_tolerance_v"])
        passed = passed and (abs(vout_nom - exp) <= vtol) and (vout_min >= exp - vtol) and (vout_max <= exp + vtol)

    return {
        "vin_v": vin,
        "ratio_nominal": round(ratio_nom, 6),
        "vout_nominal_v": round(vout_nom, 6),
        "vout_worst_case_min_v": round(vout_min, 6),
        "vout_worst_case_max_v": round(vout_max, 6),
        "thevenin_impedance_ohm": round(thevenin_r_ohm, 3),
        "current_nominal_ma": round(i_nom * 1000.0, 6),
        "current_worst_case_ma": round(i_max * 1000.0, 6),
        "resistor_max_power_mw": round(max_resistor_p * 1000.0, 6),
        "resistor_derated_limit_mw": round(derated_limit_w * 1000.0, 6),
        "trace_ampacity_a": round(trace_ampacity_a, 4),
        "derating_pass": max_resistor_p <= derated_limit_w,
        "ampacity_pass": i_max <= trace_ampacity_a,
        "pass": passed,
    }


# --- 3. KiCad ERC / DRC / Netlist auditor ---

def kicad_audit(erc_path=None, drc_path=None, netlist_path=None, expected_nets_path=None):
    result = {"pass": True}
    if erc_path:
        erc = load_json(erc_path)
        violations = []
        for sheet in erc.get("sheets", []):
            violations.extend(sheet.get("violations", []))
        errors = [v for v in violations if v.get("severity") == "error"]
        warnings = [v for v in violations if v.get("severity") == "warning"]
        result["erc"] = {
            "source": erc.get("source"),
            "kicad_version": erc.get("kicad_version"),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "violation_count": len(violations),
            "pass": len(violations) == 0,
        }
        if violations:
            result["pass"] = False

    if drc_path:
        drc = load_json(drc_path)
        violations = drc.get("violations", [])
        unconnected = drc.get("unconnected_items", [])
        schematic_parity = drc.get("schematic_parity", [])
        result["drc"] = {
            "source": drc.get("source"),
            "kicad_version": drc.get("kicad_version"),
            "violation_count": len(violations),
            "unconnected_count": len(unconnected),
            "schematic_parity_count": len(schematic_parity),
            "pass": not violations and not unconnected and not schematic_parity,
        }
        if violations or unconnected or schematic_parity:
            result["pass"] = False

    if netlist_path:
        tree = ET.parse(netlist_path)
        root = tree.getroot()
        nets = {}
        for net in root.findall("./nets/net"):
            name = net.attrib.get("name", "")
            nodes = sorted(
                f"{node.attrib.get('ref')}:{node.attrib.get('pin')}"
                for node in net.findall("node")
            )
            nets[name] = nodes
        net_report = {"net_count": len(nets), "nets": nets, "pass": True}
        if expected_nets_path:
            expected = {k: sorted(v) for k, v in load_json(expected_nets_path).items()}
            mismatches = {}
            for name in sorted(set(expected) | set(nets)):
                if expected.get(name) != nets.get(name):
                    mismatches[name] = {"expected": expected.get(name), "actual": nets.get(name)}
            net_report["mismatches"] = mismatches
            net_report["pass"] = len(mismatches) == 0
            if mismatches:
                result["pass"] = False
        result["netlist"] = net_report

    return result


# --- 4. FDM G-code auditor ---

def gcode_audit(gcode_path, min_layers=1):
    text = Path(gcode_path).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    layer_changes = 0
    extrusion_moves = 0
    z_values = []
    meta = {}
    z_re = re.compile(r"\bZ(-?\d+(?:\.\d+)?)")
    e_re = re.compile(r"\bE(-?\d+(?:\.\d+)?)")
    meta_patterns = {
        "generator": re.compile(r"^;\s*generated by\s+(.+)$", re.IGNORECASE),
        "filament_used_mm": re.compile(r"^;\s*filament used \[mm\]\s*=\s*([0-9.]+)"),
        "filament_used_cm3": re.compile(r"^;\s*filament used \[cm3\]\s*=\s*([0-9.]+)"),
        "filament_used_g": re.compile(r"^;\s*filament used \[g\]\s*=\s*([0-9.]+)"),
        "estimated_print_time": re.compile(r"^;\s*estimated printing time.*=\s*(.+)$"),
        "layer_height_mm": re.compile(r"^;\s*layer_height\s*=\s*([0-9.]+)"),
        "nozzle_diameter_mm": re.compile(r"^;\s*nozzle_diameter\s*=\s*([0-9.]+)"),
    }
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(";LAYER_CHANGE") or stripped.startswith(";LAYER:"):
            layer_changes += 1
        if stripped.startswith(";"):
            for key, pattern in meta_patterns.items():
                if key not in meta:
                    match = pattern.match(stripped)
                    if match:
                        raw = match.group(1).strip()
                        meta[key] = float(raw) if key.endswith(("_mm", "_cm3", "_g")) else raw
            continue
        code = stripped.split(";", 1)[0].strip()
        if code.startswith(("G0 ", "G1 ")):
            zm = z_re.search(code)
            if zm:
                z_values.append(float(zm.group(1)))
            em = e_re.search(code)
            if em and float(em.group(1)) > 0:
                extrusion_moves += 1

    unique_z = sorted({round(z, 4) for z in z_values if z > 0})
    layers = layer_changes if layer_changes > 0 else len(unique_z)
    z_max = max(z_values) if z_values else 0.0
    passed = layers >= min_layers and extrusion_moves > 0 and z_max > 0
    return {
        "file": str(gcode_path),
        "line_count": len(lines),
        "layer_count": layers,
        "z_max_mm": round(z_max, 4),
        "extrusion_moves": extrusion_moves,
        "metadata": meta,
        "pass": passed,
    }


# --- 5. SLA / MSLA .sl1 archive auditor (pure-stdlib PNG + island/cavity check) ---

def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decode_png_mask(data, threshold=128):
    """Decode an 8-bit PNG into (width, height, bytearray_mask) with 0/1 values."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")
    pos = 8
    width = height = bit_depth = color_type = None
    idat = bytearray()
    palette = None
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", chunk)
            if comp != 0 or filt != 0 or interlace != 0:
                raise ValueError("Unsupported interlaced or compressed PNG variant")
            if bit_depth != 8:
                raise ValueError(f"Unsupported PNG bit depth {bit_depth} (expected 8)")
        elif ctype == b"PLTE":
            palette = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if width is None or height is None:
        raise ValueError("PNG missing IHDR")
    bpp_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in bpp_map:
        raise ValueError(f"Unsupported PNG color type {color_type}")
    bpp = bpp_map[color_type]
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    if len(raw) != height * (stride + 1):
        raise ValueError("Decompressed PNG size mismatch")

    thresh_table = bytes(1 if v >= threshold else 0 for v in range(256))
    prev = bytearray(stride)
    mask = bytearray(width * height)
    idx = 0
    for y in range(height):
        ftype = raw[idx]
        idx += 1
        row_bytes = raw[idx:idx + stride]
        idx += stride
        if ftype == 0:
            row = row_bytes
        else:
            row = bytearray(row_bytes)
            if ftype == 1:  # Sub
                if any(row):
                    for i in range(bpp, stride):
                        row[i] = (row[i] + row[i - bpp]) & 0xFF
            elif ftype == 2:  # Up
                if any(prev):
                    for i in range(stride):
                        row[i] = (row[i] + prev[i]) & 0xFF
            elif ftype == 3:  # Average
                if any(row) or any(prev):
                    for i in range(stride):
                        left = row[i - bpp] if i >= bpp else 0
                        row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
            elif ftype == 4:  # Paeth
                if any(row) or any(prev):
                    for i in range(stride):
                        left = row[i - bpp] if i >= bpp else 0
                        up = prev[i]
                        up_left = prev[i - bpp] if i >= bpp else 0
                        row[i] = (row[i] + _paeth(left, up, up_left)) & 0xFF
            else:
                raise ValueError(f"Unknown PNG filter type {ftype}")

        base = y * width
        if color_type == 0:  # Grayscale fast C-level translate
            if any(row):
                mask[base:base + width] = bytes(row).translate(thresh_table)
        elif color_type == 3:  # Indexed
            if not palette:
                raise ValueError("Indexed PNG missing PLTE")
            idx_table = bytes(
                1 if (i < len(palette) and max(palette[i]) >= threshold) else 0
                for i in range(256)
            )
            mask[base:base + width] = bytes(row).translate(idx_table)
        elif color_type == 4:  # Grayscale + Alpha
            if any(row):
                mask[base:base + width] = bytes(row[0::2]).translate(thresh_table)
        else:  # RGB / RGBA
            if any(row):
                for x in range(width):
                    off = x * bpp
                    mask[base + x] = 1 if max(row[off], row[off + 1], row[off + 2]) >= threshold else 0
        prev = row
    return width, height, mask


def _bounding_box(mask, width, height):
    xs = []
    ys = []
    for y in range(height):
        row = mask[y * width:(y + 1) * width]
        if any(row):
            ys.append(y)
            first = row.find(1)
            last = row.rfind(1)
            xs.append(first)
            xs.append(last)
    if not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _crop_mask(mask, width, box):
    x0, y0, x1, y1 = box
    cw = x1 - x0 + 3  # 1px zero border on each side for cavity flood fill
    ch = y1 - y0 + 3
    cropped = bytearray(cw * ch)
    for y in range(y0, y1 + 1):
        src_start = y * width + x0
        dst_start = (y - y0 + 1) * cw + 1
        cropped[dst_start:dst_start + (x1 - x0 + 1)] = mask[src_start:src_start + (x1 - x0 + 1)]
    return cw, ch, cropped


def _count_islands_and_cavities(curr_crop, prev_crop, cw, ch):
    """Detect unsupported foreground components and enclosed dark cavities."""
    n = cw * ch
    visited = bytearray(n)
    unsupported_islands = 0
    for start in range(n):
        if curr_crop[start] == 1 and not visited[start]:
            q = deque([start])
            visited[start] = 1
            supported = False
            while q:
                p = q.popleft()
                if prev_crop is not None and prev_crop[p] == 1:
                    supported = True
                x = p % cw
                y = p // cw
                if x > 0 and curr_crop[p - 1] == 1 and not visited[p - 1]:
                    visited[p - 1] = 1
                    q.append(p - 1)
                if x + 1 < cw and curr_crop[p + 1] == 1 and not visited[p + 1]:
                    visited[p + 1] = 1
                    q.append(p + 1)
                if y > 0 and curr_crop[p - cw] == 1 and not visited[p - cw]:
                    visited[p - cw] = 1
                    q.append(p - cw)
                if y + 1 < ch and curr_crop[p + cw] == 1 and not visited[p + cw]:
                    visited[p + cw] = 1
                    q.append(p + cw)
            if prev_crop is not None and not supported:
                unsupported_islands += 1

    # Flood fill dark exterior from border (0, 0) which is guaranteed 0 due to 1px padding.
    ext = bytearray(n)
    q = deque([0])
    ext[0] = 1
    while q:
        p = q.popleft()
        x = p % cw
        y = p // cw
        if x > 0 and curr_crop[p - 1] == 0 and not ext[p - 1]:
            ext[p - 1] = 1
            q.append(p - 1)
        if x + 1 < cw and curr_crop[p + 1] == 0 and not ext[p + 1]:
            ext[p + 1] = 1
            q.append(p + 1)
        if y > 0 and curr_crop[p - cw] == 0 and not ext[p - cw]:
            ext[p - cw] = 1
            q.append(p - cw)
        if y + 1 < ch and curr_crop[p + cw] == 0 and not ext[p + cw]:
            ext[p + cw] = 1
            q.append(p + cw)

    enclosed_dark_pixels = 0
    for p in range(n):
        if curr_crop[p] == 0 and not ext[p]:
            enclosed_dark_pixels += 1
    return unsupported_islands, enclosed_dark_pixels


def sla_audit(sl1_path):
    """Audit a PrusaSlicer .sl1/.sl1s archive for slice validity, islands, and sealed cavities."""
    sl1_path = Path(sl1_path)
    with zipfile.ZipFile(sl1_path, "r") as zf:
        names = zf.namelist()
        if "config.ini" not in names:
            raise ValueError("SLA archive missing config.ini")
        cfg = configparser.ConfigParser()
        cfg.read_string("[sl1]\n" + zf.read("config.ini").decode("utf-8", errors="replace"))
        sl1_meta = dict(cfg["sl1"])
        layer_files = sorted(
            name for name in names
            if name.lower().endswith(".png") and not name.startswith(("thumbnail/", "__MACOSX/"))
        )
        if not layer_files:
            raise ValueError("SLA archive contains no layer PNG files")

        # Decode all layers and compute global bounding box of exposed pixels.
        decoded = []
        width = height = None
        global_box = None
        empty_layers = []
        exposed_pixels = []
        for idx, name in enumerate(layer_files):
            w, h, mask = decode_png_mask(zf.read(name))
            if width is None:
                width, height = w, h
            elif (w, h) != (width, height):
                raise ValueError(f"Layer {name} dimensions {(w, h)} differ from {(width, height)}")
            count = mask.count(1)
            exposed_pixels.append(count)
            box = _bounding_box(mask, w, h)
            if box is None:
                empty_layers.append(idx)
            else:
                if global_box is None:
                    global_box = box
                else:
                    global_box = (
                        min(global_box[0], box[0]),
                        min(global_box[1], box[1]),
                        max(global_box[2], box[2]),
                        max(global_box[3], box[3]),
                    )
            decoded.append(mask)

    if global_box is None:
        raise ValueError("All SLA layers are empty")

    island_layers = []
    cavity_layers = []
    prev_crop = None
    cw = ch = 0
    for idx, mask in enumerate(decoded):
        cw, ch, curr_crop = _crop_mask(mask, width, global_box)
        islands, cavity_px = _count_islands_and_cavities(curr_crop, prev_crop, cw, ch)
        if islands > 0:
            island_layers.append({"layer": idx, "unsupported_islands": islands})
        if cavity_px > 0:
            cavity_layers.append({"layer": idx, "enclosed_pixels": cavity_px})
        prev_crop = curr_crop

    expected_layers = int(sl1_meta["numfast"]) + int(sl1_meta.get("numslow", "0")) if "numfast" in sl1_meta else len(layer_files)
    passed = (
        len(layer_files) == expected_layers
        and len(empty_layers) == 0
        and len(island_layers) == 0
        and len(cavity_layers) == 0
    )
    return {
        "file": str(sl1_path),
        "resolution_px": [width, height],
        "layer_count": len(layer_files),
        "expected_layer_count": expected_layers,
        "layer_height_mm": float(sl1_meta["layerheight"]) if "layerheight" in sl1_meta else None,
        "used_material_ml": float(sl1_meta["usedmaterial"]) if "usedmaterial" in sl1_meta else None,
        "print_time_s": float(sl1_meta["printtime"]) if "printtime" in sl1_meta else None,
        "empty_layers": empty_layers,
        "unsupported_island_layers": island_layers,
        "enclosed_cavity_layers": cavity_layers,
        "min_exposed_pixels": min(exposed_pixels),
        "max_exposed_pixels": max(exposed_pixels),
        "pass": passed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_tol = sub.add_parser("tolerance", help="Worst-case and RSS 1D tolerance stack-up")
    p_tol.add_argument("spec", type=Path)

    p_cir = sub.add_parser("circuit", help="Deterministic DC voltage divider and IPC-2221 check")
    p_cir.add_argument("spec", type=Path)

    p_ki = sub.add_parser("kicad-audit", help="Verify KiCad ERC, DRC, and netlist outputs")
    p_ki.add_argument("--erc", type=Path)
    p_ki.add_argument("--drc", type=Path)
    p_ki.add_argument("--netlist", type=Path)
    p_ki.add_argument("--expected-nets", type=Path)

    p_gc = sub.add_parser("gcode-audit", help="Audit an FDM G-code file")
    p_gc.add_argument("gcode", type=Path)
    p_gc.add_argument("--min-layers", type=int, default=1)

    p_sla = sub.add_parser("sla-audit", help="Audit a PrusaSlicer .sl1 SLA archive")
    p_sla.add_argument("sl1", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "tolerance":
            out = tolerance_stack(load_json(args.spec))
            ok = out["worst_case_pass"]
        elif args.command == "circuit":
            out = circuit_divider_check(load_json(args.spec))
            ok = out["pass"]
        elif args.command == "kicad-audit":
            if not any((args.erc, args.drc, args.netlist)):
                raise ValueError("Provide at least one of --erc, --drc, or --netlist")
            out = kicad_audit(args.erc, args.drc, args.netlist, args.expected_nets)
            ok = out["pass"]
        elif args.command == "gcode-audit":
            out = gcode_audit(args.gcode, args.min_layers)
            ok = out["pass"]
        else:
            out = sla_audit(args.sl1)
            ok = out["pass"]
        print(dump(out), end="")
        if not ok:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, ET.ParseError, zlib.error) as exc:
        parser.exit(1, f"checks: {exc}\n")


if __name__ == "__main__":
    main()

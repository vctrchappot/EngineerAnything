#!/usr/bin/env python3
"""Deterministic stdlib-only engineering calculators and multi-discipline artifact auditors."""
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
    contributors = spec.get("contributors")
    if not contributors:
        raise ValueError("Tolerance spec requires non-empty contributors")
    nominal = wc_min = wc_max = rss_mean = rss_var = 0.0
    for item in contributors:
        sign = item["sign"]
        if sign not in (-1, 1):
            raise ValueError(f"Contributor {item['name']!r}: sign must be +1 or -1")
        nom = float(item["nominal"])
        plus = float(item["plus"])
        minus = float(item["minus"])
        if plus < 0 or minus < 0:
            raise ValueError(f"Contributor {item['name']!r}: tolerances must be >= 0")
        low, high = nom - minus, nom + plus
        mid, half = 0.5 * (low + high), 0.5 * (high - low)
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
    rss_min, rss_max = rss_mean - rss_half, rss_mean + rss_half

    min_req, max_req = spec.get("min_clearance"), spec.get("max_clearance")
    wc_pass = rss_pass = True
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


# --- 2. Structural beam bending & safety factor (Euler-Bernoulli) ---

def structural_beam_check(spec):
    """Evaluate rectangular beam bending stress, shear, tip/center deflection, and safety factor.

    Supports:
      - support_type: 'cantilever_end_load' | 'simply_supported_center_load'
      - Units: mm, N, MPa (GPa converted internally: 1 GPa = 1000 MPa, 1 MPa = 1 N/mm^2)
    """
    stype = spec.get("support_type", "cantilever_end_load")
    length_mm = float(spec["length_mm"])
    width_mm = float(spec["width_mm"])
    thickness_mm = float(spec["thickness_mm"])
    load_n = float(spec["load_n"])
    modulus_gpa = float(spec["modulus_gpa"])
    yield_mpa = float(spec["yield_mpa"])
    min_sf = float(spec.get("min_safety_factor", 2.0))
    max_defl_mm = spec.get("max_deflection_mm")

    if any(v <= 0 for v in (length_mm, width_mm, thickness_mm, load_n, modulus_gpa, yield_mpa, min_sf)):
        raise ValueError("All beam geometry, load, and material properties must be positive")

    e_mpa = modulus_gpa * 1000.0
    area_mm2 = width_mm * thickness_mm
    inertia_mm4 = (width_mm * (thickness_mm ** 3)) / 12.0
    c_mm = thickness_mm / 2.0

    if stype == "cantilever_end_load":
        max_moment_nmm = load_n * length_mm
        deflection_mm = (load_n * (length_mm ** 3)) / (3.0 * e_mpa * inertia_mm4)
        max_shear_n = load_n
    elif stype == "simply_supported_center_load":
        max_moment_nmm = (load_n * length_mm) / 4.0
        deflection_mm = (load_n * (length_mm ** 3)) / (48.0 * e_mpa * inertia_mm4)
        max_shear_n = load_n / 2.0
    else:
        raise ValueError(f"Unsupported support_type {stype!r}")

    bending_stress_mpa = (max_moment_nmm * c_mm) / inertia_mm4
    max_shear_mpa = 1.5 * (max_shear_n / area_mm2)
    safety_factor = yield_mpa / bending_stress_mpa
    sf_pass = safety_factor >= min_sf
    defl_pass = True if max_defl_mm is None else (deflection_mm <= float(max_defl_mm))

    return {
        "name": spec.get("name", "beam"),
        "support_type": stype,
        "inertia_mm4": round(inertia_mm4, 4),
        "max_moment_nmm": round(max_moment_nmm, 4),
        "max_bending_stress_mpa": round(bending_stress_mpa, 4),
        "max_shear_stress_mpa": round(max_shear_mpa, 4),
        "max_deflection_mm": round(deflection_mm, 5),
        "yield_strength_mpa": yield_mpa,
        "safety_factor": round(safety_factor, 4),
        "min_safety_factor": min_sf,
        "safety_factor_pass": sf_pass,
        "deflection_pass": defl_pass,
        "pass": sf_pass and defl_pass,
    }


# --- 3. Thermal resistance network check ---

def thermal_network_check(spec):
    """Lumped steady-state thermal resistance stack: Tj = Tamb + P * (Rjc + Rcs + Rsa)."""
    power_w = float(spec["power_w"])
    t_amb_c = float(spec["ambient_c"])
    r_jc = float(spec.get("r_jc_c_per_w", 0.0))
    r_cs = float(spec.get("r_cs_c_per_w", 0.0))
    r_sa = float(spec["r_sa_c_per_w"])
    t_j_max_c = float(spec["t_j_max_c"])
    min_margin_c = float(spec.get("min_margin_c", 20.0))

    if power_w < 0 or r_jc < 0 or r_cs < 0 or r_sa <= 0 or min_margin_c < 0:
        raise ValueError("Invalid thermal parameters")
    r_total = r_jc + r_cs + r_sa
    t_sink_c = t_amb_c + power_w * r_sa
    t_case_c = t_sink_c + power_w * r_cs
    t_j_c = t_case_c + power_w * r_jc
    margin_c = t_j_max_c - t_j_c
    passed = margin_c >= min_margin_c
    return {
        "name": spec.get("name", "thermal_stack"),
        "power_w": power_w,
        "ambient_c": t_amb_c,
        "r_total_c_per_w": round(r_total, 4),
        "heatsink_temp_c": round(t_sink_c, 3),
        "case_temp_c": round(t_case_c, 3),
        "junction_temp_c": round(t_j_c, 3),
        "t_j_max_c": t_j_max_c,
        "margin_c": round(margin_c, 3),
        "min_margin_c": min_margin_c,
        "pass": passed,
    }


# --- 4. Closed-loop discrete PID control simulation ---

def control_sim_check(spec):
    """Simulate a discrete-time PID loop driving a 1st-order plant (dy/dt = (K*u - (y - y0)) / tau)."""
    dt = float(spec.get("dt_s", 0.01))
    duration = float(spec.get("duration_s", 10.0))
    setpoint = float(spec["setpoint"])
    y0 = float(spec.get("initial_value", 0.0))
    kp = float(spec["kp"])
    ki = float(spec.get("ki", 0.0))
    kd = float(spec.get("kd", 0.0))
    plant_gain = float(spec.get("plant_gain", 1.0))
    plant_tau = float(spec.get("plant_tau_s", 1.0))
    u_min = float(spec.get("u_min", 0.0))
    u_max = float(spec.get("u_max", 100.0))
    max_overshoot_pct = float(spec.get("max_overshoot_pct", 10.0))
    max_ss_error = float(spec.get("max_steady_state_error", 0.5))
    max_settling_s = spec.get("max_settling_s")
    settling_band_pct = float(spec.get("settling_band_pct", 2.0))

    if dt <= 0 or duration <= dt or plant_tau <= 0 or u_max <= u_min:
        raise ValueError("Invalid control simulation parameters")

    steps = int(round(duration / dt))
    y = y0
    integral = 0.0
    prev_err = setpoint - y
    peak_y = y
    saturated_steps = 0
    step_mag = abs(setpoint - y0)
    band = max(step_mag * (settling_band_pct / 100.0), 1e-6)
    last_outside_t = 0.0

    for i in range(1, steps + 1):
        t = i * dt
        err = setpoint - y
        deriv = (err - prev_err) / dt
        u_raw = kp * err + ki * integral + kd * deriv
        u = max(u_min, min(u_max, u_raw))
        # Conditional anti-windup clamping
        if u == u_raw or (u == u_max and err < 0) or (u == u_min and err > 0):
            integral += err * dt
        else:
            saturated_steps += 1
        # Plant Euler integration
        dy = ((plant_gain * u) - (y - y0)) / plant_tau
        y += dy * dt
        if not math.isfinite(y):
            raise ValueError("Simulation diverged to non-finite state")
        if (setpoint >= y0 and y > peak_y) or (setpoint < y0 and y < peak_y):
            peak_y = y
        if abs(y - setpoint) > band:
            last_outside_t = t
        prev_err = err

    overshoot = max(0.0, (peak_y - setpoint) if setpoint >= y0 else (setpoint - peak_y))
    overshoot_pct = (overshoot / step_mag * 100.0) if step_mag > 1e-9 else 0.0
    ss_error = abs(setpoint - y)
    settled = last_outside_t < duration - dt
    settling_s = round(last_outside_t, 4) if settled else None

    os_pass = overshoot_pct <= max_overshoot_pct + 1e-9
    ss_pass = ss_error <= max_ss_error + 1e-9
    settle_pass = True if max_settling_s is None else (settled and last_outside_t <= float(max_settling_s) + 1e-9)

    return {
        "name": spec.get("name", "pid_loop"),
        "steps": steps,
        "dt_s": dt,
        "setpoint": setpoint,
        "final_value": round(y, 5),
        "peak_value": round(peak_y, 5),
        "overshoot_pct": round(overshoot_pct, 4),
        "steady_state_error": round(ss_error, 5),
        "settling_time_s": settling_s,
        "saturated_steps": saturated_steps,
        "overshoot_pass": os_pass,
        "steady_state_pass": ss_pass,
        "settling_pass": settle_pass,
        "pass": os_pass and ss_pass and settle_pass,
    }


# --- 5. Deterministic electrical checks (divider + IPC-2221 ampacity) ---

def ipc2221_max_current_a(trace_width_mm, copper_oz=1.0, temp_rise_c=10.0, external=True):
    if trace_width_mm <= 0 or copper_oz <= 0 or temp_rise_c <= 0:
        raise ValueError("Trace width, copper weight, and temperature rise must be positive")
    width_mils = trace_width_mm / 0.0254
    thickness_mils = copper_oz * 1.378
    area_mils2 = width_mils * thickness_mils
    k = 0.048 if external else 0.024
    return k * (temp_rise_c ** 0.44) * (area_mils2 ** 0.725)


def circuit_divider_check(spec):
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
    max_resistor_p = max((i_max ** 2) * r1_max, (i_max ** 2) * r2_max)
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


# --- 6. KiCad ERC / DRC / Netlist auditor ---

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


# --- 7. FDM G-code auditor ---

def gcode_audit(gcode_path, min_layers=1):
    text = Path(gcode_path).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    layer_changes = extrusion_moves = 0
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


# --- 8. SLA / MSLA .sl1 archive auditor ---

def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decode_png_mask(data, threshold=128):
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
            if ftype == 1 and any(row):
                for i in range(bpp, stride):
                    row[i] = (row[i] + row[i - bpp]) & 0xFF
            elif ftype == 2 and any(prev):
                for i in range(stride):
                    row[i] = (row[i] + prev[i]) & 0xFF
            elif ftype == 3 and (any(row) or any(prev)):
                for i in range(stride):
                    left = row[i - bpp] if i >= bpp else 0
                    row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
            elif ftype == 4 and (any(row) or any(prev)):
                for i in range(stride):
                    left = row[i - bpp] if i >= bpp else 0
                    up = prev[i]
                    up_left = prev[i - bpp] if i >= bpp else 0
                    row[i] = (row[i] + _paeth(left, up, up_left)) & 0xFF
            elif ftype not in (1, 2, 3, 4):
                raise ValueError(f"Unknown PNG filter type {ftype}")

        base = y * width
        if color_type == 0:
            if any(row):
                mask[base:base + width] = bytes(row).translate(thresh_table)
        elif color_type == 3:
            if not palette:
                raise ValueError("Indexed PNG missing PLTE")
            idx_table = bytes(
                1 if (i < len(palette) and max(palette[i]) >= threshold) else 0
                for i in range(256)
            )
            mask[base:base + width] = bytes(row).translate(idx_table)
        elif color_type == 4:
            if any(row):
                mask[base:base + width] = bytes(row[0::2]).translate(thresh_table)
        else:
            if any(row):
                for x in range(width):
                    off = x * bpp
                    mask[base + x] = 1 if max(row[off], row[off + 1], row[off + 2]) >= threshold else 0
        prev = row
    return width, height, mask


def _bounding_box(mask, width, height):
    xs, ys = [], []
    for y in range(height):
        row = mask[y * width:(y + 1) * width]
        if any(row):
            ys.append(y)
            xs.extend((row.find(1), row.rfind(1)))
    return None if not ys else (min(xs), min(ys), max(xs), max(ys))


def _crop_mask(mask, width, box):
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0 + 3, y1 - y0 + 3
    cropped = bytearray(cw * ch)
    for y in range(y0, y1 + 1):
        src_start = y * width + x0
        dst_start = (y - y0 + 1) * cw + 1
        cropped[dst_start:dst_start + (x1 - x0 + 1)] = mask[src_start:src_start + (x1 - x0 + 1)]
    return cw, ch, cropped


def _count_islands_and_cavities(curr_crop, prev_crop, cw, ch):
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
                x, y = p % cw, p // cw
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

    ext = bytearray(n)
    q = deque([0])
    ext[0] = 1
    while q:
        p = q.popleft()
        x, y = p % cw, p // cw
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

    enclosed_dark_pixels = sum(1 for p in range(n) if curr_crop[p] == 0 and not ext[p])
    return unsupported_islands, enclosed_dark_pixels


def sla_audit(sl1_path):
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

        decoded, empty_layers, exposed_pixels = [], [], []
        width = height = global_box = None
        for idx, name in enumerate(layer_files):
            w, h, mask = decode_png_mask(zf.read(name))
            if width is None:
                width, height = w, h
            elif (w, h) != (width, height):
                raise ValueError(f"Layer {name} dimensions {(w, h)} differ from {(width, height)}")
            exposed_pixels.append(mask.count(1))
            box = _bounding_box(mask, w, h)
            if box is None:
                empty_layers.append(idx)
            else:
                global_box = box if global_box is None else (
                    min(global_box[0], box[0]), min(global_box[1], box[1]),
                    max(global_box[2], box[2]), max(global_box[3], box[3]),
                )
            decoded.append(mask)

    if global_box is None:
        raise ValueError("All SLA layers are empty")

    island_layers, cavity_layers = [], []
    prev_crop = None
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
        and not empty_layers and not island_layers and not cavity_layers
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


# --- 9. 3D CGI / VFX Asset Auditor (pure-stdlib GLB / OBJ) ---

def _audit_glb(path, max_triangles=None, require_uvs=True, require_normals=True, min_materials=1):
    raw = Path(path).read_bytes()
    if len(raw) < 20:
        raise ValueError("GLB file too small")
    magic, version, total_length = struct.unpack("<4sII", raw[:12])
    if magic != b"glTF" or version != 2:
        raise ValueError(f"Invalid GLB header (magic={magic!r}, version={version})")
    if total_length != len(raw):
        raise ValueError(f"GLB declared length {total_length} != file size {len(raw)}")

    pos = 12
    gltf_json = None
    bin_chunk = b""
    while pos + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack("<II", raw[pos:pos + 8])
        chunk_data = raw[pos + 8:pos + 8 + chunk_len]
        pos += 8 + chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            gltf_json = json.loads(chunk_data.decode("utf-8"))
        elif chunk_type == 0x004E4942:  # BIN
            bin_chunk = chunk_data
    if gltf_json is None:
        raise ValueError("GLB missing JSON chunk")

    accessors = gltf_json.get("accessors", [])
    meshes = gltf_json.get("meshes", [])
    materials = gltf_json.get("materials", [])
    nodes = gltf_json.get("nodes", [])
    if not meshes:
        raise ValueError("GLB contains no meshes")

    total_vertices = total_triangles = 0
    primitives_count = 0
    all_have_normals = True
    all_have_uvs = True
    bb_min = [math.inf, math.inf, math.inf]
    bb_max = [-math.inf, -math.inf, -math.inf]
    non_finite_bounds = False

    for mesh in meshes:
        for prim in mesh.get("primitives", []):
            primitives_count += 1
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                raise ValueError("GLB primitive missing POSITION attribute")
            pos_acc = accessors[attrs["POSITION"]]
            vcount = int(pos_acc["count"])
            total_vertices += vcount
            if "min" in pos_acc and "max" in pos_acc:
                for i in range(3):
                    lo, hi = float(pos_acc["min"][i]), float(pos_acc["max"][i])
                    if not (math.isfinite(lo) and math.isfinite(hi)):
                        non_finite_bounds = True
                    bb_min[i] = min(bb_min[i], lo)
                    bb_max[i] = max(bb_max[i], hi)
            if "NORMAL" not in attrs:
                all_have_normals = False
            if "TEXCOORD_0" not in attrs:
                all_have_uvs = False
            mode = prim.get("mode", 4)
            if "indices" in prim:
                icount = int(accessors[prim["indices"]]["count"])
            else:
                icount = vcount
            if mode == 4:
                total_triangles += icount // 3

    extents = [round(bb_max[i] - bb_min[i], 5) for i in range(3)] if all(math.isfinite(v) for v in bb_min) else None
    center = [round(0.5 * (bb_min[i] + bb_max[i]), 5) for i in range(3)] if extents else None
    tri_ok = True if max_triangles is None else (total_triangles <= max_triangles)
    uv_ok = (not require_uvs) or all_have_uvs
    norm_ok = (not require_normals) or all_have_normals
    mat_ok = len(materials) >= min_materials
    passed = (
        total_triangles > 0
        and not non_finite_bounds
        and bool(extents)
        and all(e > 0 for e in extents)
        and tri_ok and uv_ok and norm_ok and mat_ok
    )
    return {
        "file": str(path),
        "format": "glb",
        "gltf_version": gltf_json.get("asset", {}).get("version"),
        "generator": gltf_json.get("asset", {}).get("generator"),
        "byte_size": len(raw),
        "bin_chunk_bytes": len(bin_chunk),
        "node_count": len(nodes),
        "mesh_count": len(meshes),
        "primitive_count": primitives_count,
        "material_count": len(materials),
        "material_names": [m.get("name", f"mat_{i}") for i, m in enumerate(materials)],
        "vertex_count": total_vertices,
        "triangle_count": total_triangles,
        "has_normals": all_have_normals,
        "has_uvs": all_have_uvs,
        "bounds_min": [round(v, 5) for v in bb_min] if extents else None,
        "bounds_max": [round(v, 5) for v in bb_max] if extents else None,
        "extents": extents,
        "center": center,
        "triangle_budget_pass": tri_ok,
        "pass": passed,
    }


def _audit_obj(path, max_triangles=None, require_uvs=True, require_normals=True, min_materials=1):
    verts = normals = uvs = tris = 0
    materials = set()
    objects = set()
    bb_min = [math.inf, math.inf, math.inf]
    bb_max = [-math.inf, -math.inf, -math.inf]
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("v "):
            parts = s.split()
            coords = [float(parts[1]), float(parts[2]), float(parts[3])]
            if not all(math.isfinite(c) for c in coords):
                raise ValueError("Non-finite vertex in OBJ")
            verts += 1
            for i in range(3):
                bb_min[i] = min(bb_min[i], coords[i])
                bb_max[i] = max(bb_max[i], coords[i])
        elif s.startswith("vn "):
            normals += 1
        elif s.startswith("vt "):
            uvs += 1
        elif s.startswith("f "):
            n = len(s.split()) - 1
            if n >= 3:
                tris += n - 2
        elif s.startswith("usemtl "):
            materials.add(s.split(None, 1)[1].strip())
        elif s.startswith(("o ", "g ")):
            objects.add(s.split(None, 1)[1].strip())
    extents = [round(bb_max[i] - bb_min[i], 5) for i in range(3)] if verts else None
    center = [round(0.5 * (bb_min[i] + bb_max[i]), 5) for i in range(3)] if extents else None
    tri_ok = True if max_triangles is None else (tris <= max_triangles)
    uv_ok = (not require_uvs) or (uvs > 0)
    norm_ok = (not require_normals) or (normals > 0)
    mat_ok = len(materials) >= min_materials
    passed = tris > 0 and bool(extents) and all(e > 0 for e in extents) and tri_ok and uv_ok and norm_ok and mat_ok
    return {
        "file": str(path),
        "format": "obj",
        "object_groups": sorted(objects),
        "material_count": len(materials),
        "material_names": sorted(materials),
        "vertex_count": verts,
        "triangle_count": tris,
        "has_normals": normals > 0,
        "has_uvs": uvs > 0,
        "extents": extents,
        "center": center,
        "triangle_budget_pass": tri_ok,
        "pass": passed,
    }


def asset_audit(path, max_triangles=None, require_uvs=True, require_normals=True, min_materials=1):
    suffix = Path(path).suffix.lower()
    if suffix == ".glb":
        return _audit_glb(path, max_triangles, require_uvs, require_normals, min_materials)
    if suffix == ".obj":
        return _audit_obj(path, max_triangles, require_uvs, require_normals, min_materials)
    raise ValueError(f"Unsupported 3D asset extension {suffix!r} (expected .glb or .obj)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("tolerance", help="Worst-case and RSS 1D tolerance stack-up").add_argument("spec", type=Path)
    sub.add_parser("structural", help="Euler-Bernoulli beam bending & safety factor").add_argument("spec", type=Path)
    sub.add_parser("thermal", help="Lumped steady-state thermal resistance stack check").add_argument("spec", type=Path)
    sub.add_parser("control-sim", help="Discrete-time PID closed-loop step-response simulation").add_argument("spec", type=Path)
    sub.add_parser("circuit", help="Deterministic DC voltage divider and IPC-2221 check").add_argument("spec", type=Path)

    p_ki = sub.add_parser("kicad-audit", help="Verify KiCad ERC, DRC, and netlist outputs")
    p_ki.add_argument("--erc", type=Path)
    p_ki.add_argument("--drc", type=Path)
    p_ki.add_argument("--netlist", type=Path)
    p_ki.add_argument("--expected-nets", type=Path)

    p_gc = sub.add_parser("gcode-audit", help="Audit an FDM G-code file")
    p_gc.add_argument("gcode", type=Path)
    p_gc.add_argument("--min-layers", type=int, default=1)

    sub.add_parser("sla-audit", help="Audit a PrusaSlicer .sl1 SLA archive").add_argument("sl1", type=Path)

    p_ast = sub.add_parser("asset-audit", help="Audit a .glb (glTF 2.0) or .obj 3D CGI asset")
    p_ast.add_argument("asset", type=Path)
    p_ast.add_argument("--max-triangles", type=int)
    p_ast.add_argument("--min-materials", type=int, default=1)
    p_ast.add_argument("--no-require-uvs", action="store_true")
    p_ast.add_argument("--no-require-normals", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "tolerance":
            out = tolerance_stack(load_json(args.spec))
            ok = out["worst_case_pass"]
        elif args.command == "structural":
            out = structural_beam_check(load_json(args.spec))
            ok = out["pass"]
        elif args.command == "thermal":
            out = thermal_network_check(load_json(args.spec))
            ok = out["pass"]
        elif args.command == "control-sim":
            out = control_sim_check(load_json(args.spec))
            ok = out["pass"]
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
        elif args.command == "sla-audit":
            out = sla_audit(args.sl1)
            ok = out["pass"]
        else:
            out = asset_audit(
                args.asset,
                max_triangles=args.max_triangles,
                require_uvs=not args.no_require_uvs,
                require_normals=not args.no_require_normals,
                min_materials=args.min_materials,
            )
            ok = out["pass"]
        print(dump(out), end="")
        if not ok:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, ET.ParseError, zlib.error, struct.error) as exc:
        parser.exit(1, f"checks: {exc}\n")


if __name__ == "__main__":
    main()

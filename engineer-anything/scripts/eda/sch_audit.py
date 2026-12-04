#!/usr/bin/env python3
"""Pure-stdlib semantic KiCad schematic (.kicad_sch) & design.json analyzer.

Performs deterministic electrical design review without GUI plugins:
  - Power rail & regulator topology tracing (including adjustable feedback divider Vout math)
  - USB-C 5V sink CC1/CC2 5.1k pull-down verification
  - Communication bus detection (I2C pull-ups, SPI, UART, CAN)
  - IC supply decoupling capacitor coverage
  - Passive subcircuit recognition (voltage dividers, RC low-pass filters, crystal load caps)
  - BOM / MPN / footprint hygiene audit

Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

EDA_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = EDA_DIR.parent
for d in (EDA_DIR, SCRIPTS_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import sexpr  # noqa: E402

SI_PREFIXES = {
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "m": 1e-3,
    "": 1.0,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "G": 1e9,
}

POWER_GND_PAT = re.compile(r"^(?:gnd|agnd|dgnd|pgnd|vss|vssa|gnda|0v)$", re.I)
POWER_POS_PAT = re.compile(r"^(?:vbus|vbat|vin|vcc|vdd|vdda|avdd|\+\d+(?:v\d*|\.\d+v?)|3v3|5v|12v|24v|1v8|2v5)$", re.I)
I2C_SDA_PAT = re.compile(r"(?:^|[_/])sda(?:[_0-9]|$)", re.I)
I2C_SCL_PAT = re.compile(r"(?:^|[_/])scl(?:[_0-9]|$)", re.I)
USB_CC_PAT = re.compile(r"(?:^|[_/])cc([12])(?:$|[_/])", re.I)
PLACEHOLDER_PAT = re.compile(r"^(?:tbd|todo|\?+|xxx|placeholder|unassigned|none)$", re.I)

# Known common adjustable regulator reference voltages (V)
KNOWN_VREF = {
    "lm317": 1.25,
    "ams1117-adj": 1.25,
    "lm1117-adj": 1.25,
    "tps54302": 0.596,
    "tps563201": 0.768,
    "mp1584": 0.8,
    "mp2315": 0.8,
    "lt3045": 0.0,
    "lm2596-adj": 1.23,
    "tlv700": None,
}


def parse_si_value(text, kind="any"):
    """Parse engineering values like '4.7k', '4k7', '100nF', '10uF 16V X5R', '5.1k 1%', '22pF'."""
    if not text:
        return None
    s = str(text).strip()
    # Shorthand European/engineering notation e.g. 4k7, 10R, 2M2, 4u7, 100n
    m_short = re.search(r"\b(\d+)([pnuµmkKMRr])(\d+)\b", s)
    if m_short:
        whole, unit, frac = m_short.groups()
        val = float(f"{whole}.{frac}")
        if unit in ("R", "r"):
            return val
        if unit in SI_PREFIXES:
            return val * SI_PREFIXES[unit]

    unit_pat = r"(?:ohm|Ω|r|f|h)?"
    if kind == "R":
        unit_pat = r"(?:ohm|Ω|r)?"
    elif kind == "C":
        unit_pat = r"f?"
    elif kind == "L":
        unit_pat = r"h?"

    m = re.search(rf"\b(\d+(?:\.\d+)?)\s*([pnuµmkKMG]?){unit_pat}\b", s, re.I)
    if not m:
        return None
    num = float(m.group(1))
    prefix = m.group(2)
    # Handle case-sensitivity for m (milli) vs M (mega)
    if prefix == "M":
        scale = 1e6
    elif prefix == "m":
        scale = 1e-3
    else:
        scale = SI_PREFIXES.get(prefix, SI_PREFIXES.get(prefix.lower(), 1.0))
    return num * scale


def parse_rail_voltage(net_name):
    """Infer nominal DC voltage from standard rail names (+3V3, +5V, VBUS, 12V, +1V8, GND)."""
    if not net_name:
        return None
    n = net_name.strip().lstrip("/")
    if POWER_GND_PAT.match(n):
        return 0.0
    if n.upper() == "VBUS":
        return 5.0
    m = re.match(r"^\+?(\d+)v(\d+)$", n, re.I)
    if m:
        return float(f"{m.group(1)}.{m.group(2)}")
    m2 = re.match(r"^\+?(\d+(?:\.\d+)?)v$", n, re.I)
    if m2:
        return float(m2.group(1))
    return None


def _component_kind(ref, lib_id=""):
    r = ref.upper()
    lid = lib_id.lower()
    if r.startswith("#PWR") or r.startswith("#FLG") or lid.startswith("power:"):
        return "power"
    if r.startswith("H") or "mountinghole" in lid or "mechanical:" in lid:
        return "mechanical"
    if r.startswith("R") and not r.startswith("RN"):
        return "resistor"
    if r.startswith("C"):
        return "capacitor"
    if r.startswith("L"):
        return "inductor"
    if r.startswith("Y") or r.startswith("X") or "crystal" in lid:
        return "crystal"
    if r.startswith("F") or "fuse" in lid:
        return "fuse"
    if r.startswith("D") or "diode" in lid or "led" in lid:
        return "diode"
    if r.startswith("J") or r.startswith("P") or "connector" in lid:
        return "connector"
    if r.startswith("SW") or "switch" in lid:
        return "switch"
    if r.startswith("U") or r.startswith("IC"):
        return "ic"
    return "other"


def _load_from_design_json(path):
    """Normalize EngineerAnything design.json into canonical schematic graph."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    components = []
    nets = defaultdict(list)
    for comp in data.get("components", []):
        ref = comp["ref"]
        lib_id = comp.get("lib_id", "")
        val = comp.get("value", "")
        fp = comp.get("footprint", "")
        fields = comp.get("fields", {})
        pins = comp.get("pins", {})
        kind = _component_kind(ref, lib_id)
        if comp.get("exclude_from_bom"):
            kind = "mechanical" if kind == "other" else kind
        c_obj = {
            "ref": ref,
            "lib_id": lib_id,
            "value": val,
            "footprint": fp,
            "mpn": fields.get("MPN", ""),
            "manufacturer": fields.get("Manufacturer", ""),
            "exclude_from_bom": bool(comp.get("exclude_from_bom", False)),
            "kind": kind,
            "pins": dict(pins),
            "fields": dict(fields),
        }
        components.append(c_obj)
        for pin_name, net_name in pins.items():
            nets[net_name].append({"ref": ref, "pin": str(pin_name), "kind": kind})
    return {
        "source_format": "design.json",
        "title": data.get("title", Path(path).stem),
        "components": components,
        "nets": dict(nets),
    }


def _pt_key(x, y):
    return (round(float(x), 2), round(float(y), 2))


def _load_from_kicad_sch(path):
    """Parse a KiCad 6-10 .kicad_sch S-expression schematic into canonical schematic graph."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    if "(kicad_sch" not in text:
        raise ValueError(f"{path} does not appear to be a KiCad .kicad_sch file")
    tree = sexpr.parse(text)

    # 1. Extract lib_symbols pin local offsets so we can map symbol pins to schematic coordinates
    lib_pins = {}
    lib_syms = sexpr.child(tree, "lib_symbols")
    if lib_syms:
        for sym in sexpr.children(lib_syms, "symbol"):
            lib_id = sexpr.unq(sym[1])
            pins = []
            # Pins can live on sym directly or inside sub-symbols (unit_0_1, unit_1_1)
            containers = [sym, *sexpr.children(sym, "symbol")]
            for cont in containers:
                for p in sexpr.children(cont, "pin"):
                    at = sexpr.child(p, "at")
                    num = sexpr.child(p, "number")
                    name = sexpr.child(p, "name")
                    if at and num:
                        px, py = float(at[1]), float(at[2])
                        p_num = sexpr.unq(num[1])
                        p_name = sexpr.unq(name[1]) if name else p_num
                        pins.append((p_num, p_name, px, py))
            lib_pins[lib_id] = pins

    # 2. Build connectivity union-find over wire endpoints, junctions, labels, and symbol pins
    parent = {}

    def find(node):
        while parent.get(node, node) != node:
            parent[node] = parent.get(parent[node], parent[node])
            node = parent[node]
        return node

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for wire in sexpr.children(tree, "wire"):
        pts = sexpr.child(wire, "pts")
        if pts:
            xys = sexpr.children(pts, "xy")
            if len(xys) >= 2:
                p0 = _pt_key(xys[0][1], xys[0][2])
                for xy in xys[1:]:
                    p1 = _pt_key(xy[1], xy[2])
                    union(p0, p1)
                    p0 = p1

    # Labels (local, global, hierarchical) and power symbols tie coordinates to named nets
    named_net_nodes = []
    for ltype in ("label", "global_label", "hierarchical_label"):
        for lbl in sexpr.children(tree, ltype):
            name = sexpr.unq(lbl[1])
            at = sexpr.child(lbl, "at")
            if at:
                pt = _pt_key(at[1], at[2])
                named_net_nodes.append((pt, name))
                union(pt, ("NET", name))

    # 3. Parse placed symbol instances
    components = []
    pin_locations = []  # (coord, ref, pin_label, kind)

    for sym in sexpr.children(tree, "symbol"):
        lib_id_node = sexpr.child(sym, "lib_id")
        if not lib_id_node:
            continue
        lib_id = sexpr.unq(lib_id_node[1])
        at = sexpr.child(sym, "at")
        sx = float(at[1]) if at else 0.0
        sy = float(at[2]) if at else 0.0
        angle = float(at[3]) if (at and len(at) > 3) else 0.0
        mirror_node = sexpr.child(sym, "mirror")
        mirror = mirror_node[1] if mirror_node and len(mirror_node) > 1 else None

        props = {}
        for pr in sexpr.children(sym, "property"):
            if len(pr) >= 3:
                props[sexpr.unq(pr[1])] = sexpr.unq(pr[2])

        ref = props.get("Reference", "?")
        val = props.get("Value", "")
        fp = props.get("Footprint", "")
        kind = _component_kind(ref, lib_id)

        rad = math.radians(angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)

        sym_pins = lib_pins.get(lib_id, [])
        for p_num, p_name, lx, ly in sym_pins:
            # KiCad schematic coordinates have Y pointing down; library Y points up
            tx, ty = lx, ly
            if mirror == "x":
                ty = -ty
            elif mirror == "y":
                tx = -tx
            rx = tx * cos_a - ty * sin_a
            ry = tx * sin_a + ty * cos_a
            wx, wy = sx + rx, sy - ry
            pt = _pt_key(wx, wy)
            if kind == "power":
                net_name = val or lib_id.split(":")[-1]
                named_net_nodes.append((pt, net_name))
                union(pt, ("NET", net_name))
            else:
                pin_lbl = p_name if (p_name and p_name != "~") else p_num
                pin_locations.append((pt, ref, pin_lbl, kind))

        if kind == "power":
            continue

        components.append({
            "ref": ref,
            "lib_id": lib_id,
            "value": val,
            "footprint": fp,
            "mpn": props.get("MPN", props.get("Mfr Part #", "")),
            "manufacturer": props.get("Manufacturer", ""),
            "exclude_from_bom": kind == "mechanical",
            "kind": kind,
            "pins": {},
            "fields": props,
        })

    # Map connected components to net names
    root_to_net = {}
    for pt, name in named_net_nodes:
        root_to_net[find(pt)] = name
        root_to_net[find(("NET", name))] = name

    comp_by_ref = {c["ref"]: c for c in components}
    nets = defaultdict(list)
    anon_idx = 1
    for pt, ref, pin_lbl, kind in pin_locations:
        r = find(pt)
        if r not in root_to_net:
            root_to_net[r] = f"Net-({ref}-Pad{pin_lbl})" if anon_idx else f"NET_{anon_idx}"
            anon_idx += 1
        net_name = root_to_net[r]
        comp_by_ref[ref]["pins"][pin_lbl] = net_name
        nets[net_name].append({"ref": ref, "pin": pin_lbl, "kind": kind})

    return {
        "source_format": "kicad_sch",
        "title": Path(path).stem,
        "components": components,
        "nets": dict(nets),
    }


def audit_schematic(path, require_mpn=False):
    """Run full semantic electrical, power-tree, bus, subcircuit, and BOM audit."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        sch = _load_from_design_json(path)
    else:
        sch = _load_from_kicad_sch(path)

    components = sch["components"]
    nets = sch["nets"]
    findings = []

    def add(fid, severity, issue, recommendation, ref=None):
        entry = {"id": fid, "severity": severity, "issue": issue, "recommendation": recommendation}
        if ref:
            entry["ref"] = ref
        findings.append(entry)

    # 1. Identify power rails and ground nets
    power_rails = {}
    gnd_nets = set()
    for net_name in nets:
        v = parse_rail_voltage(net_name)
        if v == 0.0:
            gnd_nets.add(net_name)
            power_rails[net_name] = 0.0
        elif v is not None:
            power_rails[net_name] = v
        elif POWER_POS_PAT.match(net_name.lstrip("/")):
            power_rails[net_name] = None

    # 2. USB-C CC1/CC2 5.1k pull-down check
    usb_connectors = [
        c for c in components
        if "usb_c" in c["lib_id"].lower() or "usb-c" in c["value"].lower() or any(USB_CC_PAT.search(p) for p in c["pins"])
    ]
    resistors = [c for c in components if c["kind"] == "resistor"]
    capacitors = [c for c in components if c["kind"] == "capacitor"]

    usb_cc_report = []
    for uconn in usb_connectors:
        for pin_name, net_name in uconn["pins"].items():
            if USB_CC_PAT.search(pin_name) or USB_CC_PAT.search(net_name):
                matched_r = []
                for r in resistors:
                    r_nets = set(r["pins"].values())
                    if net_name in r_nets and (r_nets & gnd_nets):
                        ohms = parse_si_value(r["value"], kind="R")
                        matched_r.append({"ref": r["ref"], "value": r["value"], "ohms": ohms})
                if not matched_r:
                    add(
                        "SCH-USBC-001", "block",
                        f"USB-C {uconn['ref']} pin {pin_name} (net {net_name}) missing 5.1k pull-down resistor to GND",
                        "Add dedicated 5.1k 1% resistor from CC1 and CC2 independently to GND for USB-C 5V sink negotiation.",
                        ref=uconn["ref"],
                    )
                else:
                    ok_val = any(m["ohms"] is not None and 4800.0 <= m["ohms"] <= 5400.0 for m in matched_r)
                    if not ok_val:
                        add(
                            "SCH-USBC-002", "block",
                            f"USB-C {uconn['ref']} {pin_name} pull-down resistor value out of 5.1k +/-5% spec: {matched_r}",
                            "Use 5.1 kOhm 1% resistors on CC1 and CC2 to GND.",
                            ref=uconn["ref"],
                        )
                usb_cc_report.append({"connector": uconn["ref"], "pin": pin_name, "net": net_name, "pulldowns": matched_r})

    # 3. I2C bus detection & pull-up resistor check
    i2c_nets = [n for n in nets if I2C_SDA_PAT.search(n) or I2C_SCL_PAT.search(n)]
    i2c_report = []
    pos_rails = {n for n, v in power_rails.items() if v is None or v > 0}
    for net_name in sorted(i2c_nets):
        pullups = []
        for r in resistors:
            r_nets = set(r["pins"].values())
            if net_name in r_nets and (r_nets & pos_rails):
                ohms = parse_si_value(r["value"], kind="R")
                pullups.append({"ref": r["ref"], "value": r["value"], "ohms": ohms})
        if not pullups:
            add(
                "SCH-I2C-001", "block",
                f"I2C bus net {net_name!r} has no detected pull-up resistor to a positive supply rail",
                "Add a 2.2k - 10k pull-up resistor (typically 4.7k for 100-400 kHz) to the bus logic rail.",
            )
        else:
            for pu in pullups:
                if pu["ohms"] is not None and (pu["ohms"] < 1000.0 or pu["ohms"] > 20000.0):
                    add(
                        "SCH-I2C-002", "warn",
                        f"I2C pull-up {pu['ref']} on {net_name!r} has unusual value {pu['value']} ({pu['ohms']} ohm)",
                        "Typical I2C pull-ups are 1.8k - 10k depending on bus capacitance and speed.",
                        ref=pu["ref"],
                    )
        i2c_report.append({"net": net_name, "pullups": pullups})

    # 4. IC supply decoupling coverage
    decoupled_rails = defaultdict(list)
    for c in capacitors:
        c_nets = set(c["pins"].values())
        if c_nets & gnd_nets:
            for other in c_nets - gnd_nets:
                decoupled_rails[other].append({
                    "ref": c["ref"],
                    "value": c["value"],
                    "farads": parse_si_value(c["value"], kind="C"),
                })

    ics = [c for c in components if c["kind"] == "ic"]
    ic_decoupling_report = []
    for ic in ics:
        supply_nets = sorted({
            net_name for pin_name, net_name in ic["pins"].items()
            if (net_name in pos_rails or re.match(r"^(?:vdd|vcc|vdda|avdd|vin|vcap)", pin_name, re.I))
            and net_name not in gnd_nets
        })
        missing = [n for n in supply_nets if not decoupled_rails.get(n)]
        if missing:
            add(
                "SCH-DEC-001", "warn",
                f"IC {ic['ref']} ({ic['value']}) supply rail(s) {missing} have no decoupling capacitor to GND",
                "Place a 100nF (or datasheet-specified) ceramic decoupling capacitor close to each IC supply pin.",
                ref=ic["ref"],
            )
        ic_decoupling_report.append({
            "ref": ic["ref"],
            "value": ic["value"],
            "supply_rails": supply_nets,
            "missing_decoupling": missing,
        })

    # 5. Subcircuit detection: voltage dividers, adjustable regulator feedback, RC filters, crystals
    voltage_dividers = []
    rc_filters = []
    regulator_checks = []

    # Map resistor adjacency for two-pin resistors
    two_pin_r = []
    for r in resistors:
        nlist = list(r["pins"].values())
        if len(nlist) == 2:
            ohms = parse_si_value(r["value"], kind="R")
            if ohms and ohms > 0:
                two_pin_r.append((r, nlist[0], nlist[1], ohms))

    # Voltage dividers: R_top (src -> mid) + R_bot (mid -> GND)
    for r_top, a1, a2, ohms_top in two_pin_r:
        for r_bot, b1, b2, ohms_bot in two_pin_r:
            if r_top["ref"] == r_bot["ref"]:
                continue
            bot_nets = {b1, b2}
            if not (bot_nets & gnd_nets):
                continue
            mid = next((n for n in bot_nets if n not in gnd_nets), None)
            if not mid or mid in pos_rails or mid in gnd_nets:
                continue
            top_nets = {a1, a2}
            if mid not in top_nets:
                continue
            src = next((n for n in top_nets if n != mid), None)
            if not src or src in gnd_nets:
                continue
            ratio = ohms_bot / (ohms_top + ohms_bot)
            r_th = (ohms_top * ohms_bot) / (ohms_top + ohms_bot)
            v_src = parse_rail_voltage(src)
            v_mid = round(v_src * ratio, 4) if v_src is not None else None
            entry = {
                "r_top": r_top["ref"], "r_top_ohm": ohms_top,
                "r_bot": r_bot["ref"], "r_bot_ohm": ohms_bot,
                "source_net": src, "mid_net": mid,
                "ratio": round(ratio, 6),
                "thevenin_ohm": round(r_th, 2),
                "estimated_v_mid": v_mid,
            }
            voltage_dividers.append(entry)

            # Check if mid_net feeds a regulator FB/ADJ pin
            for conn in nets.get(mid, []):
                if conn["kind"] == "ic" and re.match(r"^(?:fb|adj|vfb|sense)$", conn["pin"], re.I):
                    ic = next((x for x in ics if x["ref"] == conn["ref"]), None)
                    vref = None
                    if ic:
                        vlow = (ic["value"] + " " + ic["lib_id"]).lower()
                        for key, vr in KNOWN_VREF.items():
                            if key in vlow:
                                vref = vr
                                break
                    if vref and vref > 0:
                        vout_calc = round(vref * (1.0 + ohms_top / ohms_bot), 4)
                        vout_target = parse_rail_voltage(src)
                        reg_entry = {
                            "regulator": conn["ref"],
                            "vref_v": vref,
                            "computed_vout_v": vout_calc,
                            "target_rail": src,
                            "target_v": vout_target,
                        }
                        if vout_target is not None and abs(vout_calc - vout_target) / max(vout_target, 0.1) > 0.05:
                            add(
                                "SCH-REG-001", "block",
                                f"Regulator {conn['ref']} feedback divider computes {vout_calc} V vs target rail {src} ({vout_target} V)",
                                "Recalculate feedback divider R_top/R_bot against the regulator datasheet Vref.",
                                ref=conn["ref"],
                            )
                        regulator_checks.append(reg_entry)

    # RC low-pass filters: R (in -> out) + C (out -> GND)
    for r, a1, a2, ohms in two_pin_r:
        for c in capacitors:
            c_nets = set(c["pins"].values())
            if not (c_nets & gnd_nets):
                continue
            node = next((n for n in c_nets if n not in gnd_nets), None)
            if not node or node in pos_rails or node in gnd_nets:
                continue
            if node in (a1, a2):
                farads = parse_si_value(c["value"], kind="C")
                if farads and farads > 0:
                    fc_hz = 1.0 / (2.0 * math.pi * ohms * farads)
                    rc_filters.append({
                        "resistor": r["ref"], "ohms": ohms,
                        "capacitor": c["ref"], "farads": farads,
                        "node": node, "cutoff_hz": round(fc_hz, 3),
                    })

    # Crystal load-capacitor check
    crystals = [c for c in components if c["kind"] == "crystal"]
    crystal_report = []
    for y in crystals:
        y_nets = [n for n in set(y["pins"].values()) if n not in gnd_nets and n not in pos_rails]
        load_caps = []
        for yn in y_nets:
            caps_on_yn = [
                {"ref": c["ref"], "value": c["value"], "farads": parse_si_value(c["value"], kind="C")}
                for c in capacitors
                if yn in set(c["pins"].values()) and (set(c["pins"].values()) & gnd_nets)
            ]
            load_caps.extend(caps_on_yn)
        if len(y_nets) >= 2 and len(load_caps) < 2:
            add(
                "SCH-XTAL-001", "warn",
                f"Crystal {y['ref']} ({y['value']}) missing balanced pair of load capacitors to GND (found {len(load_caps)})",
                "Add matched C_L1/C_L2 capacitors to GND sized via C_L1 = C_L2 = 2*(C_L - C_stray).",
                ref=y["ref"],
            )
        crystal_report.append({"ref": y["ref"], "value": y["value"], "load_caps": load_caps})

    # 6. BOM / MPN / Footprint / Placeholder hygiene
    bom_issues = 0
    for c in components:
        if c["exclude_from_bom"] or c["kind"] in ("power", "mechanical"):
            continue
        if PLACEHOLDER_PAT.match(str(c["value"]).strip()):
            bom_issues += 1
            add(
                "SCH-BOM-001", "block",
                f"Component {c['ref']} has placeholder value {c['value']!r}",
                "Replace placeholder value with verified part specification from datasheet.",
                ref=c["ref"],
            )
        if not str(c["footprint"]).strip() and sch["source_format"] == "kicad_sch":
            bom_issues += 1
            add(
                "SCH-BOM-002", "warn",
                f"Component {c['ref']} ({c['value']}) has no footprint assigned",
                "Assign a verified IPC-7351 / KiCad footprint before PCB layout.",
                ref=c["ref"],
            )
        if require_mpn and not str(c["mpn"]).strip():
            bom_issues += 1
            add(
                "SCH-BOM-003", "block",
                f"Component {c['ref']} ({c['value']}) missing Manufacturer Part Number (MPN)",
                "Specify exact MPN and manufacturer verified against primary datasheet.",
                ref=c["ref"],
            )
        if "LCSC" in c.get("fields", {}) and not c.get("fields", {}).get("Quote_Date"):
            add(
                "SCH-BOM-004", "warn",
                f"Component {c['ref']} contains an undated LCSC code; supplier SKUs should come from dated live quotes",
                "Record live quote date or remove unverified distributor codes from schematic source.",
                ref=c["ref"],
            )

    blockers = [f for f in findings if f["severity"] == "block"]
    metrics = {
        "file": str(path),
        "source_format": sch["source_format"],
        "title": sch["title"],
        "component_count": len(components),
        "net_count": len(nets),
        "power_rails": power_rails,
        "usb_c_checks": usb_cc_report,
        "i2c_buses": i2c_report,
        "ic_decoupling": ic_decoupling_report,
        "voltage_dividers": voltage_dividers,
        "regulator_checks": regulator_checks,
        "rc_filters": rc_filters,
        "crystals": crystal_report,
        "bom_hygiene_issues": bom_issues,
    }
    return cap_rt.make_adapter_result(
        capability_id="eda.schematic.semantic-audit",
        passed=(len(blockers) == 0),
        metrics=metrics,
        findings=findings,
        evidence_artifacts=[str(path)],
        provenance={
            "origin": "native",
            "license": "MIT",
            "attribution": "EngineerAnything (semantic schematic/power-tree/bus audit paradigm inspired by aklofas/kicad-happy MIT)",
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic", type=Path, help="Input .kicad_sch or design.json file")
    parser.add_argument("--require-mpn", action="store_true", help="Fail if any BOM component lacks an MPN")
    args = parser.parse_args()
    try:
        res = audit_schematic(args.schematic, require_mpn=args.require_mpn)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"sch_audit: {exc}\n")


if __name__ == "__main__":
    main()

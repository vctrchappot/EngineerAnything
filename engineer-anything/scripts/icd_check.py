#!/usr/bin/env python3
"""Deterministic Cross-Disciplinary Interface Control Document (ICD) & System Contract Validator.

Validates interfaces.json (and optional cross-domain layout/design/PCB artifacts):
  - Coordinate frame right-handedness, units, and transform completeness
  - Mechanical 3D AABB keepout collision checks & PCB-to-enclosure mount parity
  - Electrical rail voltage compatibility (flags over-voltage domain crossings without level shifting)
  - I2C 7-bit bus address collision detection & MCU pin-mux conflict detection
  - Firmware-Software heartbeat/watchdog ratio sanity (watchdog_ms >= 2 * heartbeat_ms)
  - Anti-placeholder / anti-shortcut gate for promoted digital+ projects

Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402

ALLOWED_UNITS = {"mm", "m", "in", "cm"}
PLACEHOLDER_STRINGS = {"choose datum", "choose signed axes", "tbd", "todo", "placeholder", "xxx"}


def _is_placeholder(val):
    if not isinstance(val, str):
        return False
    low = val.strip().lower()
    return not low or low in PLACEHOLDER_STRINGS or low.startswith("choose ")


def _parse_voltage(val):
    if isinstance(val, (int, float)):
        return float(val)
    if not isinstance(val, str):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*v", val.lower())
    if m:
        return float(m.group(1))
    m2 = re.search(r"(\d+)v(\d+)", val.lower())
    if m2:
        return float(f"{m2.group(1)}.{m2.group(2)}")
    return None


def _boxes_overlap_3d(a, b, eps=1e-6):
    """Check strict 3D AABB overlap given [xmin, ymin, zmin, xmax, ymax, zmax]."""
    return (
        a[0] < b[3] - eps and a[3] > b[0] + eps
        and a[1] < b[4] - eps and a[4] > b[1] + eps
        and a[2] < b[5] - eps and a[5] > b[2] + eps
    )


def _norm_box(obj):
    if "aabb_mm" in obj and isinstance(obj["aabb_mm"], list) and len(obj["aabb_mm"]) == 6:
        return [float(v) for v in obj["aabb_mm"]]
    keys = ("x_min_mm", "y_min_mm", "z_min_mm", "x_max_mm", "y_max_mm", "z_max_mm")
    if all(k in obj for k in keys):
        return [float(obj[k]) for k in keys]
    return None


def validate_icd(
    icd_path,
    stage="digital",
    design_path=None,
    layout_path=None,
    pcb_interface_path=None,
):
    icd_path = Path(icd_path)
    icd = json.loads(icd_path.read_text(encoding="utf-8"))
    findings = []

    def add(fid, severity, issue, recommendation, discipline="systems-industrial-design"):
        findings.append({
            "id": fid,
            "severity": severity,
            "discipline": discipline,
            "issue": issue,
            "recommendation": recommendation,
        })

    # 1. Units and Coordinate Frame
    units = icd.get("units")
    if units not in ALLOWED_UNITS:
        add("ICD-FRAME-001", "block", f"Invalid or missing units {units!r} (expected one of {sorted(ALLOWED_UNITS)})", "Set units to 'mm' (standard mechanical/PCB) or 'm' (robotics/CGI).", "mechanical-cad")

    frame = icd.get("frame", {})
    if frame.get("handedness") != "right":
        add("ICD-FRAME-002", "block", f"Coordinate frame handedness must be 'right', got {frame.get('handedness')!r}", "Use a right-handed Cartesian coordinate frame across CAD, PCB, and robotics.", "mechanical-cad")

    enforce_no_placeholders = stage in ("digital", "prototype", "physical", "production")
    for fk in ("origin", "axes"):
        if _is_placeholder(frame.get(fk, "")):
            sev = "block" if enforce_no_placeholders else "warn"
            add("ICD-FRAME-003", sev, f"Unresolved placeholder in frame.{fk}: {frame.get(fk)!r}", "Define explicit datum origin and signed axis mapping before digital promotion.", "mechanical-cad")

    mech = icd.get("mechanical", {})
    elec = icd.get("electrical", {})
    sw = icd.get("software", {})
    fw = icd.get("firmware", {})

    # 2. Cross-domain transform requirement when both mechanical & electrical are populated
    has_mech = bool(mech.get("mounting") or mech.get("keepouts"))
    has_elec = bool(elec.get("rails") or elec.get("connectors") or elec.get("buses"))
    if has_mech and has_elec and not mech.get("transforms"):
        add("ICD-XFORM-001", "warn", "Both mechanical and electrical sections are populated but mechanical.transforms is empty", "Declare explicit coordinate transform between KiCad PCB frame (Y-down) and CAD enclosure frame (Y-up/Z-up).", "mechanical-cad")

    # 3. Mechanical 3D keepout / envelope collision check
    keepouts = mech.get("keepouts", [])
    boxes = []
    for k in keepouts:
        box = _norm_box(k)
        if box:
            if box[0] >= box[3] or box[1] >= box[4] or box[2] >= box[5]:
                add("ICD-MECH-001", "block", f"Keepout {k.get('name', '?')!r} has inverted or zero-volume AABB {box}", "Ensure min < max along X, Y, Z.", "mechanical-cad")
            else:
                boxes.append((k.get("name", "keepout"), k.get("category", "keepout"), box))
    collision_pairs = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            n1, c1, b1 = boxes[i]
            n2, c2, b2 = boxes[j]
            if _boxes_overlap_3d(b1, b2):
                collision_pairs.append([n1, n2])
                add("ICD-MECH-002", "block", f"3D keepout collision detected between {n1!r} and {n2!r}", "Separate component/keepout envelopes or update mounting stack-up clearance.", "mechanical-cad")

    # 4. Electrical rail voltage compatibility & I2C address collisions
    rail_voltages = {}
    for r in elec.get("rails", []):
        if isinstance(r, dict):
            rname = r.get("name", "")
            rv = _parse_voltage(r.get("nominal_v", r.get("voltage", rname)))
            if rname:
                rail_voltages[rname] = rv
            if r.get("max_current_a") is not None and r.get("budget_current_a") is not None:
                if float(r["budget_current_a"]) > float(r["max_current_a"]):
                    add(
                        "ICD-ELEC-001", "block",
                        f"Rail {rname!r} budget current ({r['budget_current_a']} A) exceeds supply capacity ({r['max_current_a']} A)",
                        "Upsize power regulator or reduce load budget with >=20% margin.",
                        "pcb-electronics",
                    )
        elif isinstance(r, str):
            rail_voltages[r] = _parse_voltage(r)

    i2c_collisions = []
    for bus in elec.get("buses", []):
        if not isinstance(bus, dict):
            continue
        bname = bus.get("name", "bus")
        btype = str(bus.get("type", "")).lower()
        bus_v = _parse_voltage(bus.get("voltage_v", bus.get("rail")))

        # Check I2C 7-bit address collisions
        if btype == "i2c" or "i2c" in bname.lower():
            addr_map = defaultdict(list)
            for dev in bus.get("devices", []):
                raw_addr = dev.get("address")
                if raw_addr is None:
                    continue
                addr_int = int(raw_addr, 16) if isinstance(raw_addr, str) and raw_addr.lower().startswith("0x") else int(raw_addr)
                if not (0x08 <= addr_int <= 0x77):
                    add("ICD-BUS-001", "warn", f"I2C device {dev.get('id', '?')} uses reserved 7-bit address 0x{addr_int:02X}", "Confirm address against I2C specification reserved ranges.", "pcb-electronics")
                addr_map[addr_int].append(dev.get("id", "?"))
                dev_max_v = _parse_voltage(dev.get("max_v"))
                if bus_v is not None and dev_max_v is not None and bus_v > dev_max_v + 0.05 and not dev.get("level_shifter"):
                    add(
                        "ICD-ELEC-002", "block",
                        f"Voltage domain mismatch on {bname}: bus runs at {bus_v} V but device {dev.get('id')} max_v is {dev_max_v} V without level_shifter",
                        "Move device to a compatible rail or insert a bidirectional level shifter.",
                        "pcb-electronics",
                    )
            for addr_int, devs in addr_map.items():
                if len(devs) > 1:
                    i2c_collisions.append({"bus": bname, "address": f"0x{addr_int:02X}", "devices": devs})
                    add(
                        "ICD-BUS-002", "block",
                        f"I2C address collision on {bname} at 0x{addr_int:02X} between devices {devs}",
                        "Change hardware address strap pin, select alternate part, or insert an I2C mux.",
                        "pcb-electronics",
                    )

        # General device voltage check for non-I2C buses
        else:
            for dev in bus.get("devices", []):
                dev_max_v = _parse_voltage(dev.get("max_v"))
                if bus_v is not None and dev_max_v is not None and bus_v > dev_max_v + 0.05 and not dev.get("level_shifter"):
                    add(
                        "ICD-ELEC-002", "block",
                        f"Voltage domain mismatch on {bname}: bus runs at {bus_v} V but device {dev.get('id')} max_v is {dev_max_v} V without level_shifter",
                        "Insert a level shifter or align logic domains.",
                        "pcb-electronics",
                    )

    # 5. MCU Pin-mux conflict check
    pin_conflicts = []
    pin_map = defaultdict(list)
    for assign in fw.get("pin_assignments", []):
        mcu = assign.get("mcu", "U1")
        pin = str(assign.get("pin", "")).strip()
        sig = str(assign.get("signal", "")).strip()
        if pin:
            pin_map[(mcu, pin)].append(sig)
    for (mcu, pin), sigs in pin_map.items():
        if len(set(sigs)) > 1:
            pin_conflicts.append({"mcu": mcu, "pin": pin, "signals": sigs})
            add(
                "ICD-FW-001", "block",
                f"MCU {mcu} pin {pin} assigned to conflicting signals: {sigs}",
                "Reassign one signal to an unused peripheral pin and update schematic + firmware pinmap.",
                "embedded-firmware",
            )

    # 6. Software-Firmware heartbeat & watchdog safety timing
    for proto in sw.get("protocols", []):
        if not isinstance(proto, dict):
            continue
        hb = proto.get("heartbeat_ms")
        wd = proto.get("watchdog_timeout_ms")
        if hb is not None and wd is not None:
            if float(wd) < 2.0 * float(hb):
                add(
                    "ICD-SW-001", "block",
                    f"Protocol {proto.get('name', '?')!r} watchdog_timeout_ms ({wd}) < 2x heartbeat_ms ({hb})",
                    "Set watchdog timeout >= 2x heartbeat period (typically 3x) to avoid spurious safe-state trips under jitter.",
                    "software-interfaces",
                )

    # 7. Optional cross-file parity checks (layout.json, design.json, pcb_interface.json)
    cross_checks = {}
    if pcb_interface_path:
        pif = json.loads(Path(pcb_interface_path).read_text(encoding="utf-8"))
        pcb_mounts = pif.get("mounts", [])
        icd_mounts = mech.get("mounting", [])
        cross_checks["pcb_mount_count"] = len(pcb_mounts)
        cross_checks["icd_mount_count"] = len(icd_mounts)
        if pcb_mounts and icd_mounts and len(pcb_mounts) != len(icd_mounts):
            add(
                "ICD-PARITY-001", "block",
                f"Mounting hole count mismatch: interfaces.json declares {len(icd_mounts)} mounts vs PCB interface {len(pcb_mounts)}",
                "Synchronize mounting hole coordinates between KiCad board and mechanical ICD.",
                "mechanical-cad",
            )

    if design_path and layout_path:
        des = json.loads(Path(design_path).read_text(encoding="utf-8"))
        lay = json.loads(Path(layout_path).read_text(encoding="utf-8"))
        des_refs = {c["ref"] for c in des.get("components", [])}
        lay_refs = set(lay.get("placements", {}).keys())
        missing_in_layout = sorted(des_refs - lay_refs)
        extra_in_layout = sorted(lay_refs - des_refs)
        cross_checks["design_layout_parity"] = not (missing_in_layout or extra_in_layout)
        if missing_in_layout:
            add("ICD-PARITY-002", "block", f"Components in design.json missing from layout.json: {missing_in_layout}", "Add placements for every schematic component.", "pcb-electronics")
        if extra_in_layout:
            add("ICD-PARITY-003", "block", f"Orphan placements in layout.json absent from design.json: {extra_in_layout}", "Remove stale placements or add missing schematic symbols.", "pcb-electronics")

        # Cross-check firmware pin assignments against design.json MCU pins
        des_by_ref = {c["ref"]: c for c in des.get("components", [])}
        for assign in fw.get("pin_assignments", []):
            mcu = assign.get("mcu", "U1")
            pin = str(assign.get("pin", ""))
            sig = str(assign.get("signal", ""))
            if mcu in des_by_ref and pin:
                sch_net = des_by_ref[mcu].get("pins", {}).get(pin)
                if sch_net != sig:
                    add(
                        "ICD-PARITY-004", "block",
                        f"Firmware-Schematic pin mismatch on {mcu}.{pin}: ICD expects {sig!r} but design.json connects {sch_net!r}",
                        "Align firmware pin definition with the schematic netlist.",
                        "embedded-firmware",
                    )

    blockers = [f for f in findings if f["severity"] == "block"]
    artifacts = [str(p) for p in (icd_path, design_path, layout_path, pcb_interface_path) if p]
    return cap_rt.make_adapter_result(
        capability_id="sys.icd.validate",
        passed=(len(blockers) == 0),
        metrics={
            "icd_file": str(icd_path),
            "stage": stage,
            "units": units,
            "handedness": frame.get("handedness"),
            "keepout_boxes_checked": len(boxes),
            "keepout_collisions": collision_pairs,
            "i2c_collisions": i2c_collisions,
            "pin_conflicts": pin_conflicts,
            "cross_checks": cross_checks,
        },
        findings=findings,
        evidence_artifacts=artifacts,
        provenance={
            "origin": "native",
            "license": "MIT",
            "attribution": "EngineerAnything (typed cross-domain contract pattern inspired by OpenForma)",
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("icd", type=Path, help="Path to interfaces.json")
    parser.add_argument("--stage", choices=("draft", "digital", "prototype", "physical", "production"), default="digital")
    parser.add_argument("--design", type=Path, help="Optional schematic design.json for cross-file parity")
    parser.add_argument("--layout", type=Path, help="Optional PCB layout.json for cross-file parity")
    parser.add_argument("--pcb-interface", type=Path, help="Optional generated PCB interface.json")
    args = parser.parse_args()
    try:
        res = validate_icd(args.icd, stage=args.stage, design_path=args.design, layout_path=args.layout, pcb_interface_path=args.pcb_interface)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"icd_check: {exc}\n")


if __name__ == "__main__":
    main()

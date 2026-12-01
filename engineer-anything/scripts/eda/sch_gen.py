#!/usr/bin/env python3
"""Generate an editable KiCad 9 schematic from a JSON net-connection design.

Design JSON:
{
  "project": "mcu-node",
  "title": "...", "revision": "1.0.0", "date": "2026-12-01",
  "components": [
    {"ref": "U1", "lib_id": "MCU_ST_STM32F4:STM32F411CEUx", "value": "STM32F411CEU6",
     "footprint": "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm",   # optional override
     "fields": {"MPN": "STM32F411CEU6", "LCSC": "C60420"},                 # optional BOM fields
     "pins": {"24": "+3V3", "PA2": "UART_TX", ...},                          # by pin number OR unique pin name
     "nc": ["PC14", ...] | "rest",                                          # explicit no-connects
     "at": [x, y]}                                                          # optional placement (mm)
  ],
  "power_flags": ["GND", "+5V"],
  "power_symbols": {"GND": "power:GND", "+3V3": "power:+3V3"}     # global supply nets
}

Every connected pin gets a 2.54 mm wire stub ending in a local net label, so connectivity is
explicit and reviewable in Eeschema, and ERC/netlist export are run by kicad-cli (never trusted
from this generator). Symbols come from the installed KiCad libraries with `extends` flattened.
"""
import argparse
import json
import math
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kicad_lib import load_symbol, pins as symbol_pins, property_value  # noqa: E402
from sexpr import dump, q  # noqa: E402

GRID = 2.54
STUB = 2.54


def _snap(v):
    return round(round(v / 1.27) * 1.27, 4)


class Uid:
    def __init__(self, project):
        self.ns = f"engineer-anything/{project}/"

    def __call__(self, *parts):
        return str(uuid5(NAMESPACE_URL, self.ns + "/".join(map(str, parts))))


def _effects(size=1.27, hide=False, justify=None):
    e = f"(effects (font (size {size} {size}))"
    if justify:
        e += f" (justify {justify})"
    if hide:
        e += " (hide yes)"
    return e + ")"


def _resolve_pins(comp, spins):
    """Map design pin keys (numbers or unique names) to symbol pin numbers."""
    by_num = {}
    for p in spins:
        by_num.setdefault(p["number"], p)
    by_name = {}
    for p in spins:
        by_name.setdefault(p["name"], []).append(p["number"])
    conn = {}
    for key, net in comp.get("pins", {}).items():
        key = str(key)
        if key in by_num:
            nums = [key]
        elif key in by_name:
            nums = by_name[key]  # a repeated name (VSS/VDD) connects every instance
        else:
            raise KeyError(f"{comp['ref']}: pin {key!r} not in {comp['lib_id']}")
        for n in nums:
            if n in conn and conn[n] != net:
                raise ValueError(f"{comp['ref']} pin {n} assigned to {conn[n]} and {net}")
            conn[n] = net
    nc = comp.get("nc", [])
    if nc == "rest":
        nc_nums = [n for n in by_num if n not in conn and by_num[n]["type"] != "no_connect"]
    else:
        nc_nums = []
        for key in nc:
            key = str(key)
            nc_nums += [key] if key in by_num else by_name.get(key, [])
    unassigned = [n for n in by_num if n not in conn and n not in nc_nums and by_num[n]["type"] != "no_connect"]
    if unassigned:
        raise ValueError(f"{comp['ref']}: pins neither connected nor marked NC: {unassigned}")
    return conn, set(nc_nums), by_num


def _bbox(spins):
    if not spins:
        return -2.54, -2.54, 2.54, 2.54
    xs = [p["x"] for p in spins]
    ys = [p["y"] for p in spins]
    return min(xs), min(ys), max(xs), max(ys)


# Default body direction of KiCad power symbols, used to orient them away from the pin stub
_BODY_DOWN = {"power:GND", "power:GNDA", "power:GNDD", "power:Earth", "power:GNDREF"}


def _power_rotation(lib_id, stub_angle_deg):
    """Rotation (deg, KiCad CCW) so the power symbol body points along the stub direction.

    stub_angle_deg is in Y-up math convention: 0 right, 90 up, 180 left, 270 down.
    """
    stub = int(round(stub_angle_deg)) % 360
    if lib_id in _BODY_DOWN:
        return {270: 0, 0: 90, 90: 180, 180: 270}[stub]
    return {90: 0, 180: 90, 270: 180, 0: 270}[stub]


def generate(design, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    project = design["project"]
    uid = Uid(project)
    root = uid("root")
    lib_cache, items = {}, []

    # Auto-place components without explicit coordinates in rows (A2 sheet, 594 x 420 mm)
    cursor_x, cursor_y, row_h = 30.0, 40.0, 0.0
    placed = []
    for comp in design["components"]:
        sym = lib_cache.setdefault(comp["lib_id"], load_symbol(comp["lib_id"]))
        spins = symbol_pins(sym, comp.get("unit", 1))
        x0, y0, x1, y1 = _bbox(spins)
        w, h = (x1 - x0) + 30.0, (y1 - y0) + 20.0
        if "at" in comp:
            ax, ay = comp["at"]
        else:
            if cursor_x + w > 560:
                cursor_x, cursor_y, row_h = 30.0, cursor_y + row_h, 0.0
            ax, ay = cursor_x - x0 + 15.0, cursor_y + y1 + 10.0
            cursor_x += w
            row_h = max(row_h, h)
        placed.append((comp, sym, spins, _snap(ax), _snap(ay)))

    nets_seen = set()
    power_syms = design.get("power_symbols", {})
    pwr_count = [0]

    def place_power(net, x, y, stub_deg, key):
        lib_id = power_syms[net]
        lib_cache.setdefault(lib_id, load_symbol(lib_id))
        pwr_count[0] += 1
        ref = f"#PWR{pwr_count[0]:03d}"
        rot = _power_rotation(lib_id, stub_deg)
        items.append(
            f'(symbol (lib_id {q(lib_id)}) (at {x} {y} {rot}) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)'
            f' (uuid "{uid(key, "pwr")}") (property "Reference" {q(ref)} (at {x} {y} 0) {_effects(hide=True)})'
            f' (property "Value" {q(net)} (at {x} {_snap(y + (3.81 if lib_id in _BODY_DOWN else -3.81))} 0) {_effects()})'
            f' (property "Footprint" "" (at {x} {y} 0) {_effects(hide=True)})'
            f' (property "Datasheet" "~" (at {x} {y} 0) {_effects(hide=True)})'
            f' (pin "1" (uuid "{uid(key, "pwrpin")}"))'
            f' (instances (project {q(project)} (path "/{root}" (reference {q(ref)}) (unit 1)))))'
        )

    for comp, sym, spins, ax, ay in placed:
        ref = comp["ref"]
        conn, nc, by_num = _resolve_pins(comp, spins)
        footprint = comp.get("footprint") or property_value(sym, "Footprint") or ""
        if not footprint:
            raise ValueError(f"{ref}: no footprint in design or library symbol")
        fields = {"Reference": ref, "Value": comp["value"], "Footprint": footprint,
                  "Datasheet": comp.get("datasheet") or property_value(sym, "Datasheet") or "~"}
        fields.update(comp.get("fields", {}))
        props = []
        bx0, by0, bx1, by1 = _bbox(spins)
        small = (bx1 - bx0) <= 10.2  # two-pin parts: text right of the body, clear of pin stubs/labels
        for i, (k, v) in enumerate(fields.items()):
            hide = k not in ("Reference", "Value")
            if hide:
                props.append(f'(property {q(k)} {q(v)} (at {ax} {ay} 0) {_effects(hide=True)})')
            elif small and (bx1 - bx0) > (by1 - by0):  # horizontal two-pin part: text above the body
                ty = _snap(ay - 5.08 - 2.54 * (k == "Reference"))
                props.append(f'(property {q(k)} {q(v)} (at {ax} {ty} 0) {_effects()})')
            elif small:
                ty = _snap(ay - 1.27 + 2.54 * (k == "Value"))
                props.append(f'(property {q(k)} {q(v)} (at {_snap(ax + max(bx1, 1.27) + 2.54)} {ty} 0) {_effects(justify="left")})')
            else:  # large symbol: text below the body, clear of top-edge pin labels
                ty = _snap(ay - by0 + 6.35 + 2.54 * (k == "Value"))
                props.append(f'(property {q(k)} {q(v)} (at {ax} {ty} 0) {_effects()})')
        pin_uuids = " ".join(f'(pin {q(n)} (uuid "{uid(ref, "pin", n)}"))' for n in by_num)
        items.append(
            f'(symbol (lib_id {q(comp["lib_id"])}) (at {ax} {ay} 0) (unit {comp.get("unit", 1)})'
            f' (exclude_from_sim no) (in_bom {"no" if comp.get("exclude_from_bom") else "yes"})'
            f' (on_board yes) (dnp no) (uuid "{uid(ref)}") {" ".join(props)} {pin_uuids}'
            f' (instances (project {q(project)} (path "/{root}" (reference {q(ref)}) (unit {comp.get("unit", 1)})))))'
        )
        for num, p in by_num.items():
            # Symbol coordinates are Y-up; schematic coordinates are Y-down.
            px, py = _snap(ax + p["x"]), _snap(ay - p["y"])
            if num in conn:
                net = conn[num]
                nets_seen.add(net)
                ang = math.radians(p["angle"] + 180.0)  # stub points away from the symbol body
                ex, ey = _snap(px + STUB * math.cos(ang)), _snap(py - STUB * math.sin(ang))
                label_rot = {0: 0, 90: 90, 180: 180, 270: 270}[int(round(math.degrees(ang))) % 360]
                justify = {0: "left bottom", 90: "left bottom", 180: "right bottom", 270: "right bottom"}[label_rot]
                items.append(f'(wire (pts (xy {px} {py}) (xy {ex} {ey})) (stroke (width 0) (type default)) (uuid "{uid(ref, num, "w")}"))')
                if net in power_syms:
                    place_power(net, ex, ey, math.degrees(ang), (ref, num))
                else:
                    items.append(f'(label {q(net)} (at {ex} {ey} {label_rot}) (fields_autoplaced yes) {_effects(justify=justify)} (uuid "{uid(ref, num, "l")}"))')
            elif num in nc:
                items.append(f'(no_connect (at {px} {py}) (uuid "{uid(ref, num, "nc")}"))')

    # PWR_FLAG symbols tell ERC that a net is driven by an off-sheet source (connector, battery)
    flag = load_symbol("power:PWR_FLAG")
    for i, net in enumerate(design.get("power_flags", [])):
        if net not in nets_seen:
            raise ValueError(f"power flag on unknown net {net}")
        lib_cache["power:PWR_FLAG"] = flag
        fx, fy = _snap(40 + 30 * i), _snap(395)
        ref = f"#FLG0{i + 1}"
        items.append(
            f'(symbol (lib_id "power:PWR_FLAG") (at {fx} {fy} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)'
            f' (uuid "{uid(ref)}") (property "Reference" {q(ref)} (at {fx} {fy + 3} 0) {_effects(hide=True)})'
            f' (property "Value" "PWR_FLAG" (at {fx} {fy - 3.81} 0) {_effects()})'
            f' (property "Footprint" "" (at {fx} {fy} 0) {_effects(hide=True)})'
            f' (property "Datasheet" "~" (at {fx} {fy} 0) {_effects(hide=True)})'
            f' (pin "1" (uuid "{uid(ref, "pin")}"))'
            f' (instances (project {q(project)} (path "/{root}" (reference {q(ref)}) (unit 1)))))'
        )
        items.append(f'(wire (pts (xy {fx} {fy}) (xy {fx} {_snap(fy + STUB)})) (stroke (width 0) (type default)) (uuid "{uid(ref, "w")}"))')
        if net in power_syms:
            place_power(net, fx, _snap(fy + STUB), 270.0, (ref, "flag"))
        else:
            items.append(f'(label {q(net)} (at {fx} {_snap(fy + STUB)} 270) (fields_autoplaced yes) {_effects(justify="right bottom")} (uuid "{uid(ref, "l")}"))')

    tb = (f'(title_block (title {q(design.get("title", project))}) (date {q(design.get("date", ""))})'
          f' (rev {q(design.get("revision", "1.0.0"))}) (company "EngineerAnything")'
          f' (comment 1 "Generated by scripts/eda/sch_gen.py; connectivity verified by kicad-cli ERC + netlist"))')
    sheet = (f'(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0")'
             f' (uuid "{root}") (paper "A2") {tb}\n'
             f' (lib_symbols {" ".join(dump(s) for s in lib_cache.values())})\n'
             + "\n".join(items) +
             f'\n (sheet_instances (path "/" (page "1"))) (embedded_fonts no))\n')
    sch_path = out / f"{project}.kicad_sch"
    sch_path.write_text(sheet, encoding="utf-8")
    pro_path = out / f"{project}.kicad_pro"
    if not pro_path.exists():
        pro_path.write_text(json.dumps({"meta": {"filename": pro_path.name, "version": 3},
                                        "sheets": [[root, "Root"]]}, indent=2), encoding="utf-8")
    return {"schematic": str(sch_path), "components": len(design["components"]), "nets": sorted(nets_seen)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    print(json.dumps(generate(json.loads(args.design.read_text()), args.out_dir), indent=2))


if __name__ == "__main__":
    main()

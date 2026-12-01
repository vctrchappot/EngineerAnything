#!/usr/bin/env python3
"""Build a KiCad 9 board from a kicad-cli netlist + a placement/layout JSON (run with KiCad's python3).

    python3 pcb_gen.py design.net layout.json out/project.kicad_pcb

Layout JSON:
{
  "outline": {"w": 48, "h": 30, "corner_r": 1.5},            # mm, origin top-left, KiCad Y down
  "cutouts": [[[x, y], ...], ...],                             # closed internal Edge.Cuts polygons (slots)
  "rules": {"clearance": 0.15, "track": 0.2, "via_d": 0.6, "via_drill": 0.3, "edge_clearance": 0.3},
  "netclasses": {"Power": {"nets": ["+5V", "GND"], "track": 0.4, "clearance": 0.2}},
  "placements": {"U1": {"x": 24, "y": 15, "rot": 0}, ...},    # every netlist component must be placed
  "keepouts": [...],
  "edge_parts": {"J1": "left"},                                # bbox of that part must touch that board edge
  "escapes": {"U3": {"length": 0.6, "width": 0.2}}             # locked pad-escape stubs (see below)
}

Escapes: some footprints carry a keepout that hugs their pads (e.g. Sensirion SHT4x "no copper
under the sensor"). Freerouting applies track clearance to keepouts and then cannot leave the pad
centre, so the part stays unrouted. An escape adds a locked stub from every netted pad centre outward
along the footprint's local X axis; the router connects to the stub end and every keepout stays in
force for both the router and KiCad DRC.

Every footprint is loaded from the installed KiCad library named in the netlist, linked to its
schematic symbol (KIID path) so `kicad-cli pcb drc --schematic-parity` is meaningful, and every
netlist pin is checked against an existing pad (pin/pad mismatch aborts).
"""
import json
import math
import os
import sys
from pathlib import Path

import pcbnew as pcb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcb_text  # noqa: E402
from sexpr import child, children, parse, unq  # noqa: E402

FP_DIR = Path(os.environ.get("KICAD9_FOOTPRINT_DIR", "/usr/share/kicad/footprints"))


def mm(v):
    return pcb.FromMM(float(v))


def pt(x, y):
    return pcb.VECTOR2I(mm(x), mm(y))


def read_netlist(path):
    root = parse(Path(path).read_text(encoding="utf-8"))
    comps = {}
    for c in children(child(root, "components"), "comp"):
        ref = unq(child(c, "ref")[1])
        fields = {}
        for p in children(c, "property"):
            key, val = unq(child(p, "name")[1]), child(p, "value")
            if val is not None and not key.startswith("ki_") and key not in ("Sheetname", "Sheetfile"):
                fields[key] = unq(val[1])
        sheet = child(c, "sheetpath")
        comps[ref] = {
            "value": unq(child(c, "value")[1]),
            "footprint": unq(child(c, "footprint")[1]),
            "uuid": unq(child(c, "tstamps")[1]),
            "sheet_tstamps": unq(child(sheet, "tstamps")[1]) if sheet else "/",
            "fields": fields,
        }
    nets = {}
    for n in children(child(root, "nets"), "net"):
        name = unq(child(n, "name")[1])
        nets[name] = [(unq(child(node, "ref")[1]), unq(child(node, "pin")[1])) for node in children(n, "node")]
    return comps, nets


def add_edge_poly(board, pts, width=0.05):
    for a, b in zip(pts, pts[1:] + pts[:1]):
        seg = pcb.PCB_SHAPE(board)
        seg.SetShape(pcb.SHAPE_T_SEGMENT)
        seg.SetStart(pt(*a))
        seg.SetEnd(pt(*b))
        seg.SetLayer(pcb.Edge_Cuts)
        seg.SetWidth(mm(width))
        board.Add(seg)


def add_rule_area(board, rect, layers=("F.Cu", "B.Cu"), tracks=True, vias=True, pour=False, name=""):
    """Keepout rule area (exported to Specctra DSN, so Freerouting honours it)."""
    x0, y0, x1, y1 = rect
    z = pcb.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowTracks(tracks)
    z.SetDoNotAllowVias(vias)
    z.SetDoNotAllowCopperPour(pour)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    lset = pcb.LSET()
    for name_ in layers:
        lset.AddLayer(board.GetLayerID(name_))
    z.SetLayerSet(lset)
    if name:
        z.SetZoneName(name)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        o.Append(mm(x), mm(y))
    board.Add(z)
    return z


def rounded_rect(w, h, r, n=6):
    pts = []
    for cx, cy, a0 in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((round(cx + r * math.cos(a), 4), round(cy + r * math.sin(a), 4)))
    return pts


def build(netlist_path, layout_path, out_pcb):
    comps, nets = read_netlist(netlist_path)
    layout = json.loads(Path(layout_path).read_text(encoding="utf-8"))
    board = pcb.BOARD()
    ds = board.GetDesignSettings()
    rules = layout.get("rules", {})
    ds.m_MinClearance = mm(rules.get("clearance", 0.15))
    ds.m_TrackMinWidth = mm(rules.get("track_min", rules.get("track", 0.2)))
    ds.m_ViasMinSize = mm(rules.get("via_d", 0.6))
    ds.m_MinThroughDrill = mm(rules.get("via_drill", 0.3))
    ds.m_CopperEdgeClearance = mm(rules.get("edge_clearance", 0.3))
    ds.m_HoleClearance = mm(rules.get("hole_clearance", 0.25))
    ns = ds.m_NetSettings
    default = ns.GetDefaultNetclass()
    default.SetClearance(mm(rules.get("clearance", 0.15)))
    default.SetTrackWidth(mm(rules.get("track", 0.2)))
    default.SetViaDiameter(mm(rules.get("via_d", 0.6)))
    default.SetViaDrill(mm(rules.get("via_drill", 0.3)))
    for cname, spec in layout.get("netclasses", {}).items():
        nc = pcb.NETCLASS(cname)
        nc.SetClearance(mm(spec.get("clearance", rules.get("clearance", 0.15))))
        nc.SetTrackWidth(mm(spec["track"]))
        nc.SetViaDiameter(mm(spec.get("via_d", rules.get("via_d", 0.6))))
        nc.SetViaDrill(mm(spec.get("via_drill", rules.get("via_drill", 0.3))))
        ns.SetNetclass(cname, nc)
        for net in spec["nets"]:
            ns.SetNetclassPatternAssignment(net, cname)

    o = layout["outline"]
    add_edge_poly(board, rounded_rect(o["w"], o["h"], o.get("corner_r", 1.0)))
    for poly in layout.get("cutouts", []):
        add_edge_poly(board, [tuple(p) for p in poly])

    # Track/via keepout ring along the outline and around cutouts: the autorouter only knows its own
    # clearance, not KiCad's copper-to-edge rule, so the band is made explicit (pour is still allowed).
    band = layout.get("edge_keepout_mm")
    if band:
        w, h = o["w"], o["h"]
        for rect in ((0, 0, w, band), (0, h - band, w, h), (0, 0, band, h), (w - band, 0, w, h)):
            add_rule_area(board, rect, name="edge-band")
        for poly in layout.get("cutouts", []):
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            add_rule_area(board, (min(xs) - band, min(ys) - band, max(xs) + band, max(ys) + band), name="slot-band")
    for k in layout.get("keepouts", []):
        add_rule_area(board, k["rect"], tuple(k.get("layers", ("F.Cu", "B.Cu"))), k.get("no_tracks", False),
                      k.get("no_vias", False), k.get("no_pour", False), k.get("name", ""))

    net_items = {}
    for name in sorted(nets):
        item = pcb.NETINFO_ITEM(board, name)
        board.Add(item)
        net_items[name] = item
    pin_net = {(ref, pin): name for name, nodes in nets.items() for ref, pin in nodes}

    placements = layout["placements"]
    missing = sorted(set(comps) - set(placements))
    if missing:
        raise SystemExit(f"unplaced components: {missing}")
    report = {"footprints": 0, "pads_connected": 0, "edge_checks": {}}
    for ref, c in sorted(comps.items()):
        lib, name = c["footprint"].split(":", 1)
        fp = pcb.FootprintLoad(str(FP_DIR / f"{lib}.pretty"), name)
        if fp is None:
            raise SystemExit(f"{ref}: footprint {c['footprint']} not found")
        fp.SetFPID(pcb.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        tst = c["sheet_tstamps"].rstrip("/")
        fp.SetPath(pcb.KIID_PATH(f"{tst}/{c['uuid']}"))
        for k, v in c["fields"].items():
            if k not in ("Reference", "Value", "Footprint", "Datasheet", "Description") and v:
                fp.SetField(k, v)
                field = fp.GetFieldByName(k)
                field.SetVisible(False)  # BOM data, not silkscreen text
                field.SetLayer(pcb.F_Fab)
        pl = placements[ref]
        fp.SetPosition(pt(pl["x"], pl["y"]))
        fp.SetOrientationDegrees(float(pl.get("rot", 0)))
        if pl.get("side", "top") == "bottom":
            fp.Flip(fp.GetPosition(), pcb.FLIP_DIRECTION_TOP_BOTTOM)
        if not layout.get("silk_refs", False):
            # Dense board: designators go to the assembly drawing (F.Fab); silkscreen keeps outlines
            fp.Reference().SetLayer(pcb.F_Fab if fp.GetLayer() == pcb.F_Cu else pcb.B_Fab)
        board.Add(fp)
        report["footprints"] += 1
        pads = {}
        for pad in fp.Pads():
            pads.setdefault(pad.GetNumber(), []).append(pad)
        wanted = [pin for (r, pin) in pin_net if r == ref]
        absent = [p for p in wanted if p not in pads]
        if absent:
            raise SystemExit(f"{ref}: netlist pins {absent} have no pad in {c['footprint']} (pads: {sorted(pads)})")
        for num, plist in pads.items():
            net = pin_net.get((ref, num))
            for pad in plist:
                if net is not None:
                    pad.SetNet(net_items[net])
                    report["pads_connected"] += 1
                elif num and pad.GetAttribute() != pcb.PAD_ATTRIB_NPTH:
                    raise SystemExit(f"{ref}: pad {num} has no netlist entry (mark the pin NC in the schematic)")

    report["escape_stubs"] = 0
    for ref, spec in layout.get("escapes", {}).items():
        fp = board.FindFootprintByReference(ref)
        theta = math.radians(fp.GetOrientationDegrees())
        ax = (math.cos(theta), -math.sin(theta))  # footprint local +X in board coordinates (Y down)
        cx, cy = pcb.ToMM(fp.GetPosition().x), pcb.ToMM(fp.GetPosition().y)
        for pad in fp.Pads():
            if pad.GetNetCode() <= 0:
                continue
            px, py = pcb.ToMM(pad.GetPosition().x), pcb.ToMM(pad.GetPosition().y)
            sign = 1.0 if (px - cx) * ax[0] + (py - cy) * ax[1] >= 0 else -1.0
            length = float(spec.get("length", 0.6))
            t = pcb.PCB_TRACK(board)
            t.SetStart(pt(px, py))
            t.SetEnd(pt(px + sign * ax[0] * length, py + sign * ax[1] * length))
            t.SetWidth(mm(spec.get("width", rules.get("track", 0.2))))
            t.SetLayer(pcb.F_Cu if fp.GetLayer() == pcb.F_Cu else pcb.B_Cu)
            t.SetNet(pad.GetNet())
            t.SetLocked(True)
            board.Add(t)
            report["escape_stubs"] += 1

    # Connector-to-edge checks: the named side of the footprint bbox must be within 0.5 mm of the edge
    for ref, side in layout.get("edge_parts", {}).items():
        fp = board.FindFootprintByReference(ref)
        bb = fp.GetBoundingBox(False, False)
        x0, y0 = pcb.ToMM(bb.GetX()), pcb.ToMM(bb.GetY())
        x1, y1 = x0 + pcb.ToMM(bb.GetWidth()), y0 + pcb.ToMM(bb.GetHeight())
        gap = {"left": x0, "right": o["w"] - x1, "top": y0, "bottom": o["h"] - y1}[side]
        report["edge_checks"][ref] = {"side": side, "gap_mm": round(gap, 3), "bbox": [round(v, 2) for v in (x0, y0, x1, y1)]}
        if abs(gap) > 0.5 + 1e-6 and gap > 0:
            raise SystemExit(f"{ref}: expected to sit on the {side} edge, gap {gap:.2f} mm")

    Path(out_pcb).parent.mkdir(parents=True, exist_ok=True)
    pcb.SaveBoard(str(out_pcb), board)
    pcb_text.canonicalize(out_pcb)  # deterministic item order + KIIDs -> deterministic DSN
    return report


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print(json.dumps(build(*sys.argv[1:]), indent=2))

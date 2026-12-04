#!/usr/bin/env python3
"""Deterministic pure-stdlib KiCad .kicad_pcb multi-regime & fab-profile DFM auditor.

Supports fab profiles (jlcpcb-2l, jlcpcb-4l, pcbway-std, eurocircuits-std, oshpark-2l)
and electrical design regimes (standard, high-current, high-speed, rf-lowpower).
Preserves backward-compatible top-level metrics while also emitting adapter-result-v1 fields.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
EDA_DIR = SCRIPTS_DIR / "eda"
for d in (SCRIPTS_DIR, EDA_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import sexpr  # noqa: E402

# Verified baseline fab capability tables (conservative standard-tier specs; confirm live fab rules before order)
FAB_PROFILES = {
    "jlcpcb-2l": {
        "min_track_width_mm": 0.127,
        "min_via_diameter_mm": 0.45,
        "min_via_drill_mm": 0.30,
        "min_annular_ring_mm": 0.075,
        "min_tht_drill_mm": 0.30,
        "min_copper_to_edge_mm": 0.30,
        "max_board_x_mm": 400.0,
        "max_board_y_mm": 500.0,
    },
    "jlcpcb-4l": {
        "min_track_width_mm": 0.09,
        "min_via_diameter_mm": 0.35,
        "min_via_drill_mm": 0.20,
        "min_annular_ring_mm": 0.075,
        "min_tht_drill_mm": 0.30,
        "min_copper_to_edge_mm": 0.30,
        "max_board_x_mm": 400.0,
        "max_board_y_mm": 500.0,
    },
    "pcbway-std": {
        "min_track_width_mm": 0.127,
        "min_via_diameter_mm": 0.45,
        "min_via_drill_mm": 0.25,
        "min_annular_ring_mm": 0.10,
        "min_tht_drill_mm": 0.30,
        "min_copper_to_edge_mm": 0.30,
        "max_board_x_mm": 400.0,
        "max_board_y_mm": 500.0,
    },
    "eurocircuits-std": {
        "min_track_width_mm": 0.125,
        "min_via_diameter_mm": 0.45,
        "min_via_drill_mm": 0.25,
        "min_annular_ring_mm": 0.10,
        "min_tht_drill_mm": 0.30,
        "min_copper_to_edge_mm": 0.30,
        "max_board_x_mm": 350.0,
        "max_board_y_mm": 250.0,
    },
    "oshpark-2l": {
        "min_track_width_mm": 0.1524,
        "min_via_diameter_mm": 0.4572,
        "min_via_drill_mm": 0.254,
        "min_annular_ring_mm": 0.1016,
        "min_tht_drill_mm": 0.254,
        "min_copper_to_edge_mm": 0.381,
        "max_board_x_mm": 300.0,
        "max_board_y_mm": 300.0,
    },
}

DEFAULT_LIMITS = {
    "min_track_width_mm": 0.127,  # 5 mil
    "min_via_diameter_mm": 0.45,
    "min_via_drill_mm": 0.25,
    "min_annular_ring_mm": 0.075,
    "min_tht_drill_mm": 0.30,
    "min_copper_to_edge_mm": 0.25,
    "max_board_x_mm": 400.0,
    "max_board_y_mm": 400.0,
}

REGIMES = ("standard", "high-current", "high-speed", "rf-lowpower")


def ipc2221_ampacity_a(width_mm, copper_oz=1.0, temp_rise_c=10.0, external=True):
    """IPC-2221 trace ampacity in Amps (width in mm, copper weight in oz)."""
    if width_mm <= 0 or copper_oz <= 0 or temp_rise_c <= 0:
        return 0.0
    width_mils = width_mm / 0.0254
    thickness_mils = copper_oz * 1.378
    area_sq_mils = width_mils * thickness_mils
    k = 0.048 if external else 0.024
    return k * (temp_rise_c ** 0.44) * (area_sq_mils ** 0.725)


def _parse_pcb_sexpr(text):
    """Parse key geometry and layer metadata cleanly using sexpr.py."""
    tree = sexpr.parse(text)
    if not isinstance(tree, list) or not tree or tree[0] != "kicad_pcb":
        raise ValueError("Root S-expression is not kicad_pcb")

    copper_layers = []
    layers_node = sexpr.child(tree, "layers")
    if layers_node:
        for item in layers_node[1:]:
            if isinstance(item, list) and len(item) >= 2:
                lname = sexpr.unq(item[1])
                if lname.endswith(".Cu"):
                    copper_layers.append(lname)

    nets = {}
    for n in sexpr.children(tree, "net"):
        if len(n) >= 3:
            nets[int(n[1])] = sexpr.unq(n[2])

    segments = []
    for seg in sexpr.children(tree, "segment"):
        w = sexpr.child(seg, "width")
        st = sexpr.child(seg, "start")
        en = sexpr.child(seg, "end")
        ly = sexpr.child(seg, "layer")
        nt = sexpr.child(seg, "net")
        if w:
            segments.append({
                "width": float(w[1]),
                "start": (float(st[1]), float(st[2])) if st and len(st) >= 3 else None,
                "end": (float(en[1]), float(en[2])) if en and len(en) >= 3 else None,
                "layer": sexpr.unq(ly[1]) if ly and len(ly) >= 2 else "",
                "net": nets.get(int(nt[1]), "") if nt and len(nt) >= 2 else "",
            })

    vias = []
    for v in sexpr.children(tree, "via"):
        sz = sexpr.child(v, "size")
        dr = sexpr.child(v, "drill")
        nt = sexpr.child(v, "net")
        if sz and dr:
            vias.append({
                "size": float(sz[1]),
                "drill": float(dr[1]),
                "net": nets.get(int(nt[1]), "") if nt and len(nt) >= 2 else "",
            })

    footprints = sexpr.children(tree, "footprint")
    pad_drills = []
    for fp in footprints:
        for pad in sexpr.children(fp, "pad"):
            dr = sexpr.child(pad, "drill")
            if dr and len(dr) >= 2:
                # Handle oval drills: (drill oval X Y) or circular (drill D)
                if dr[1] == "oval" and len(dr) >= 4:
                    pad_drills.append(min(float(dr[2]), float(dr[3])))
                else:
                    try:
                        pad_drills.append(float(dr[1]))
                    except ValueError:
                        pass

    edge_pts = []
    for kind in ("gr_line", "gr_rect", "gr_poly"):
        for g in sexpr.children(tree, kind):
            ly = sexpr.child(g, "layer")
            if ly and sexpr.unq(ly[1]) == "Edge.Cuts":
                st = sexpr.child(g, "start")
                en = sexpr.child(g, "end")
                if st and len(st) >= 3:
                    edge_pts.append((float(st[1]), float(st[2])))
                if en and len(en) >= 3:
                    edge_pts.append((float(en[1]), float(en[2])))
                pts = sexpr.child(g, "pts")
                if pts:
                    for xy in sexpr.children(pts, "xy"):
                        if len(xy) >= 3:
                            edge_pts.append((float(xy[1]), float(xy[2])))

    zones = []
    for z in sexpr.children(tree, "zone"):
        nn = sexpr.child(z, "net_name")
        ly = sexpr.child(z, "layer")
        lys = sexpr.child(z, "layers")
        z_layers = []
        if ly and len(ly) >= 2:
            z_layers.append(sexpr.unq(ly[1]))
        if lys:
            z_layers.extend(sexpr.unq(x) for x in lys[1:] if isinstance(x, str))
        zones.append({
            "net_name": sexpr.unq(nn[1]) if nn and len(nn) >= 2 else "",
            "layers": z_layers,
        })

    return {
        "copper_layers": copper_layers or ["F.Cu", "B.Cu"],
        "nets": nets,
        "segments": segments,
        "vias": vias,
        "footprint_count": len(footprints),
        "pad_drills": pad_drills,
        "edge_pts": edge_pts,
        "zones": zones,
    }


def audit_pcb(pcb_path, limits=None, fab_profile=None, regime="standard", copper_oz=1.0, expected_current_a=None):
    base_lim = dict(FAB_PROFILES[fab_profile]) if fab_profile else dict(DEFAULT_LIMITS)
    lim = {**base_lim, **(limits or {})}
    if regime not in REGIMES:
        raise ValueError(f"Unsupported regime {regime!r} (expected one of {REGIMES})")

    text = Path(pcb_path).read_text(encoding="utf-8", errors="replace")
    if "(kicad_pcb" not in text:
        raise ValueError(f"{pcb_path} does not appear to be a KiCad .kicad_pcb file")

    try:
        parsed = _parse_pcb_sexpr(text)
    except ValueError:
        # Graceful fallback for truncated/regex-only fixtures
        track_widths = [float(m) for m in re.findall(r'\(segment\b.*?\(width\s+([0-9.]+)\)', text, re.DOTALL)]
        vias_re = re.findall(r'\(via\b.*?\(size\s+([0-9.]+)\).*?\(drill\s+([0-9.]+)\)', text, re.DOTALL)
        pad_drills = [float(m) for m in re.findall(r'\(pad\b.*?\(drill\s+([0-9.]+)\)', text, re.DOTALL)]
        edge_pts = []
        for m in re.finditer(r'\(gr_(?:line|rect)\b[^)]*?\(start\s+(-?[0-9.]+)\s+(-?[0-9.]+)\)\s*\(end\s+(-?[0-9.]+)\s+(-?[0-9.]+)\).*?\(layer\s+"Edge\.Cuts"\)', text, re.DOTALL):
            edge_pts.append((float(m.group(1)), float(m.group(2))))
            edge_pts.append((float(m.group(3)), float(m.group(4))))
        parsed = {
            "copper_layers": ["F.Cu", "B.Cu"],
            "nets": {i: n for i, n in enumerate(re.findall(r'\(net\s+\d+\s+"([^"]+)"\)', text))},
            "segments": [{"width": w, "start": None, "end": None, "layer": "F.Cu", "net": ""} for w in track_widths],
            "vias": [{"size": float(v[0]), "drill": float(v[1]), "net": ""} for v in vias_re],
            "footprint_count": len(re.findall(r'\(footprint\s+', text)),
            "pad_drills": pad_drills,
            "edge_pts": edge_pts,
            "zones": [],
        }

    segments = parsed["segments"]
    vias = parsed["vias"]
    pad_drills = parsed["pad_drills"]
    edge_pts = parsed["edge_pts"]
    zones = parsed["zones"]
    copper_layers = parsed["copper_layers"]

    track_widths = [s["width"] for s in segments]
    via_sizes = [v["size"] for v in vias]
    via_drills = [v["drill"] for v in vias]
    annular_rings = [(v["size"] - v["drill"]) / 2.0 for v in vias]

    board_size = None
    board_bbox = None
    if edge_pts:
        xs = [p[0] for p in edge_pts]
        ys = [p[1] for p in edge_pts]
        board_bbox = (min(xs), min(ys), max(xs), max(ys))
        board_size = [round(board_bbox[2] - board_bbox[0], 3), round(board_bbox[3] - board_bbox[1], 3)]

    findings = []

    def add(fid, severity, issue, recommendation):
        findings.append({"id": fid, "severity": severity, "issue": issue, "recommendation": recommendation})

    min_track = min(track_widths) if track_widths else None
    max_track = max(track_widths) if track_widths else None
    min_via_d = min(via_sizes) if via_sizes else None
    min_via_drill = min(via_drills) if via_drills else None
    min_annular = round(min(annular_rings), 4) if annular_rings else None
    min_pad_drill = min(pad_drills) if pad_drills else None

    if min_track is not None and min_track < lim["min_track_width_mm"] - 1e-6:
        add("PCB-DFM-001", "block", f"Min track width {min_track} mm < fab limit {lim['min_track_width_mm']} mm", "Widen narrow traces to meet fabricator minimum trace width.")
    if min_via_d is not None and min_via_d < lim["min_via_diameter_mm"] - 1e-6:
        add("PCB-DFM-002", "block", f"Min via diameter {min_via_d} mm < fab limit {lim['min_via_diameter_mm']} mm", "Increase via pad diameter to meet fab minimum.")
    if min_via_drill is not None and min_via_drill < lim["min_via_drill_mm"] - 1e-6:
        add("PCB-DFM-003", "block", f"Min via drill {min_via_drill} mm < fab limit {lim['min_via_drill_mm']} mm", "Increase via drill diameter to meet fab minimum.")
    if min_annular is not None and min_annular < lim.get("min_annular_ring_mm", 0.075) - 1e-6:
        add("PCB-DFM-004", "block", f"Min via annular ring {min_annular} mm < fab limit {lim.get('min_annular_ring_mm', 0.075)} mm", "Increase via pad diameter or reduce drill size for reliable plating.")
    if min_pad_drill is not None and min_pad_drill < lim["min_tht_drill_mm"] - 1e-6:
        add("PCB-DFM-005", "block", f"Min THT pad drill {min_pad_drill} mm < fab limit {lim['min_tht_drill_mm']} mm", "Increase through-hole drill size to meet fab limit.")
    if board_size is None:
        add("PCB-DFM-006", "block", "No Edge.Cuts board outline geometry found", "Define a closed Edge.Cuts outline before fabrication export.")
    elif board_size[0] > lim["max_board_x_mm"] or board_size[1] > lim["max_board_y_mm"]:
        add("PCB-DFM-007", "warn", f"Board size {board_size} mm exceeds standard panel limits", "Confirm oversized board surcharge or panelization constraints with fab.")

    # Copper-to-edge clearance check (segments against Edge.Cuts bbox)
    min_edge_clearance = None
    if board_bbox and segments:
        x0, y0, x1, y1 = board_bbox
        clearances = []
        for s in segments:
            half_w = s["width"] / 2.0
            for pt in (s["start"], s["end"]):
                if pt is None:
                    continue
                d = min(pt[0] - x0, x1 - pt[0], pt[1] - y0, y1 - pt[1]) - half_w
                clearances.append(d)
        if clearances:
            min_edge_clearance = round(min(clearances), 4)
            edge_lim = lim.get("min_copper_to_edge_mm", 0.25)
            if min_edge_clearance < edge_lim - 1e-6:
                add(
                    "PCB-DFM-008", "block",
                    f"Copper-to-edge clearance {min_edge_clearance} mm < fab limit {edge_lim} mm",
                    "Pull traces back from Edge.Cuts outline to prevent routing/V-cut copper exposure.",
                )

    # Regime-specific engineering checks (high-current, high-speed, rf-lowpower)
    gnd_zones = [z for z in zones if re.match(r"^(?:gnd|agnd|dgnd|pgnd|vss)$", z["net_name"], re.I)]
    max_trace_ampacity = round(ipc2221_ampacity_a(max_track, copper_oz=copper_oz, temp_rise_c=10.0, external=True), 3) if max_track else None

    if expected_current_a is not None and max_trace_ampacity is not None:
        if max_trace_ampacity < expected_current_a:
            add(
                "PCB-REGIME-001", "block",
                f"Widest trace ({max_track} mm at {copper_oz} oz Cu) supports {max_trace_ampacity} A (10 C rise) < required {expected_current_a} A",
                "Widen power traces, increase copper weight (2 oz), or use parallel copper pours with thermal vias.",
            )

    if regime == "high-current":
        if max_track is not None and max_track < 1.0:
            add(
                "PCB-HC-001", "warn",
                f"High-current regime active (>5A typical) but widest track is only {max_track} mm ({max_trace_ampacity} A @ 10C rise, {copper_oz} oz Cu)",
                "Use wide power traces/polygons (>= 2-3 mm or 2 oz copper) and stitch multiple vias across power planes.",
            )
        if len(vias) < 4:
            add("PCB-HC-002", "warn", f"High-current board has only {len(vias)} via(s); verify current-sharing via arrays and thermal vias", "Use parallel via stitching arrays on high-current plane transitions.")

    elif regime == "high-speed":
        if len(copper_layers) < 4:
            add("PCB-HS-001", "block", f"High-speed regime requires >= 4 copper layers for continuous reference planes (found {len(copper_layers)})", "Upgrade stackup to 4+ layers (e.g. Sig-GND-PWR-Sig) for controlled impedance and clean return paths.")
        if not gnd_zones:
            add("PCB-HS-002", "warn", "High-speed regime has no GND copper plane/zone detected", "Add an unbroken GND reference plane under high-speed signals and differential pairs.")

    elif regime == "rf-lowpower":
        if not gnd_zones:
            add("PCB-RF-001", "block", "RF/low-power regime requires a continuous GND reference plane for 50-ohm transmission lines", "Add stitched GND reference plane with keepout clearance around antenna radiating element.")
        if len(vias) < 6:
            add("PCB-RF-002", "warn", f"RF regime has low via count ({len(vias)}); verify lambda/20 via fence stitching along RF feedlines", "Add GND stitching vias along CPWG feedline edges and shielding boundaries.")

    blockers = [f for f in findings if f["severity"] == "block"]
    passed = len(blockers) == 0

    metrics = {
        "file": str(pcb_path),
        "fab_profile": fab_profile or "default",
        "regime": regime,
        "copper_layers": copper_layers,
        "copper_layer_count": len(copper_layers),
        "board_size_mm": board_size,
        "footprint_count": parsed["footprint_count"],
        "net_count": len(parsed["nets"]),
        "track_segment_count": len(track_widths),
        "min_track_width_mm": min_track,
        "max_track_width_mm": max_track,
        "max_trace_ampacity_a_10c": max_trace_ampacity,
        "via_count": len(vias),
        "min_via_diameter_mm": min_via_d,
        "min_via_drill_mm": min_via_drill,
        "min_annular_ring_mm": min_annular,
        "min_pad_drill_mm": min_pad_drill,
        "min_copper_to_edge_mm": min_edge_clearance,
        "gnd_zone_count": len(gnd_zones),
        "fab_limits": lim,
    }
    envelope = cap_rt.make_adapter_result(
        capability_id="eda.pcb.dfm-review",
        passed=passed,
        metrics=metrics,
        findings=findings,
        evidence_artifacts=[str(pcb_path)],
        provenance={
            "origin": "native",
            "license": "MIT",
            "attribution": "EngineerAnything (regime taxonomy inspired by IxTechCrypto/kicad-skills MIT & fab profiles inspired by aklofas/kicad-happy MIT)",
        },
    )
    # Preserve backward-compatible flat keys at top level alongside adapter-result-v1 contract
    return {**metrics, **envelope}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path, help="Input KiCad .kicad_pcb file")
    parser.add_argument("--fab", choices=sorted(FAB_PROFILES), help="Fabricator capability profile")
    parser.add_argument("--regime", choices=REGIMES, default="standard", help="Electrical design regime")
    parser.add_argument("--min-track", type=float, help="Override minimum track width (mm)")
    parser.add_argument("--copper-oz", type=float, default=1.0, help="Copper weight in oz for IPC-2221 ampacity")
    parser.add_argument("--expected-current-a", type=float, help="Verify widest trace ampacity >= expected current (A)")
    args = parser.parse_args()
    try:
        overrides = {"min_track_width_mm": args.min_track} if args.min_track is not None else None
        res = audit_pcb(
            args.pcb,
            limits=overrides,
            fab_profile=args.fab,
            regime=args.regime,
            copper_oz=args.copper_oz,
            expected_current_a=args.expected_current_a,
        )
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"pcb_review: {exc}\n")


if __name__ == "__main__":
    main()

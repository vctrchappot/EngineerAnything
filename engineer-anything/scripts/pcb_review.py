#!/usr/bin/env python3
"""Deterministic pure-stdlib KiCad .kicad_pcb DFM & manufacturing capability auditor."""
import argparse
import json
import re
from pathlib import Path

# Standard affordable 2-layer fab capability limits (JLCPCB / PCBWay / Eurocircuits baseline)
DEFAULT_LIMITS = {
    "min_track_width_mm": 0.127,  # 5 mil
    "min_via_diameter_mm": 0.45,
    "min_via_drill_mm": 0.25,
    "min_tht_drill_mm": 0.30,
    "max_board_x_mm": 400.0,
    "max_board_y_mm": 400.0,
}


def audit_pcb(pcb_path, limits=None):
    lim = {**DEFAULT_LIMITS, **(limits or {})}
    text = Path(pcb_path).read_text(encoding="utf-8", errors="replace")
    if "(kicad_pcb" not in text:
        raise ValueError(f"{pcb_path} does not appear to be a KiCad .kicad_pcb file")

    # Track widths: (segment ... (width X) ...)
    track_widths = [float(m) for m in re.findall(r'\(segment[^)]*\(width\s+([0-9.]+)\)', text)]
    if not track_widths:
        # KiCad 7-9 multi-line segment format
        track_widths = [float(m) for m in re.findall(r'\(segment\b.*?\(width\s+([0-9.]+)\)', text, re.DOTALL)]

    # Vias: (via ... (size D) (drill d) ...)
    vias = re.findall(r'\(via\b.*?\(size\s+([0-9.]+)\).*?\(drill\s+([0-9.]+)\)', text, re.DOTALL)
    via_sizes = [float(v[0]) for v in vias]
    via_drills = [float(v[1]) for v in vias]

    # THT drills: (drill D) inside pads
    pad_drills = [float(m) for m in re.findall(r'\(pad\b.*?\(drill\s+([0-9.]+)\)', text, re.DOTALL)]

    # Board Edge.Cuts bounding box from gr_line / gr_rect
    edge_pts = []
    for m in re.finditer(r'\(gr_(?:line|rect)\b[^)]*?\(start\s+(-?[0-9.]+)\s+(-?[0-9.]+)\)\s*\(end\s+(-?[0-9.]+)\s+(-?[0-9.]+)\).*?\(layer\s+"Edge\.Cuts"\)', text, re.DOTALL):
        edge_pts.append((float(m.group(1)), float(m.group(2))))
        edge_pts.append((float(m.group(3)), float(m.group(4))))

    board_size = None
    if edge_pts:
        xs = [p[0] for p in edge_pts]
        ys = [p[1] for p in edge_pts]
        board_size = [round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)]

    footprint_count = len(re.findall(r'\(footprint\s+', text))
    net_count = len(re.findall(r'\(net\s+\d+\s+"[^"]+"\)', text))

    findings = []
    min_track = min(track_widths) if track_widths else None
    min_via_d = min(via_sizes) if via_sizes else None
    min_via_drill = min(via_drills) if via_drills else None
    min_pad_drill = min(pad_drills) if pad_drills else None

    if min_track is not None and min_track < lim["min_track_width_mm"] - 1e-6:
        findings.append({"severity": "block", "issue": f"Min track width {min_track} mm < fab limit {lim['min_track_width_mm']} mm"})
    if min_via_d is not None and min_via_d < lim["min_via_diameter_mm"] - 1e-6:
        findings.append({"severity": "block", "issue": f"Min via diameter {min_via_d} mm < fab limit {lim['min_via_diameter_mm']} mm"})
    if min_via_drill is not None and min_via_drill < lim["min_via_drill_mm"] - 1e-6:
        findings.append({"severity": "block", "issue": f"Min via drill {min_via_drill} mm < fab limit {lim['min_via_drill_mm']} mm"})
    if min_pad_drill is not None and min_pad_drill < lim["min_tht_drill_mm"] - 1e-6:
        findings.append({"severity": "block", "issue": f"Min THT pad drill {min_pad_drill} mm < fab limit {lim['min_tht_drill_mm']} mm"})
    if board_size is None:
        findings.append({"severity": "block", "issue": "No Edge.Cuts board outline geometry found"})
    elif board_size[0] > lim["max_board_x_mm"] or board_size[1] > lim["max_board_y_mm"]:
        findings.append({"severity": "warn", "issue": f"Board size {board_size} mm exceeds standard panel limits"})

    passed = not any(f["severity"] == "block" for f in findings)
    return {
        "file": str(pcb_path),
        "board_size_mm": board_size,
        "footprint_count": footprint_count,
        "net_count": net_count,
        "track_segment_count": len(track_widths),
        "min_track_width_mm": min_track,
        "via_count": len(vias),
        "min_via_diameter_mm": min_via_d,
        "min_via_drill_mm": min_via_drill,
        "min_pad_drill_mm": min_pad_drill,
        "fab_limits": lim,
        "findings": findings,
        "pass": passed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path, help="Input KiCad .kicad_pcb file")
    parser.add_argument("--min-track", type=float, default=DEFAULT_LIMITS["min_track_width_mm"])
    args = parser.parse_args()
    try:
        res = audit_pcb(args.pcb, {"min_track_width_mm": args.min_track})
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"pcb_review: {exc}\n")


if __name__ == "__main__":
    main()

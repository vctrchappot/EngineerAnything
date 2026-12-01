#!/usr/bin/env python3
"""EA-ENV-01 hardware build, run inside engineer-anything-firmware (KiCad 9 + Freerouting):

    python3 build_board.py /out [--attempts 5] [--passes 80]

design.json -> schematic -> ERC -> netlists -> board (layout.json) -> Freerouting -> DRC with
schematic parity -> fabrication outputs -> mechanical interface JSON for the enclosure.
Every verdict comes from kicad-cli reports written next to the outputs; this script only
sequences the tools and refuses to continue past a failing gate.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EDA = HERE.parent.parent / "scripts" / "eda"
NAME = "mcu-node"
GERBER_LAYERS = "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"


def sh(*cmd, cwd=None, ok=(0,)):
    proc = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)
    if proc.returncode not in ok:
        raise SystemExit(f"$ {' '.join(map(str, cmd))}\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    return proc


def erc_gate(path):
    rep = json.loads(Path(path).read_text())
    v = [x for s in rep.get("sheets", []) for x in s.get("violations", [])]
    if v:
        raise SystemExit(f"ERC: {len(v)} violations, first: {v[0]['description']}")
    return {"violations": 0}


def drc_gate(path):
    rep = json.loads(Path(path).read_text())
    counts = {k: len(rep.get(k, [])) for k in ("violations", "unconnected_items", "schematic_parity")}
    if any(counts.values()):
        raise SystemExit(f"DRC not clean: {counts}")
    return counts


def interface(board_path, layout):
    """Mechanical interface for the enclosure, measured from the routed board with pcbnew."""
    import pcbnew as pcb
    board = pcb.LoadBoard(str(board_path))
    mm = pcb.ToMM
    bb = board.GetBoardEdgesBoundingBox()
    env = layout["height_envelopes_mm"]
    parts = []
    for fp in board.Footprints():
        ref = fp.GetReference()
        b = fp.GetBoundingBox(False, False)  # body + pads, no text
        x0, y0 = mm(b.GetX()), mm(b.GetY())
        holes = [{"x": round(mm(p.GetPosition().x), 3), "y": round(mm(p.GetPosition().y), 3),
                  "drill": round(mm(p.GetDrillSizeX()), 3)}
                 for p in fp.Pads() if p.GetAttribute() == pcb.PAD_ATTRIB_NPTH]
        parts.append({
            "ref": ref,
            "side": "top" if fp.GetLayer() == pcb.F_Cu else "bottom",
            "x": round(mm(fp.GetPosition().x), 3), "y": round(mm(fp.GetPosition().y), 3),
            "rot": round(fp.GetOrientationDegrees(), 1),
            "bbox": [round(x0, 3), round(y0, 3), round(x0 + mm(b.GetWidth()), 3), round(y0 + mm(b.GetHeight()), 3)],
            "height_mm": env.get(ref, env["default"]),
            "height_source": "layout.json height_envelopes_mm (assumed upper bound, not a 3D model)",
            "npth": holes,
        })
    mounts = [h for p in parts if p["ref"].startswith("H") for h in p["npth"]]
    return {
        "units": "mm", "frame": "KiCad board coordinates, origin top-left, +Y down",
        # Design outline; the measured Edge.Cuts bbox includes the 0.05 mm drawing line width.
        "outline": {"x0": 0.0, "y0": 0.0, "w": layout["outline"]["w"], "h": layout["outline"]["h"],
                    "corner_r": layout["outline"].get("corner_r", 0),
                    "measured_edge_bbox": [round(mm(bb.GetX()), 3), round(mm(bb.GetY()), 3),
                                           round(mm(bb.GetRight()), 3), round(mm(bb.GetBottom()), 3)]},
        "thickness_mm": round(mm(board.GetDesignSettings().GetBoardThickness()), 3),
        "cutouts": layout.get("cutouts", []),
        "sensor_island": next((k["rect"] for k in layout.get("keepouts", []) if k.get("name") == "sensor-thermal-island"), None),
        "mounts": mounts,
        "parts": sorted(parts, key=lambda p: p["ref"]),
        "user_interface": layout.get("user_interface", {}),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--attempts", type=int, default=5)
    ap.add_argument("--passes", type=int, default=80)
    args = ap.parse_args()
    out = args.out
    hw = out / "hardware"
    fab = out / "fab"
    for d in (hw, fab / "gerbers"):
        d.mkdir(parents=True, exist_ok=True)
    sch, pcbf = hw / f"{NAME}.kicad_sch", hw / f"{NAME}.kicad_pcb"
    layout = json.loads((HERE / "layout.json").read_text())
    summary = {"kicad": sh("kicad-cli", "version").stdout.strip()}

    # 1. Schematic, ERC, netlists
    sh(sys.executable, EDA / "sch_gen.py", HERE / "design.json", hw)
    sh("kicad-cli", "sch", "erc", "--format", "json", "--severity-all", "--exit-code-violations",
       "-o", hw / "erc.json", sch, ok=(0, 5))
    summary["erc"] = erc_gate(hw / "erc.json")
    sh("kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", hw / f"{NAME}.net", sch)
    sh("kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", hw / f"{NAME}.xml", sch)
    sh("kicad-cli", "sch", "export", "pdf", "-o", fab / f"{NAME}-schematic.pdf", sch)

    # 2. Board, autoroute, DRC with schematic parity
    summary["pcb_gen"] = json.loads(sh(sys.executable, EDA / "pcb_gen.py", hw / f"{NAME}.net",
                                       HERE / "layout.json", pcbf).stdout)
    route = json.loads(sh(sys.executable, EDA / "route.py", pcbf, "--attempts", args.attempts,
                          "--passes", args.passes).stdout)
    summary["route"] = {k: route[k] for k in ("attempts", "segments", "vias", "debris_removed",
                                              "necked_tracks_widened", "freerouting_seconds")}
    for leftover in [*hw.glob(f"{NAME}.dsn"), *hw.glob(f"{NAME}.ses")]:
        leftover.unlink()
    sh("kicad-cli", "pcb", "drc", "--schematic-parity", "--severity-all", "--format", "json",
       "--exit-code-violations", "-o", hw / "drc.json", pcbf, ok=(0, 5))
    (out / "build-summary.json").write_text(json.dumps(summary, indent=2) + "\n")  # kept on failure
    summary["drc"] = drc_gate(hw / "drc.json")

    # 3. Fabrication + assembly outputs (all generated by kicad-cli from the checked board)
    sh("kicad-cli", "pcb", "export", "gerbers", "--layers", GERBER_LAYERS, "--subtract-soldermask",
       "-o", f"{fab / 'gerbers'}/", pcbf)
    sh("kicad-cli", "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
       "--generate-map", "--map-format", "pdf", "-o", f"{fab / 'gerbers'}/", pcbf)
    sh("kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
       "--exclude-dnp", "-o", fab / f"{NAME}-cpl.csv", pcbf)
    sh("kicad-cli", "sch", "export", "bom", "--fields",
       "Reference,Value,Footprint,MPN,Manufacturer,${QUANTITY},${DNP}",
       "--labels", "Refs,Value,Footprint,MPN,Manufacturer,Qty,DNP",
       "--group-by", "Value,Footprint,MPN", "-o", fab / f"{NAME}-bom.csv", sch)
    sh("kicad-cli", "pcb", "export", "step", "--force", "--board-only", "--no-dnp",
       "-o", fab / f"{NAME}-board.step", pcbf)
    sh("kicad-cli", "pcb", "export", "pdf", "--layers", "F.Cu,F.Silkscreen,F.Fab,Edge.Cuts",
       "-o", fab / f"{NAME}-top.pdf", pcbf)
    sh("kicad-cli", "pcb", "export", "pdf", "--layers", "B.Cu,B.Silkscreen,Edge.Cuts", "--mirror",
       "-o", fab / f"{NAME}-bottom.pdf", pcbf)
    sh("kicad-cli", "pcb", "export", "svg", "--layers", "F.Cu,B.Cu,F.Silkscreen,F.Fab,Edge.Cuts",
       "--mode-single", "--fit-page-to-board", "--exclude-drawing-sheet", "-o", fab / f"{NAME}-pcb.svg", pcbf)
    files = sorted(p.name for p in (fab / "gerbers").iterdir() if p.stat().st_size > 0)
    summary["fab_files"] = files

    # 4. Enclosure interface (measured from the routed board)
    iface = interface(pcbf, layout)
    (out / "interface.json").write_text(json.dumps(iface, indent=2) + "\n")
    summary["interface"] = {"mounts": len(iface["mounts"]), "parts": len(iface["parts"])}
    (out / "build-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

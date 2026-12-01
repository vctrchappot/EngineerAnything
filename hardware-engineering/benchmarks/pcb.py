"""Generate the benchmark board through KiCad's native Python bindings."""
import csv
import json
import sys
from pathlib import Path

import pcbnew as pcb

root = Path(sys.argv[1])
board = pcb.BOARD()


def xy(x, y):
    return pcb.VECTOR2I(pcb.FromMM(x), pcb.FromMM(y))


outline = [(0, 0), (32, 0), (32, 22), (0, 22)]
for a, b in zip(outline, outline[1:] + outline[:1]):
    line = pcb.PCB_SHAPE(board)
    line.SetShape(pcb.SHAPE_T_SEGMENT)
    line.SetStart(xy(*a))
    line.SetEnd(xy(*b))
    line.SetLayer(pcb.Edge_Cuts)
    line.SetWidth(pcb.FromMM(0.05))
    board.Add(line)

nets = {}
for name in ("VIN", "VOUT", "GND"):
    net = pcb.NETINFO_ITEM(board, name)
    board.Add(net)
    nets[name] = net


def footprint(reference, value, library, name, x, y, assigned=()):
    part = pcb.FootprintLoad(f"/usr/share/kicad/footprints/{library}.pretty", name)
    if part is None:
        raise RuntimeError(f"Missing footprint {library}:{name}")
    part.SetReference(reference)
    part.SetValue(value)
    part.SetPosition(xy(x, y))
    board.Add(part)
    if not assigned:
        part.Reference().SetVisible(False)
    positions = {}
    for pad in part.Pads():
        index = int(pad.GetNumber() or 0)
        if index and assigned:
            signal = assigned[index - 1]
            pad.SetNet(nets[signal])
            if signal in positions:
                raise RuntimeError(f"Fixture expects one pad per signal on {reference}")
            positions[signal] = pad.GetPosition()
    return positions


header = "PinHeader_1x03_P2.54mm_Vertical"
resistor = "R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"
j1 = footprint("J1", "1x03", "Connector_PinHeader_2.54mm", header, 8, 8, ("VIN", "VOUT", "GND"))
r1 = footprint("R1", "10k", "Resistor_THT", resistor, 15, 8, ("VIN", "VOUT"))
r2 = footprint("R2", "10k", "Resistor_THT", resistor, 15, 14, ("VOUT", "GND"))
mounts = [[3, 3], [29, 3], [3, 19], [29, 19]]
for index, (x, y) in enumerate(mounts, 1):
    footprint(f"H{index}", "Mount", "MountingHole", "MountingHole_2.2mm_M2", x, y)


def route(signal, layer, *path):
    for start, end in zip(path, path[1:]):
        track = pcb.PCB_TRACK(board)
        track.SetStart(start)
        track.SetEnd(end)
        track.SetLayer(layer)
        track.SetWidth(pcb.FromMM(0.35))
        track.SetNet(nets[signal])
        board.Add(track)


route("VIN", pcb.F_Cu, j1["VIN"], r1["VIN"])
route("VOUT", pcb.B_Cu, j1["VOUT"], xy(13, 10.54), r2["VOUT"])
route("VOUT", pcb.B_Cu, r2["VOUT"], xy(21, 11), r1["VOUT"])
route("GND", pcb.F_Cu, j1["GND"], xy(11, 16), xy(21, 16), r2["GND"])
pcb.SaveBoard(str(root / "divider.kicad_pcb"), board)
(root / "interface.json").write_text(json.dumps({
    "units": "mm", "frame": "CAD X=KiCad X, Y=-KiCad Y, Z up",
    "size": [32, 22, pcb.ToMM(board.GetDesignSettings().GetBoardThickness())],
    "mounts": mounts,
    "header_keepout_xy": [6, 7, 10, 15],
    "header_height_limit": 9,
}, indent=2))
with (root / "bom.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerows([("Reference", "Value", "Footprint", "Assembly"),
                      ("J1", "1x03", header, "Through-hole"),
                      ("R1 R2", "10k", resistor, "Through-hole")])

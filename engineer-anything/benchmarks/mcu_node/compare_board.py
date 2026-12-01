#!/usr/bin/env python3
"""Compare clean KiCad rebuilds, allowing only tiny differences in derived copper fills."""
import json
import sys
from pathlib import Path

import pcbnew as pcb

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "eda"))
from pcb_text import _top_level_nodes

# One square micrometre per zone/layer. Observed KiCad 9.0.2 rounding was
# 0.245 square micrometres. Added points on straight edges contribute no area.
FILL_AREA_LIMIT_MM2 = 0.000001


def without_fill(text):
    """Remove only KiCad's generated filled_polygon children of top-level zones."""
    removals = []
    for start, end, kind, body in _top_level_nodes(text):
        if kind == "zone":
            offset = text.index(body, start, end)
            removals.extend((offset + a, offset + b) for a, b, child, _ in _top_level_nodes(body)
                            if child == "filled_polygon")
    for start, end in reversed(removals):
        text = text[:start] + text[end:]
    return text


def fills(board):
    polygons = {}
    for zone in board.Zones():
        if zone.GetIsRuleArea() or not zone.IsFilled():
            continue
        for layer in zone.GetLayerSet().Seq():
            if zone.HasFilledPolysForLayer(layer):
                key = (zone.m_Uuid.AsString(), board.GetLayerName(layer))
                shape = pcb.SHAPE_POLY_SET(zone.GetFilledPolysList(layer))
                shape.Unfracture()
                if not shape.IsEmpty():
                    polygons[key] = shape
    return polygons


def compare(first, second):
    source_matches = without_fill(first.read_text(encoding="utf-8")) == without_fill(second.read_text(encoding="utf-8"))
    report = {"editable_layout_identical": source_matches, "fill_area_limit_mm2": FILL_AREA_LIMIT_MM2,
              "equivalent": False}
    if not source_matches:
        return report
    a, b = fills(pcb.LoadBoard(str(first))), fills(pcb.LoadBoard(str(second)))
    if not a or a.keys() != b.keys():
        return {**report, "fill_zone_layers_identical": False}

    differences = []
    for key, shape in sorted(a.items()):
        other = b[key]
        same_topology = (shape.OutlineCount() == other.OutlineCount()
                         and sorted(shape.HoleCount(i) for i in range(shape.OutlineCount()))
                         == sorted(other.HoleCount(i) for i in range(other.OutlineCount())))
        xor = pcb.SHAPE_POLY_SET()
        xor.BooleanXor(shape, other)
        # KiCad coordinates use nanometres. Get unsigned area from the XOR polygons.
        area = abs(xor.Area()) / pcb.FromMM(1) ** 2
        differences.append({"zone": key[0], "layer": key[1], "xor_mm2": area,
                            "topology_identical": same_topology})
    return {**report, "fill_zone_layers_identical": True, "fill_differences": differences,
            "equivalent": all(row["topology_identical"] and row["xor_mm2"] <= FILL_AREA_LIMIT_MM2
                              for row in differences)}


if __name__ == "__main__":
    print(json.dumps(compare(*(Path(arg) for arg in sys.argv[1:]))))

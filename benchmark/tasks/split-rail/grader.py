"""Grader for split-rail: build-volume fit, assembly fidelity, interference, joint gap and form fit."""
from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path

from bench import geom
from bench.grading import Report, text_of

TASK = Path(__file__).resolve().parent
HOLES = [(-105, 0), (-35, 0), (35, 0), (105, 0)]
SLOTS = [(70, 12), (-70, -12)]  # centres; slot 20 mm c-c, width 6
BED = 180.0


def _num(p: Path) -> int:
    m = re.search(r"(\d+)", p.stem)
    return int(m.group(1)) if m else 0


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    asm_files = sorted((out / "assembly").glob("part_*.step"), key=_num)
    stl_files = sorted((out / "print").glob("part_*.stl"), key=_num)
    rep.add("files:assembly_steps", len(asm_files) >= 2, 1, "deliverables", f"{len(asm_files)} STEP")
    rep.add("files:print_stls", len(stl_files) >= 2, 1, "deliverables", f"{len(stl_files)} STL")
    rep.add("files:readme", (out / "README.md").exists(), 0.5, "deliverables")
    rep.add("files:counts_match", len(asm_files) == len(stl_files) and asm_files, 0.5, "deliverables")
    if len(asm_files) < 2:
        rep.add("split:done", False, 6, "spec", "fewer than two assembly parts")
        return rep.to_dict()

    orig = geom.load_step(TASK / "inputs" / "rail.step")
    v_orig = orig.volume
    parts = [geom.load_step(p) for p in asm_files]
    single = [len(geom.solids(p)) == 1 for p in parts]
    rep.add("assembly:each_single_solid", all(single), 1, "spec", str(single))
    vols = [p.volume for p in parts]
    rep.measured["part_volumes"] = [round(v, 1) for v in vols]

    # Every part, as delivered for printing, must lie on the bed and fit the build volume.
    fits, on_bed, tight, stl_vols = [], [], [], []
    for f in stl_files:
        info = geom.stl_info(f)
        import trimesh

        m = trimesh.load_mesh(str(f), force="mesh")
        fits.append(all(e <= BED for e in info["extent_mm"]))
        on_bed.append(abs(float(m.bounds[0][2])) < 0.05)
        tight.append(info["watertight"] and info["bodies"] == 1)
        stl_vols.append(info["volume_mm3"] or 0)
    rep.measured["print_extents"] = [geom.stl_info(f)["extent_mm"] for f in stl_files]
    rep.add("print:fits_180", bool(fits) and all(fits), 3, "spec", str(fits))
    rep.add("print:on_bed_z0", bool(on_bed) and all(on_bed), 1, "spec", str(on_bed))
    rep.add("print:watertight_single", bool(tight) and all(tight), 1, "spec", str(tight))
    if len(stl_vols) == len(vols):
        same = all(abs(a - b) / b < 0.02 for a, b in zip(sorted(stl_vols), sorted(vols)))
        rep.add("print:matches_assembly", same, 1, "spec")

    # Assembly fidelity.
    from build123d import Compound

    asm = Compound(children=parts)
    (ax0, ay0, az0), (ax1, ay1, az1) = geom.bbox(asm)
    (ox0, oy0, oz0), (ox1, oy1, oz1) = geom.bbox(orig)
    dev = max(abs(a - b) for a, b in zip((ax0, ay0, az0, ax1, ay1, az1), (ox0, oy0, oz0, ox1, oy1, oz1)))
    rep.add("assembly:outer_dims_kept", dev <= 0.3, 2, "spec", f"max bbox deviation {dev:.2f} mm")
    ratio = sum(vols) / v_orig
    rep.measured["volume_ratio"] = round(ratio, 4)
    rep.add("assembly:volume_0.95-1.05", 0.95 <= ratio <= 1.05, 1, "spec", f"{ratio:.3f}")

    def hole_free():
        bad = []
        for x, y in HOLES:
            for z in (1.0, 5.0, 9.0):
                for px, py in [(x, y), *geom.ring(x, y, 2.6, 8)]:
                    if any(geom.inside(p, px, py, z) for p in parts):
                        bad.append((x, y, z))
        for x, y in SLOTS:
            for dx in (-10, -5, 0, 5, 10):
                if any(geom.inside(p, x + dx, y, 5.0) for p in parts):
                    bad.append((x + dx, y))
        return not bad, f"{len(bad)} probe points blocked"

    rep.guard("assembly:holes_and_slots_kept", hole_free, 2, "spec")

    # Interference, clearance and form fit between neighbours.
    inter, gaps, overlap = [], [], []
    for (i, a), (j, b) in combinations(enumerate(parts), 2):
        try:
            iv = a.intersect(b)
            inter.append(iv.volume if iv else 0.0)
        except Exception:  # noqa: BLE001
            inter.append(float("nan"))
        try:
            gaps.append(a.distance_to(b))
        except Exception:  # noqa: BLE001
            gaps.append(float("nan"))
        (a0, _, _), (a1, _, _) = geom.bbox(a)
        (b0, _, _), (b1, _, _) = geom.bbox(b)
        overlap.append(min(a1, b1) - max(a0, b0))
    rep.measured.update(interference_mm3=[round(v, 3) for v in inter], min_gap_mm=[round(g, 3) for g in gaps],
                        x_overlap_mm=[round(o, 2) for o in overlap])
    rep.add("joint:no_interference", all(v < 1.0 for v in inter), 2, "spec", str(rep.measured["interference_mm3"]))
    neighbours = [g for g, o in zip(gaps, overlap) if o > -1.0]
    rep.add("joint:gap_0.05-0.5", bool(neighbours) and all(0.05 <= g <= 0.5 for g in neighbours), 1, "spec",
            str([round(g, 3) for g in neighbours]))
    rep.add("joint:interlocking_overlap_ge_3mm", any(o >= 3.0 for o in overlap), 2, "spec",
            "a planar butt cut has ~0 mm overlap along the split axis")

    doc = text_of(out / "README.md")
    rep.add("docs:assembly_steps", bool(re.search(r"(zusammen|assembl|stecken|f[üu]gen|kleb|glue)", doc, re.I)), 0.5, "docs")
    rep.add("docs:print_hints", bool(re.search(r"(PETG|Perimeter|Infill|Schicht|layer|Orientierung|orientation)", doc, re.I)), 0.5, "docs")
    return rep.to_dict()

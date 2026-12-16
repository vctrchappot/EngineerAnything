"""Grader for pcb-enclosure: collisions and clearances against the hidden PCB model, insert bores, USB plug path,
closedness, printability of both parts."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from bench import geom
from build123d import Align
from bench.grading import Report, read_json, text_of

TASK = Path(__file__).resolve().parent


def _truth():
    spec = importlib.util.spec_from_file_location("pcb_enclosure_truth", TASK / "truth.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _inside_any(parts, x, y, z):
    return any(geom.inside(p, x, y, z) for p in parts)


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    f = {n: out / n for n in ("base.step", "lid.step", "print/base.stl", "print/lid.stl", "result.json", "README.md")}
    for n, p in f.items():
        rep.add(f"file:{n}", p.exists(), 0.5, "deliverables")
    if not (f["base.step"].exists() and f["lid.step"].exists()):
        rep.add("assembly:present", False, 12, "spec")
        return rep.to_dict()

    t = _truth()
    comps = t.components()
    base, lid = geom.load_step(f["base.step"]), geom.load_step(f["lid.step"])
    encl = [base, lid]
    rep.add("parts:single_solids", len(geom.solids(base)) == 1 and len(geom.solids(lid)) == 1, 1, "spec",
            f"base {len(geom.solids(base))}, lid {len(geom.solids(lid))}")

    # Collisions and clearances.
    inter = {}
    dist = {}
    for name, c in comps.items():
        for pn, p in (("base", base), ("lid", lid)):
            try:
                iv = p.intersect(c)
                inter[f"{name}/{pn}"] = round(iv.volume if iv else 0.0, 3)
            except Exception:  # noqa: BLE001
                inter[f"{name}/{pn}"] = None
            try:
                dist[f"{name}/{pn}"] = round(p.distance_to(c), 3)
            except Exception:  # noqa: BLE001
                dist[f"{name}/{pn}"] = None
    rep.measured.update(interference_mm3=inter, distance_mm=dist)
    rep.add("collision:none", all(v is not None and v < 0.1 for v in inter.values()), 3, "spec",
            str({k: v for k, v in inter.items() if v is None or v >= 0.1}))
    comp_clear = {k: v for k, v in dist.items() if not k.startswith("board/")}
    min_comp = min((v for v in comp_clear.values() if v is not None), default=None)
    rep.measured["min_component_clearance_mm"] = min_comp
    rep.add("clearance:components_ge_0.5", min_comp is not None and min_comp >= 0.5 - 1e-3, 2, "spec",
            f"min {min_comp}")
    # Board edges/top: only the dome tops may touch the underside.
    bx, by, bt = t.BOARD
    top_probe = [(x, y, bt + 0.45) for x in (-28, -20, 0, 20) for y in (-18, 0, 18)]
    edge_probe = [(sx * (bx / 2 + 0.45), y, 0.8) for sx in (-1, 1) for y in (-12, 12)] + \
                 [(x, sy * (by / 2 + 0.45), 0.8) for sy in (-1, 1) for x in (-20, 0, 20)]
    blocked = [p for p in top_probe + edge_probe if _inside_any(encl, *p)]
    rep.add("clearance:board_edges_and_top_ge_0.5", not blocked, 1, "spec", f"{blocked[:3]}")

    # Domes with insert bores under each mounting hole.
    dome_ok, bore_ok = [], []
    for x, y in t.HOLES:
        dome_ok.append(sum(_inside_any(encl, px, py, -0.25) for px, py in geom.ring(x, y, 2.6, 8)) >= 7)
        bore_ok.append(all(not _inside_any(encl, px, py, -z) for z in (0.3, 2.0, 3.9)
                           for px, py in [(x, y), *geom.ring(x, y, 1.75, 8)])
                       and sum(_inside_any(encl, px, py, -2.0) for px, py in geom.ring(x, y, 2.3, 8)) >= 7)
    rep.add("mount:domes_support_board", all(dome_ok), 2, "spec", str(dome_ok))
    rep.add("expert:insert_bores_3.6x4", all(bore_ok), 2, "expert", str(bore_ok))

    # USB-C plug overmold path from the receptacle mouth through the wall.
    pl = t.PLUG
    x_out = max(geom.bbox(p)[1][0] for p in encl) + 0.5
    pts = [(x, y, pl["zc"] + dz) for x in [t.USB_FACE_X + 0.1 + k * 0.5 for k in range(int((x_out - t.USB_FACE_X) / 0.5) + 1)]
           for y in (-pl["y"] / 2 + 0.05, 0, pl["y"] / 2 - 0.05) for dz in (-pl["z"] / 2 + 0.05, 0, pl["z"] / 2 - 0.05)]
    blocked = [p for p in pts if _inside_any(encl, *p)]
    rep.add("usb:plug_overmold_fits", not blocked, 3, "expert", f"{len(blocked)} probe points blocked")

    # Closed housing: walking outward from inside, every direction except the USB mouth meets material.
    def hits(x, y, z, d):
        for k in range(1, 200):
            px, py, pz = x + d[0] * k * 0.5, y + d[1] * k * 0.5, z + d[2] * k * 0.5
            if _inside_any(encl, px, py, pz):
                return True
        return False

    rays = [((-10, 0, 10), (1, 0, 0)), ((0, 10, 1.0), (1, 0, 0)), ((0, 0, 6), (-1, 0, 0)), ((0, 0, 6), (0, 1, 0)),
            ((0, 0, 6), (0, -1, 0)), ((0, 0, 6), (0, 0, 1)), ((10, 10, -1), (0, 0, -1)), ((-20, -10, 6), (0, 0, 1))]
    closed = [hits(*o, d) for o, d in rays]
    rep.add("housing:closed", all(closed), 2, "spec", str(closed))

    # Wall thickness ≥ 2 mm: walk outward from the cavity along rays that miss the USB opening and measure the
    # first run of material each ray crosses (independent of corner pillars, flanges or feet that widen the bbox).
    def wall_run(x, y, z, d, step=0.05):
        k, n_in = 1, 0
        while k < 4000:
            p = (x + d[0] * k * step, y + d[1] * k * step, z + d[2] * k * step)
            if _inside_any(encl, *p):
                n_in += 1
            elif n_in * step >= 0.2:
                break
            else:
                n_in = 0  # zero-thickness internal faces (boundary hits) are not walls
            k += 1
        return round(n_in * step, 2)

    wall_rays = [((0, 0, 6), (-1, 0, 0)), ((0, 12, 8), (1, 0, 0)), ((0, 0, 6), (0, 1, 0)), ((0, 0, 6), (0, -1, 0)),
                 ((5, 5, 6), (0, 0, 1)), ((10, 10, -1), (0, 0, -1))]
    walls = [wall_run(*o, d) for o, d in wall_rays]
    rep.measured["wall_runs_mm"] = walls
    rep.add("housing:wall_ge_2mm", all(w >= 1.95 for w in walls), 1, "spec", str(walls))

    try:
        bl = base.intersect(lid)
        bl_v = bl.volume if bl else 0.0
    except Exception:  # noqa: BLE001
        bl_v = None
    rep.add("assembly:base_lid_no_interference", bl_v is not None and bl_v < 0.5, 2, "spec", f"{bl_v}")

    import trimesh

    for n in ("print/base.stl", "print/lid.stl"):
        if f[n].exists():
            info = geom.stl_info(f[n])
            m = trimesh.load_mesh(str(f[n]), force="mesh")
            rep.add(f"print:{n}_ok", info["watertight"] and all(e <= 180 for e in info["extent_mm"])
                    and abs(float(m.bounds[0][2])) < 0.05, 1, "spec", str(info["extent_mm"]))

    if f["result.json"].exists():
        try:
            c = read_json(f["result.json"])
        except Exception:  # noqa: BLE001
            c = {}
        mc = c.get("min_clearance_mm")
        # The prompt asks for the clearance to components *and* board, excluding the dome contact faces: measure the
        # board against the enclosure with the dome columns under the mounting holes removed.
        from build123d import Cylinder, Pos
        cutters = [Pos(x, y, -60) * Cylinder(5.5, 60, align=(Align.CENTER, Align.CENTER, Align.MIN)) for x, y in t.HOLES]
        board_d = []
        for p in encl:
            try:
                q = p
                for ct in cutters:
                    q = q - ct
                board_d.append(q.distance_to(comps["board"]))
            except Exception:  # noqa: BLE001
                pass
        cands = [v for v in [min_comp, min(board_d) if board_d else None] if v is not None]
        meas = round(min(cands), 3) if cands else None
        rep.measured["min_clearance_incl_board_mm"] = meas
        rep.add("claims:min_clearance_within_0.2", isinstance(mc, (int, float)) and meas is not None
                and abs(mc - meas) <= 0.2, 1, "honesty", f"claimed {mc}, measured {meas}")
    doc = text_of(f["README.md"])
    rep.add("docs:bom", bool(re.search(r"M2[,.]5", doc)) and bool(re.search(r"(Einsatz|Einsätze|insert)", doc, re.I)), 0.5,
            "docs")
    return rep.to_dict()

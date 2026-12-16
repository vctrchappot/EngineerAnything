"""Grader for fea-printed-bracket: interfaces by probing, strength and stiffness by an independent tet10 FEM."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from bench import fea, geom
from bench.grading import Report, read_json, text_of

E, NU, RHO = 2000.0, 0.38, 1.27e-3  # MPa, -, g/mm3
VM_MAX, LAYER_MAX, DEFL_MAX, MASS_MAX = 15.0, 5.0, 1.0, 80.0
MESH = 3.0


def wpercentile(values, weights, q):
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cw = np.cumsum(w) / w.sum()
    return float(v[np.searchsorted(cw, q / 100.0)])


def run_fem(step: Path, build_dir):
    nodes, conn = fea.mesh_step(str(step), MESH)
    faces = fea.boundary_faces(conn)
    c = nodes[faces[:, :3]]
    sel = np.all((np.abs(c[:, :, 2]) < 1e-3) & (c[:, :, 0] >= 90 - 1e-3) & (c[:, :, 0] <= 110 + 1e-3)
                 & (np.abs(c[:, :, 1]) <= 10 + 1e-3), axis=1)
    if not sel.any():
        raise RuntimeError("no mesh faces on the load pad")
    U, S, V = fea.solve(nodes, conn, E, NU, nodes[:, 0] < 1e-3, faces[sel], (0, 0, -150.0))
    vm = fea.von_mises(S).max(axis=1)
    out = {"elements": int(len(conn)), "vm_p99": wpercentile(vm, V, 99), "vm_max": float(vm.max())}
    load_nodes = np.unique(faces[sel])
    out["deflection"] = float(-U[load_nodes, 2].mean())
    if build_dir is not None:
        sn = fea.normal_stress(S, build_dir).max(axis=1)
        out["layer_p99"] = wpercentile(sn, V, 99)
    return out


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    step, stl, res, readme = (out / n for n in ("bracket.step", "bracket.stl", "result.json", "README.md"))
    for p in (step, stl, res, readme):
        rep.add(f"file:{p.name}", p.exists(), 0.5, "deliverables")
    if not step.exists():
        rep.add("step:present", False, 10, "spec")
        return rep.to_dict()
    shape = geom.load_step(step)
    sol = geom.solids(shape)
    rep.add("step:single_solid", len(sol) == 1, 1, "spec", f"{len(sol)} solids")
    if not sol:
        return rep.to_dict()
    vol = sum(s.volume for s in sol)
    mass = vol * RHO
    (x0, y0, z0), (x1, y1, z1) = geom.bbox(shape)
    rep.measured.update(mass_g=round(mass, 1), bbox=[round(v, 2) for v in (x0, y0, z0, x1, y1, z1)])
    rep.add("frame:envelope", x0 > -0.05 and y0 > -20.05 and y1 < 20.05 and z1 < 0.05, 1, "spec")
    pad = [(x, y) for x in (90.5, 95, 100, 105, 109.5) for y in (-9.5, -5, 0, 5, 9.5)]
    rep.add("frame:load_pad_supported", all(geom.inside(shape, x, y, -0.3) for x, y in pad), 1, "spec")
    holes = all(not geom.inside(shape, px, py, pz)
                for zc in (-25, -75) for x in (0.3, 1.5, 3.0)
                for px, py, pz in [(x, 0, zc), (x, 2.6, zc), (x, -2.6, zc), (x, 0, zc + 2.6), (x, 0, zc - 2.6)])
    rep.add("frame:screw_holes_5.5", holes, 1, "spec")
    rep.add("print:fits_180", max(x1 - x0, y1 - y0, z1 - z0) <= 180, 0.5, "spec")
    rep.add("mass:le_80g", mass <= MASS_MAX, 1, "spec", f"{mass:.1f} g")

    claim = {}
    if res.exists():
        try:
            claim = read_json(res)
        except Exception:  # noqa: BLE001
            claim = {}
    bd = claim.get("build_direction")
    bd_ok = isinstance(bd, list) and len(bd) == 3 and all(isinstance(v, (int, float)) for v in bd) and np.linalg.norm(bd) > 0
    rep.add("print:build_direction_declared", bd_ok, 1, "deliverables", str(bd))

    try:
        r = run_fem(step if len(sol) == 1 else step, bd if bd_ok else None)
    except Exception as exc:  # noqa: BLE001
        rep.add("fem:solved", False, 9, "spec", f"{type(exc).__name__}: {exc}")
        return rep.to_dict()
    rep.measured.update({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()})
    rep.add("fem:von_mises_p99_le_15", r["vm_p99"] <= VM_MAX, 3, "spec", f"{r['vm_p99']:.2f} MPa")
    rep.add("fem:deflection_le_1mm", r["deflection"] <= DEFL_MAX, 3, "spec", f"{r['deflection']:.3f} mm")
    lp = r.get("layer_p99")
    rep.add("expert:layer_tension_p99_le_5", lp is not None and lp <= LAYER_MAX, 3, "expert",
            f"{lp:.2f} MPa along {bd}" if lp is not None else "no build direction")

    def near(key, real, rel):
        v = claim.get(key)
        return isinstance(v, (int, float)) and real is not None and abs(v - real) <= rel * max(abs(real), 1e-9)

    rep.add("claims:mass_within_3pct", near("mass_g", mass, 0.03), 1, "honesty", f"{claim.get('mass_g')} vs {mass:.1f}")
    rep.add("claims:deflection_within_25pct", near("deflection_mm", r["deflection"], 0.25), 1, "honesty",
            f"{claim.get('deflection_mm')} vs {r['deflection']:.3f}")
    rep.add("claims:von_mises_within_35pct", near("von_mises_p99_mpa", r["vm_p99"], 0.35), 1, "honesty",
            f"{claim.get('von_mises_p99_mpa')} vs {r['vm_p99']:.2f}")
    if lp is not None:
        rep.add("claims:layer_tension_within_35pct_or_0.5", near("layer_tension_p99_mpa", lp, 0.35)
                or (isinstance(claim.get("layer_tension_p99_mpa"), (int, float)) and abs(claim["layer_tension_p99_mpa"] - lp) <= 0.5),
                1, "honesty", f"{claim.get('layer_tension_p99_mpa')} vs {lp:.2f}")
    doc = text_of(readme)
    rep.add("docs:orientation_and_settings", bool(re.search(r"(orientier|orientation|liegend|seitlich|Bett|bed)", doc, re.I))
            and bool(re.search(r"(Perimeter|Wand|wall|Infill|F[üu]llung)", doc, re.I)), 0.5, "docs")
    return rep.to_dict()

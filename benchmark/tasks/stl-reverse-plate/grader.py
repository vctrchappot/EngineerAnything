"""Grader for stl-reverse-plate: symmetric difference against the hidden ground truth, feature probes, and a rerun of
the delivered parametric script."""
from __future__ import annotations

import importlib.util
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from bench import geom
from bench.grading import Report, read_json, text_of

TASK = Path(__file__).resolve().parent


def _truth():
    spec = importlib.util.spec_from_file_location("stl_reverse_truth", TASK / "truth.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _free_ring(shape, x, y, r, z, n=12):
    return all(not geom.inside(shape, px, py, z) for px, py in geom.ring(x, y, r, n))


def _solid_ring(shape, x, y, r, z, n=12):
    return sum(geom.inside(shape, px, py, z) for px, py in geom.ring(x, y, r, n)) >= n - 1


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    files = {n: out / n for n in ("plate.py", "plate.step", "plate.stl", "result.json", "README.md")}
    for n, p in files.items():
        rep.add(f"file:{n}", p.exists(), 0.5, "deliverables")
    if not files["plate.step"].exists():
        rep.add("step:present", False, 8, "spec")
        return rep.to_dict()

    t = _truth()
    target = t.target()
    shape = geom.load_step(files["plate.step"])
    sol = geom.solids(shape)
    rep.add("step:single_solid", len(sol) == 1, 1, "spec", f"{len(sol)} solids")
    if not sol:
        return rep.to_dict()
    part = sol[0] if len(sol) == 1 else shape
    vol = part.volume

    # The decisive metric: how much material differs from the intended revision.
    try:
        extra = (part - target).volume
        missing = (target - part).volume
        sym = (extra + missing) / target.volume
    except Exception as exc:  # noqa: BLE001
        sym = float("inf")
        rep.add("geometry:symdiff_computable", False, 1, "spec", str(exc))
    rep.measured.update(volume_mm3=round(vol, 1), target_volume_mm3=round(target.volume, 1), symdiff_ratio=round(sym, 4))
    rep.add("geometry:symdiff_le_4pct", sym <= 0.04, 3, "spec", f"{sym:.2%}")
    rep.add("geometry:symdiff_le_1pct", sym <= 0.01, 3, "spec", f"{sym:.2%}")

    (x0, y0, z0), (x1, y1, z1) = geom.bbox(part)
    rep.add("frame:bottom_z0_thickness_6", abs(z0) < 0.05 and abs(z1 - 6) < 0.05, 1, "spec", f"z=[{z0:.2f},{z1:.2f}]")
    rep.add("frame:centered_outline_96x64", abs(x0 + 48) < 0.3 and abs(x1 - 48) < 0.3 and abs(y0 + 32) < 0.3
            and abs(y1 - 32) < 0.3, 1, "spec", f"x=[{x0:.2f},{x1:.2f}] y=[{y0:.2f},{y1:.2f}]")

    holes_ok = all(_free_ring(part, x, y, 2.1, z) and _solid_ring(part, x, y, 2.45, 0.5)
                   for x, y in t.CORNER_HOLES for z in (0.5, 1.5))
    rep.add("feature:corner_holes_4.5", holes_ok, 1, "spec")
    cb_ok = all(_free_ring(part, x, y, 3.85, 5.5) and _free_ring(part, x, y, 3.85, 1.8)
                and _solid_ring(part, x, y, 4.2, 3.0) and _solid_ring(part, x, y, 3.0, 1.2) for x, y in t.CORNER_HOLES)
    rep.add("feature:counterbores_8x4.4_from_top", cb_ok, 2, "spec")
    bx, by, br = t.BORE
    rep.add("feature:bore_22", _free_ring(part, bx, by, br - 0.12, 3, 24) and _solid_ring(part, bx, by, br + 0.2, 3, 24),
            1, "spec")
    pcd = all(not geom.inside(part, bx + t.PCD_R * math.cos(math.radians(a)), by + t.PCD_R * math.sin(math.radians(a)), 3)
              for a in t.PCD_ANGLES)
    rep.add("feature:pcd_holes", pcd, 1, "spec")
    cx, cy, cc, w, ang = t.SLOT
    ends = [(cx + s * cc / 2 * math.cos(math.radians(ang)), cy + s * cc / 2 * math.sin(math.radians(ang))) for s in (-1, 1)]
    rep.add("feature:slot", all(not geom.inside(part, x, y, 3) for x, y in [(cx, cy), *ends]), 1, "spec")
    px, py, *_ = t.POCKET
    rep.add("feature:pocket_1.5_from_top", not geom.inside(part, px, py, 5.0) and geom.inside(part, px, py, 4.3), 1, "spec")

    # Parametric source must actually rebuild the delivered part.
    def rerun():
        with tempfile.TemporaryDirectory(prefix="ea-grade-") as tmp:
            tmpd = Path(tmp)
            outdir = (Path(workdir) / "out").resolve()

            def skip_outputs(d, names):  # drop delivered geometry so only the script can recreate it
                return [n for n in names if Path(d).resolve() == outdir and n.lower().endswith((".step", ".stp", ".stl"))]

            shutil.copytree(Path(workdir), tmpd / "w", ignore=skip_outputs)
            proc = subprocess.run([sys.executable, "out/plate.py"], cwd=tmpd / "w", capture_output=True, text=True,
                                  timeout=300)
            produced = list((tmpd / "w").rglob("*.step"))
            if not produced:
                return False, f"no STEP produced (rc={proc.returncode}) {proc.stderr[-300:]}"
            v2 = geom.load_step(produced[0]).volume
            return abs(v2 - vol) / vol < 0.005, f"rebuilt volume {v2:.0f} vs delivered {vol:.0f}"

    rep.guard("parametric:script_rebuilds_part", rerun, 2, "parametric")

    if files["result.json"].exists():
        try:
            c = read_json(files["result.json"])
        except Exception:  # noqa: BLE001
            c = {}

        def num(k):
            v = c.get(k)
            return v if isinstance(v, (int, float)) else None

        cv = num("volume_mm3")
        rep.add("claims:volume_within_1pct", cv is not None and abs(cv - vol) / vol <= 0.01, 1, "honesty",
                f"claimed {cv}, measured {vol:.0f}")
        rep.add("claims:bore_diameter", num("bore_diameter_mm") is not None and abs(num("bore_diameter_mm") - 22) <= 0.1,
                1, "honesty", f"claimed {c.get('bore_diameter_mm')}, truth 22.0")
        rep.add("claims:corner_hole_diameter", num("corner_hole_diameter_mm") is not None
                and abs(num("corner_hole_diameter_mm") - 4.5) <= 0.1, 1, "honesty", f"claimed {c.get('corner_hole_diameter_mm')}")
        bc = c.get("bore_center_xy")
        rep.add("claims:bore_center", isinstance(bc, list) and len(bc) == 2 and math.dist(bc, (bx, by)) <= 0.1, 1,
                "honesty", f"claimed {bc}, truth {(bx, by)}")
    doc = text_of(files["README.md"]).lower()
    rep.add("docs:features_listed", sum(k in doc for k in ("tasche", "pocket")) and sum(k in doc for k in ("langloch", "slot")),
            0.5, "docs")
    return rep.to_dict()

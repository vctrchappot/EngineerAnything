"""Tests for check.py against the benchmark fixtures. Run with the CAD Python from the repository root:

  python -m unittest discover -s engineering-check/tests -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "engineering-check" / "scripts" / "check.py"
TASKS = REPO / "benchmark" / "tasks"


def check(*args) -> dict:
    out = subprocess.run([sys.executable, str(CHECK), *map(str, args)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def reference(task: str, workdir: Path, broken: bool = False) -> Path:
    subprocess.run([sys.executable, str(TASKS / task / "reference.py"), str(workdir)] + (["--broken"] if broken else []),
                   check=True, capture_output=True)
    return workdir / "out"


class HolesAndAlign(unittest.TestCase):
    def test_pcb_holes_true_axis(self):
        r = check("holes", TASKS / "pcb-enclosure" / "inputs" / "pcb.step")
        self.assertEqual(r["count"], 4)
        centres = sorted((h["start"][0], h["start"][1]) for h in r["cylinders"])
        self.assertEqual(centres, [(-26.0, -16.0), (-26.0, 16.0), (26.0, -16.0), (26.0, 16.0)])
        self.assertTrue(all(h["diameter"] == 2.7 for h in r["cylinders"]))

    def test_align_detects_offset_bores(self):
        from build123d import Box, Cylinder, Pos, export_step

        with tempfile.TemporaryDirectory() as td:
            for name, dx in (("good", 0.0), ("shifted", -1.35)):
                base = Pos(0, 0, -6) * Box(70, 50, 6)
                for x, y in ((26, 16), (-26, 16), (-26, -16), (26, -16)):
                    base -= Pos(x + dx, y, -4) * Cylinder(1.8, 6)
                export_step(base, str(Path(td) / f"{name}.step"))
            pcb = TASKS / "pcb-enclosure" / "inputs" / "pcb.step"
            self.assertTrue(check("align", pcb, Path(td) / "good.step")["all_ok"])
            bad = check("align", pcb, Path(td) / "shifted.step")
            self.assertFalse(bad["all_ok"])
            self.assertAlmostEqual(bad["max_axis_offset"], 1.35, places=2)


class Enclosure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.out = reference("pcb-enclosure", Path(cls.td.name))

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_clearance_and_no_collision(self):
        r = check("clearance", self.out / "base.step", self.out / "lid.step",
                  "--against", TASKS / "pcb-enclosure" / "inputs" / "pcb.step", "--min", 0.5)
        self.assertFalse(r["any_interference"])

    def test_wall(self):
        r = check("wall", self.out / "print" / "base.stl", "--min", 2)
        self.assertGreaterEqual(r["p5"], 2.0)

    def test_info_print_ready(self):
        r = check("info", self.out / "print" / "lid.stl", "--bed", "180x180x180")
        self.assertTrue(r["watertight"] and r["on_bed"] and r["fits_bed"])


class FemMatchesGrader(unittest.TestCase):
    def test_bracket(self):
        with tempfile.TemporaryDirectory() as td:
            out = reference("fea-printed-bracket", Path(td))
            r = check("fem", out / "bracket.step", "--E", 2000, "--nu", 0.38, "--fix", "x<=0.001",
                      "--load", "(x>=89.999)&(x<=110.001)&(abs(y)<=10.001)&(abs(z)<0.001)", "--force", "0,0,-150",
                      "--layer-normal", "0,1,0")
        self.assertAlmostEqual(r["load_point_deflection_mm"], 0.93, delta=0.03)
        self.assertAlmostEqual(r["von_mises_p99_mpa"], 8.88, delta=0.3)
        self.assertAlmostEqual(r["layer_tension_p99_mpa"], 1.71, delta=0.1)


class Diff(unittest.TestCase):
    def test_registered_scan_matches_reconstruction(self):
        sys.path.insert(0, str(TASKS / "stl-reverse-plate"))
        import truth
        from build123d import export_step

        with tempfile.TemporaryDirectory() as td:
            ref = Path(td) / "orig.step"
            export_step(truth.original(), str(ref))
            r = check("diff", TASKS / "stl-reverse-plate" / "inputs" / "adapter_plate.stl", ref, "--register",
                      "--points", 30000)
        self.assertLess(r["surface_dev_p95"], 0.1)
        self.assertLess(r["sym_diff_rel"], 0.01)


if __name__ == "__main__":
    unittest.main()

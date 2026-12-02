"""WP4: FDM printability analysis (scripts/printability.py, `critique.py printability`).

Ground truth comes from the fixture geometry (tests/fixtures/printability/make_printability_fixtures.py)
or from boxes built with trimesh at test time.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
FIX = SKILL_DIR / "tests" / "fixtures" / "printability"
CRITIQUE = SKILL_DIR / "scripts" / "critique.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))

HAVE = all(importlib.util.find_spec(m) for m in ("numpy", "trimesh", "shapely"))
BED = {"bed_mm": [180, 180, 180]}


@unittest.skipUnless(HAVE, "trimesh/shapely not installed")
class PrintabilityTests(unittest.TestCase):
    def run_one(self, path, **overrides):
        import printability
        return printability.analyse(path, printability.load_profile(None, {**BED, **overrides}))

    def kinds(self, rep, severity=None):
        return [f["type"] for f in rep["findings"] if severity is None or f["severity"] == severity]

    def test_floating_half_lap_is_blocking(self):
        rep = self.run_one(FIX / "floating_half_lap.stl")
        self.assertEqual(rep["verdict"], "block")
        self.assertIn("cantilever", self.kinds(rep, "block"))
        cant = rep["metrics"]["cantilevers"][0]
        self.assertAlmostEqual(cant["z_mm"], 3.1, delta=0.2)
        self.assertGreater(cant["overhang_mm"], 25.0)           # the lap is 30 mm long

    def test_rib_over_window_is_a_long_bridge(self):
        rep = self.run_one(FIX / "rib_over_window.stl")
        self.assertEqual(rep["verdict"], "warn")
        self.assertEqual(self.kinds(rep, "warn"), ["bridge"])
        spans = [b["span_mm"] for b in rep["metrics"]["bridges"]]
        self.assertTrue(any(abs(s - 36.0) < 1.5 for s in spans), spans)  # window width, not the 4 mm rib width
        self.assertEqual(self.kinds(rep, "block"), [])

    def test_support_free_parts_pass(self):
        for name in ("nut_trap_ok", "chamfered_ledge"):
            rep = self.run_one(FIX / f"{name}.stl")
            self.assertEqual(rep["verdict"], "pass", (name, rep["findings"]))
        nut = self.run_one(FIX / "nut_trap_ok.stl")
        self.assertTrue(nut["metrics"]["bridges"])               # the nut roof is a short bridge (< AF)
        self.assertLess(max(b["span_mm"] for b in nut["metrics"]["bridges"]), 6.0)

    def test_island_thin_wall_and_build_volume(self):
        import trimesh
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            base = trimesh.creation.box((20, 20, 5))
            base.apply_translation((0, 0, 2.5))
            floating = trimesh.creation.box((6, 6, 2))
            floating.apply_translation((0, 0, 9))
            trimesh.util.concatenate([base, floating]).export(tmp / "island.stl")
            rep = self.run_one(tmp / "island.stl")
            self.assertIn("island", self.kinds(rep, "block"))
            self.assertAlmostEqual(rep["metrics"]["islands"][0]["z_mm"], 8.1, delta=0.2)

            fin = trimesh.creation.box((30, 0.6, 10))
            fin.apply_translation((0, 0, 5))
            plinth = trimesh.creation.box((30, 10, 2))
            plinth.apply_translation((0, 0, 1))
            fin.export(tmp / "fin.stl")
            rep = self.run_one(tmp / "fin.stl")
            self.assertIn("thin-wall", self.kinds(rep, "warn"))

            long_bar = trimesh.creation.box((200, 20, 10))
            long_bar.apply_translation((0, 0, 5))
            long_bar.export(tmp / "long.stl")
            rep = self.run_one(tmp / "long.stl")
            fit = rep["metrics"]["bed_fit"]
            self.assertTrue(fit["fits"])                          # diagonal of a 180 mm bed is 254 mm
            self.assertAlmostEqual(fit["rotation_deg"] % 90, 45, delta=8)
            too_long = trimesh.creation.box((270, 10, 10))
            too_long.apply_translation((0, 0, 5))
            too_long.export(tmp / "too_long.stl")
            rep = self.run_one(tmp / "too_long.stl")
            self.assertIn("build-volume", self.kinds(rep, "block"))

    def test_cli_profile_png_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "interfaces.json").write_text(json.dumps({"fabrication": {"fdm": {
                "bed_mm": [180, 180, 180], "layer_mm": 0.2, "line_width_mm": 0.45, "max_bridge_mm": 40,
                "material": "PETG"}}}), encoding="utf-8")
            png = proj / "rib.png"
            proc = subprocess.run([sys.executable, str(CRITIQUE), "printability", str(FIX / "rib_over_window.stl"),
                                   "--profile", str(proj), "--png", str(png)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rep = json.loads(proc.stdout)
            self.assertEqual(rep["verdict"], "pass")               # 36 mm bridge allowed by this profile
            self.assertEqual(rep["profile"]["max_bridge_mm"], 40)
            self.assertGreater(rep["metrics"]["solid_mass_g"], 0)
            self.assertTrue(png.stat().st_size > 1000)
            proc = subprocess.run([sys.executable, str(CRITIQUE), "printability", str(FIX / "floating_half_lap.stl")],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()

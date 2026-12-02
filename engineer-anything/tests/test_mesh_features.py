"""WP5: feature extraction from meshes and preservation checks (scripts/mesh_features.py).

Ground truth: tests/fixtures/mesh_features/truth.json, written by the fixture generator from the same
design values used to build the STLs.
"""
import importlib.util
import json
import math
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
FIX = SKILL_DIR / "tests" / "fixtures" / "mesh_features"
TOOL = SKILL_DIR / "scripts" / "mesh_features.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
HAVE = all(importlib.util.find_spec(m) for m in ("numpy", "trimesh", "shapely"))
TRUTH = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE, "trimesh/shapely not installed")
class MeshFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import mesh_features
        cls.mf = mesh_features
        cls.ref = mesh_features.analyse(FIX / "reference.stl")

    def hole_at(self, xy, d):
        cands = [h for h in self.ref["holes"] if abs(h["diameter_mm"] - d) < 0.1]
        return min(cands, key=lambda h: math.dist(h["center_mm"], xy))

    def test_all_holes_within_0_02_mm(self):
        expected = [(c, TRUTH["A"]["d"]) for c in TRUTH["A"]["centers"]] + \
                   [(c, TRUTH["B"]["d"]) for c in TRUTH["B"]["centers"]] + \
                   [(c, TRUTH["B"]["counterbore_d"]) for c in TRUTH["B"]["centers"]] + \
                   [(TRUTH["blind"]["center"], TRUTH["blind"]["d"])]
        self.assertEqual(len(self.ref["holes"]), len(expected))
        for xy, d in expected:
            h = self.hole_at(xy, d)
            self.assertLessEqual(math.dist(h["center_mm"], xy), 0.02, (xy, h))
            self.assertLessEqual(abs(h["diameter_mm"] - d), 0.02, (d, h))

    def test_depths_through_and_blind(self):
        t = TRUTH["thickness"]
        a = self.hole_at(TRUTH["A"]["centers"][0], TRUTH["A"]["d"])
        self.assertTrue(a["through"])
        self.assertAlmostEqual(a["depth_mm"], t, places=3)
        blind = self.hole_at(TRUTH["blind"]["center"], TRUTH["blind"]["d"])
        self.assertFalse(blind["through"])
        self.assertTrue(blind["open_top"])
        self.assertAlmostEqual(blind["depth_mm"], TRUTH["blind"]["depth"], places=3)
        cb = self.hole_at(TRUTH["B"]["centers"][0], TRUTH["B"]["counterbore_d"])
        self.assertAlmostEqual(cb["depth_mm"], TRUTH["B"]["counterbore_depth"], places=3)
        self.assertIn(t, [l["z_mm"] for l in self.ref["z_levels"]])

    def test_patterns_outline(self):
        rects = {(round(p["diameter_mm"], 1), p["pitch_x_mm"], p["pitch_y_mm"]) for p in self.ref["patterns"]
                 if p["kind"] == "rectangle"}
        self.assertIn((4.5, *TRUTH["A"]["pitch"]), rects)
        self.assertIn((3.4, *TRUTH["B"]["pitch"]), rects)
        for p in self.ref["patterns"]:
            self.assertTrue(p["symmetric_about_x_axis"] and p["symmetric_about_y_axis"], p)
            self.assertAlmostEqual(p["center_mm"][0], 1.23, places=2)
            self.assertAlmostEqual(p["center_mm"][1], -0.77, places=2)
        out = self.ref["outline"]
        self.assertEqual(out["size_mm"], [120.0, 80.0])
        self.assertAlmostEqual(out["corner_radius_estimate_mm"], TRUTH["outline"]["corner_radius"], delta=0.2)

    def test_preserve_passes_for_same_holes_and_fails_for_0_2_mm_shift(self):
        ok = self.mf.preserve(FIX / "reference.stl", FIX / "candidate_same_holes.stl", ("holes", "patterns"))
        self.assertEqual(ok["verdict"], "pass", [c for c in ok["checks"] if not c["pass"]])
        bad = self.mf.preserve(FIX / "reference.stl", FIX / "candidate_shifted.stl", ("holes",))
        self.assertEqual(bad["verdict"], "fail")
        failed = [c for c in bad["checks"] if not c["pass"]]
        self.assertEqual(len(failed), 1)
        self.assertAlmostEqual(failed[0]["delta_xy_mm"], 0.2, delta=0.01)
        outline = self.mf.preserve(FIX / "reference.stl", FIX / "candidate_same_holes.stl", ("outline",))
        self.assertEqual(outline["verdict"], "fail")   # candidate is 130 x 86 mm

    def test_cli_exit_codes(self):
        proc = subprocess.run([sys.executable, str(TOOL), "preserve", "--reference", str(FIX / "reference.stl"),
                               "--candidate", str(FIX / "candidate_shifted.stl")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["verdict"], "fail")
        proc = subprocess.run([sys.executable, str(TOOL), "analyse", str(FIX / "reference.stl"), "--section", "1.0"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sec = json.loads(proc.stdout)["sections"][0]
        self.assertEqual(len(sec["openings"]), 8)   # at z=1: 4 x Ø4.5 + 4 x Ø3.4 (blind hole starts at z=2)


if __name__ == "__main__":
    unittest.main()

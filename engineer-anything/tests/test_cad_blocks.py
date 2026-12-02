"""WP3: fastener / FDM building blocks (fdm_rules.py, cad_features.py, assets/fasteners.json).

Three layers, so each runs wherever its dependencies exist:
* stdlib rules (always),
* committed STL fixtures measured with trimesh + shapely (no build123d needed),
* build123d: fixtures regenerate to the same volumes, error paths, the example plate with BOM.
"""
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
FIXTURES = SKILL_DIR / "tests" / "fixtures"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import fdm_rules  # noqa: E402

HAVE_MESH = all(importlib.util.find_spec(m) for m in ("numpy", "trimesh", "shapely"))
HAVE_B123D = importlib.util.find_spec("build123d") is not None


class FdmRuleTests(unittest.TestCase):
    def test_screw_length_with_nut_and_engagement(self):
        r = fdm_rules.screw_length("M3", 8, nut=True)
        self.assertEqual(r["length_mm"], 12)          # 8 + 2.4 + 2 x 0.5 = 11.4 -> 12
        self.assertAlmostEqual(r["required_mm"], 11.4)
        self.assertIn("nut", r["reason"])
        r = fdm_rules.screw_length("M4", 6, nut=False)
        self.assertEqual(r["length_mm"], 10)          # 6 + 1 x d = 10
        r = fdm_rules.screw_length("M3", 3, nut=False, engagement_mm=5.7)
        self.assertEqual(r["length_mm"], 10)          # insert length 5.7 -> 8.7 -> 10
        r = fdm_rules.screw_length("M5", 4, nut=False, engagement_mm=3)
        self.assertIn("WARNING", r["reason"])
        with self.assertRaises(ValueError):
            fdm_rules.screw_length("M3", 200)
        with self.assertRaises(ValueError):
            fdm_rules.screw_length("M7", 5)

    def test_wall_bridge_overhang_rules(self):
        self.assertAlmostEqual(fdm_rules.wall_thickness(4, 0.45), 1.8)
        self.assertEqual(fdm_rules.snap_wall(1.7, 0.45), (1.8, 4))
        self.assertEqual(fdm_rules.snap_wall(0.3, 0.45), (0.9, 2))
        self.assertAlmostEqual(fdm_rules.chamfer_for_overhang(3.0, 45), 3.0)
        self.assertTrue(fdm_rules.bridge_ok(9.9, 10))
        self.assertFalse(fdm_rules.bridge_ok(10.5, 10))
        self.assertTrue(fdm_rules.overhang_ok(45))
        self.assertFalse(fdm_rules.overhang_ok(50))
        self.assertEqual(fdm_rules.snap_layers(8.05, 0.2), (8.0, 40))
        prof = fdm_rules.fdm_profile({"bed_mm": [180, 180, 180], "nozzle_mm": None})
        self.assertEqual(prof["bed_mm"], [180.0, 180.0, 180.0])
        self.assertEqual(prof["nozzle_mm"], 0.4)

    def test_catalogue_complete(self):
        cat = fdm_rules.catalog()
        for size in ("M2", "M2.5", "M3", "M4", "M5", "M6"):
            spec = cat["sizes"][size]
            self.assertLess(spec["clearance"]["fine"], spec["clearance"]["medium"])
            self.assertGreater(spec["clearance"]["fine"], fdm_rules.nominal_d(size))
            for std in ("iso4762", "din7991", "iso7380", "din934", "ruthex"):
                self.assertTrue(spec[std], f"{size} {std}")
            self.assertGreater(spec["din934"]["af"], spec["clearance"]["medium"])


def _sections(mesh_path, z):
    """Shapely polygons (with holes) of a horizontal section through an STL."""
    import numpy as np
    import trimesh
    from shapely.geometry import Polygon

    mesh = trimesh.load(mesh_path, force="mesh")
    sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    loops = [Polygon(np.asarray(l)[:, :2]) for l in sec.discrete]
    loops.sort(key=lambda p: -p.area)
    outers = []
    for loop in loops:
        parent = next((o for o in outers if o.contains(loop.representative_point())), None)
        if parent is None:
            outers.append(loop)
        else:
            outers[outers.index(parent)] = Polygon(parent.exterior.coords,
                                                   [*(i.coords for i in parent.interiors), loop.exterior.coords])
    return mesh, outers


def _hole_diameters(mesh_path, z):
    _, polys = _sections(mesh_path, z)
    out = []
    for poly in polys:
        for ring in poly.interiors:
            from shapely.geometry import Polygon
            out.append(2 * math.sqrt(Polygon(ring).area / math.pi))
    return sorted(out)


@unittest.skipUnless(HAVE_MESH, "trimesh/shapely not installed")
class FixtureGeometryTests(unittest.TestCase):
    META = json.loads((FIXTURES / "cad_fixtures.json").read_text(encoding="utf-8"))

    def test_fixtures_are_valid_single_bodies(self):
        import trimesh
        for name, meta in self.META.items():
            mesh = trimesh.load(FIXTURES / f"{name}.stl", force="mesh")
            self.assertTrue(mesh.is_watertight, name)
            self.assertEqual(len(mesh.split(only_watertight=False)), 1, name)
            self.assertAlmostEqual(mesh.volume, meta["volume_mm3"], delta=meta["volume_mm3"] * 0.01, msg=name)

    def assertDiameters(self, name, z, expected, tol=0.05):
        got = _hole_diameters(FIXTURES / f"{name}.stl", z)
        self.assertEqual(len(got), len(expected), f"{name} z={z}: {got}")
        for g, e in zip(got, expected):
            self.assertAlmostEqual(g, e, delta=tol, msg=f"{name} z={z}")

    def test_measured_diameters_match_catalogue(self):
        cat = fdm_rules.catalog()["sizes"]
        self.assertDiameters("clearance_m4", 5.0, [cat["M4"]["clearance"]["medium"]])
        self.assertDiameters("countersink_m3", 2.0, [cat["M3"]["clearance"]["medium"]])
        self.assertDiameters("countersink_m3", 9.95, [cat["M3"]["din7991"]["head_d"] + 0.4 - 0.1], tol=0.15)
        self.assertDiameters("counterbore_m4", 2.0, [cat["M4"]["clearance"]["medium"]])
        self.assertDiameters("counterbore_m4", 9.0, [cat["M4"]["iso4762"]["head_d"] + 0.4])
        self.assertDiameters("heat_set_m3", 8.0, [cat["M3"]["ruthex"]["pilot_d"]])
        self.assertDiameters("nut_trap_m3_slot", 8.0, [cat["M3"]["clearance"]["medium"]])

    def test_nut_trap_slot_width_and_open_side(self):
        from shapely.geometry import Point
        _, polys = _sections(FIXTURES / "nut_trap_m3_slot.stl", 4.0)
        solid = polys[0]
        af = fdm_rules.nut_dims("M3")["af"] + 0.2
        self.assertFalse(solid.contains(Point(0, 6)))                  # inside the slot
        self.assertFalse(solid.contains(Point(af / 2 - 0.1, 6)))
        self.assertTrue(solid.contains(Point(af / 2 + 0.1, 6)))         # slot is exactly AF wide
        self.assertTrue(solid.contains(Point(0, -6)))                   # closed on the other side
        corner = af / math.sqrt(3)                                      # slot along Y: flats at x = +/-AF/2,
        self.assertFalse(solid.contains(Point(0, -corner + 0.1)))       # vertices on the Y axis
        self.assertTrue(solid.contains(Point(0, -corner - 0.1)))
        self.assertFalse(solid.contains(Point(af / 2 - 0.1, -1)))
        self.assertTrue(solid.contains(Point(af / 2 + 0.1, -1)))

    def test_rounded_union_has_inner_radius(self):
        mesh, polys = _sections(FIXTURES / "rounded_union_r2.stl", 1.5)
        self.assertEqual(len(polys), 1)
        self.assertEqual(len(polys[0].interiors), 0)


@unittest.skipUnless(HAVE_B123D, "build123d not installed")
class Build123dBlockTests(unittest.TestCase):
    def setUp(self):
        import cad_features
        self.cf = cad_features
        self.cf.BOM.clear()

    def test_fixtures_regenerate_identically(self):
        sys.path.insert(0, str(FIXTURES))
        import make_cad_fixtures
        with tempfile.TemporaryDirectory() as tmp:
            meta = make_cad_fixtures.main(tmp)
        committed = json.loads((FIXTURES / "cad_fixtures.json").read_text(encoding="utf-8"))
        for name, m in committed.items():
            self.assertAlmostEqual(meta[name]["volume_mm3"], m["volume_mm3"], delta=m["volume_mm3"] * 0.002, msg=name)

    def test_rounded_union_reports_non_touching_shapes(self):
        from build123d import Pos, Rectangle
        a, b = Rectangle(20, 10), Pos(15, 0) * Rectangle(20, 4)
        with self.assertRaisesRegex(ValueError, "shape 2"):
            self.cf.rounded_union([a, b, Pos(60, 0) * Rectangle(3, 3)], 2)
        with self.assertRaisesRegex(ValueError, "bridge"):
            self.cf.rounded_union([a, b, Pos(0, 8.5) * Rectangle(20, 4)], 2)
        joined = self.cf.rounded_union([a, b], 2)
        self.assertGreater(joined.area, a.area)

    def test_errors_for_unprintable_or_impossible_features(self):
        with self.assertRaisesRegex(ValueError, "bridge"):
            self.cf.nut_trap("M6", 0, 0, 0, slot_dir="+x", max_bridge_mm=8)
        with self.assertRaisesRegex(ValueError, "countersink"):
            self.cf.countersink("M6", 0, 0, 2, 2)
        with self.assertRaisesRegex(ValueError, "counterbore"):
            self.cf.counterbore("M5", 0, 0, 4, 4)
        with self.assertRaises(ValueError):
            self.cf.nut_trap("M3", 0, 0, 0, slot_dir="+q")

    def test_example_plate_with_bom(self):
        script = SKILL_DIR / "assets" / "examples" / "plate_nut_traps.py"
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(script), tmp], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rep = json.loads(proc.stdout)
            self.assertTrue(rep["valid"])
            self.assertEqual(rep["solids"], 1)
            bom = json.loads((Path(tmp) / "bom-fasteners.json").read_text(encoding="utf-8"))
            items = {i["item"]: i for i in bom["items"]}
            t, roof = rep["thickness_mm"], rep["roof_over_nut_mm"]
            csk = fdm_rules.screw_length("M3", t + 3.0, nut=True)["length_mm"]      # plate + 3 mm base
            cap = fdm_rules.screw_length("M3", 3.0 + roof, nut=True)["length_mm"]   # 3 mm mating part + roof
            self.assertEqual(items[f"DIN 7991 M3x{csk}"]["qty"], 4)
            self.assertEqual(items[f"ISO 4762 M3x{cap}"]["qty"], 4)
            self.assertEqual(items["DIN 934 M3"]["qty"], 8)
            self.assertEqual(bom["open_lengths"], 0)
            self.assertTrue((Path(tmp) / "plate.step").stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()

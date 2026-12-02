"""WP2: general linear FEM (scripts/fea.py) - analytic checks, selectors, load cases, variants.

Fixtures are generated at test time with gmsh's OpenCASCADE kernel (a beam, a plate with holes), so every
assertion compares against geometry or theory rather than a recorded output.
"""
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))

HAVE_NUMPY = all(importlib.util.find_spec(m) for m in ("numpy", "scipy"))
HAVE_GMSH = HAVE_NUMPY and importlib.util.find_spec("gmsh") is not None
HAVE_TRIMESH = HAVE_NUMPY and importlib.util.find_spec("trimesh") is not None

if HAVE_NUMPY:
    import numpy as np
    import fea


def _occ(path, build):
    """Run ``build(gmsh.model.occ)`` and export a STEP file (in a subprocess: gmsh is not re-entrant)."""
    code = (
        "import gmsh, sys\n"
        "gmsh.initialize(['gmsh', '-noenv'], readConfigFiles=False)\n"
        "gmsh.option.setNumber('General.Terminal', 0)\n"
        "o = gmsh.model.occ\n" + build + "\n"
        "o.synchronize(); gmsh.write(sys.argv[1]); gmsh.finalize()\n"
    )
    subprocess.run([sys.executable, "-c", code, str(path)], check=True, capture_output=True)
    return path


PLATE = (
    "b = o.addBox(-60, -40, 0, 120, 80, 4)\n"
    "holes = [(-50, -30), (50, -30), (-50, 30), (50, 30), (-20, 0), (20, 0)]\n"
    "o.cut([(3, b)], [(3, o.addCylinder(x, y, -1, 0, 0, 6, 2.2)) for x, y in holes])\n"
)
PLATE_CORNERS = [[-50, -30], [50, -30], [-50, 30], [50, 30]]
PLATE_LOAD = {"type": "cylinder_wall", "centers": [[-20, 0], [20, 0]], "r": 2.2, "tol": 0.05}


def plate_spec():
    return {
        "material": "PETG",
        "supports": [{"name": "corner screws", "fix": "xyz", "selector": {
            "type": "annulus", "centers": PLATE_CORNERS, "r_in": 0, "r_out": 5, "z": "min", "tol": 0.01}}],
        "load_cases": [
            {"name": "push", "loads": [{"selector": PLATE_LOAD, "force_n": [0, 0, -50]}]},
            {"name": "shear", "loads": [{"selector": PLATE_LOAD, "force_n": [30, 0, 0]}]},
            {"name": "twist", "loads": [{"selector": PLATE_LOAD, "moment_nm": [0, 0, 1.0]}]},
        ],
        "criteria": {"min_safety_factor": 2.0},
    }


@unittest.skipUnless(HAVE_NUMPY, "numpy/scipy not installed")
class SelectorAndMaterialTests(unittest.TestCase):
    def setUp(self):
        g = np.linspace(-10, 10, 21)
        X, Y, Z = np.meshgrid(g, g, np.linspace(0, 4, 5), indexing="ij")
        self.c = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])

    def test_selectors(self):
        c = self.c
        self.assertEqual(fea.select_nodes(c, {"type": "face_z", "value": "min", "tol": 1e-6}).sum(), 21 * 21)
        self.assertEqual(fea.select_nodes(c, {"type": "face_x", "value": 10, "tol": 1e-6}).sum(), 21 * 5)
        ann = fea.select_nodes(c, {"type": "annulus", "center": [0, 0], "r_in": 0, "r_out": 1.01, "z": "max", "tol": 1e-6})
        self.assertEqual(ann.sum(), 5)  # centre + 4 neighbours on the top plane
        box = fea.select_nodes(c, {"type": "box", "min": [-1, -1, 0], "max": [1, 1, 0]})
        self.assertEqual(box.sum(), 9)
        near = fea.select_nodes(c, {"type": "nodes_near_point", "point": [0, 0, 0], "count": 3})
        self.assertEqual(near.sum(), 3)
        wall = fea.select_nodes(c, {"type": "cylinder_wall", "centers": [[0, 0], [5, 5]], "r": 1.0, "tol": 1e-6})
        self.assertEqual(wall.sum(), 2 * 4 * 5)
        union = fea.select_nodes(c, [{"type": "face_z", "value": "min", "tol": 1e-6},
                                     {"type": "face_z", "value": "max", "tol": 1e-6}])
        self.assertEqual(union.sum(), 2 * 21 * 21)
        excl = fea.select_nodes(c, {"type": "face_z", "value": "min", "tol": 1e-6,
                                    "exclude": {"type": "face_x", "value": "min", "tol": 1e-6}})
        self.assertEqual(excl.sum(), 21 * 20)
        with self.assertRaises(fea.FeaError):
            fea.select_nodes(c, {"type": "sphere"})

    def test_material_presets(self):
        mats = fea.load_materials()
        for name in ("PLA", "PETG", "ASA", "ABS", "PA-CF", "Al-6061-T6", "Steel-S235"):
            self.assertIn(name, mats)
            m = fea.resolve_material(name)
            for key in ("E_mpa", "nu", "strength_mpa", "layer_strength_factor", "density_g_cm3", "source"):
                self.assertIsNotNone(m[key], f"{name}.{key}")
            self.assertLessEqual(m["layer_strength_mpa"], m["strength_mpa"])
            if mats[name]["process"] == "fdm":
                self.assertLess(m["layer_strength_factor"], 1.0)
                self.assertIsNotNone(m["glass_transition_c"])
        self.assertEqual(fea.resolve_material("petg", {"E_mpa": 2100})["E_mpa"], 2100)
        with self.assertRaises(fea.FeaError):
            fea.resolve_material("unobtainium")


@unittest.skipUnless(HAVE_GMSH, "gmsh Python API not installed")
class FemSolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="ea-fea-test-")
        root = Path(cls.tmp.name)
        cls.beam = _occ(root / "beam.step", "o.addBox(0, 0, 0, 200, 10, 10)")
        cls.plate = _occ(root / "plate.step", PLATE)
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cantilever_spec(self):
        return {
            "material": {"name": "steel", "E_mpa": 200000, "nu": 0.3, "strength_mpa": 250, "density_g_cm3": 7.85},
            "supports": [{"name": "wall", "fix": "xyz", "selector": {"type": "face_x", "value": "min", "tol": 1e-3}}],
            "load_cases": [{"name": "tip", "loads": [{"selector": {"type": "face_x", "value": "max", "tol": 1e-3},
                                                      "force_n": [0, 0, -100]}]}],
            "criteria": {"min_safety_factor": 1.0},
        }

    def test_cantilever_matches_euler_bernoulli(self):
        spec = self.cantilever_spec()
        rep = fea.analyse(self.beam, spec, fea.resolve_material(spec["material"]), mesh_size=4.0, order=2)
        case = rep["load_cases"][0]
        eb = 100 * 200 ** 3 / (3 * 200000 * (10 ** 4 / 12))
        err = abs(case["mean_displacement_load_nodes_mm"] / eb - 1.0)
        self.assertLess(err, 0.05, f"Tet10 tip deflection {case['mean_displacement_load_nodes_mm']} vs EB {eb:.4f}")
        self.assertLess(case["equilibrium_rel_error"], 1e-6)
        self.assertAlmostEqual(case["reaction_force_n"][2], 100.0, places=4)
        # Root bending stress M*c/I = 100*200*5/833.3 = 120 MPa; the p99.5 percentile stays below the peak
        self.assertLess(case["von_mises_p99_5_mpa"], 125.0)
        self.assertGreater(case["von_mises_p99_5_mpa"], 80.0)
        self.assertAlmostEqual(rep["mass_g"], 200 * 10 * 10 / 1000 * 7.85, delta=0.2)

    def test_plate_three_load_cases_fast(self):
        spec = plate_spec()
        t0 = time.perf_counter()
        rep = fea.analyse(self.plate, spec, fea.resolve_material("PETG"), mesh_size=2.0, order=1)
        wall = time.perf_counter() - t0
        tets = rep["mesh"]["tetrahedra"]
        self.assertGreater(tets, 25_000)
        self.assertLess(tets, 70_000)
        self.assertLess(wall, 30.0, f"{tets} tets, 3 load cases took {wall:.1f} s")
        names = [c["name"] for c in rep["load_cases"]]
        self.assertEqual(names, ["push", "shear", "twist"])
        for case in rep["load_cases"]:
            self.assertLess(case["equilibrium_rel_error"], 1e-6, case["name"])
            for key in ("max_displacement_load_nodes_mm", "von_mises_p99_5_mpa", "layer_tension_p99_5_mpa",
                        "safety_factor", "safety_factor_layer"):
                self.assertIn(key, case)
        push, shear, twist = rep["load_cases"]
        self.assertAlmostEqual(push["reaction_force_n"][2], 50.0, places=3)
        self.assertAlmostEqual(shear["reaction_force_n"][0], -30.0, places=3)
        self.assertLess(max(abs(x) for x in twist["applied_force_n"]), 1e-9)  # pure moment: no net force
        self.assertGreater(push["max_displacement_load_nodes_mm"], 10 * shear["max_displacement_load_nodes_mm"])
        self.assertEqual(rep["supports"][0]["nodes"] > 0, True)

    def test_compare_variants_and_cli(self):
        thick = _occ(self.root / "plate6.step", PLATE.replace("120, 80, 4", "120, 80, 6"))
        loads = self.root / "plate.json"
        loads.write_text(json.dumps(plate_spec()), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(SCRIPTS / "fea.py"), "--compare", str(self.plate), str(thick),
                               "--loads", str(loads), "--mesh-size-mm", "5", "--order", "1"],
                              capture_output=True, text=True)
        self.assertIn(proc.returncode, (0, 2), proc.stderr)
        out = json.loads(proc.stdout)
        thin, fat = out["table"]
        self.assertAlmostEqual(fat["mass_vs_first_pct"], 50.0, delta=1.0)
        self.assertLess(fat["push: u_max_mm"], thin["push: u_max_mm"])
        self.assertIn("assumptions", out)

    def test_insufficient_supports_and_empty_selector(self):
        spec = self.cantilever_spec()
        spec["supports"][0]["fix"] = "z"  # rigid-body motion in x/y is free
        with self.assertRaises(fea.FeaError):
            fea.analyse(self.beam, spec, fea.resolve_material(spec["material"]), mesh_size=8.0, order=1)
        spec = self.cantilever_spec()
        spec["load_cases"][0]["loads"][0]["selector"] = {"type": "face_x", "value": 999, "tol": 0.01}
        with self.assertRaisesRegex(fea.FeaError, "selector matches no nodes"):
            fea.analyse(self.beam, spec, fea.resolve_material(spec["material"]), mesh_size=8.0, order=1)

    def test_tet10_msh2_parser(self):
        msh = self.root / "beam.msh"
        code = ("import gmsh, sys\ngmsh.initialize(['gmsh', '-noenv'], readConfigFiles=False)\n"
                "gmsh.option.setNumber('General.Terminal', 0)\ngmsh.option.setNumber('Mesh.MshFileVersion', 2.2)\n"
                "gmsh.option.setNumber('Mesh.MeshSizeMax', 8)\ngmsh.merge(sys.argv[1])\n"
                "gmsh.model.mesh.generate(3)\ngmsh.model.mesh.setOrder(2)\ngmsh.write(sys.argv[2])\ngmsh.finalize()\n")
        subprocess.run([sys.executable, "-c", code, str(self.beam), str(msh)], check=True, capture_output=True)
        coords, tets = fea.parse_msh2(msh)
        self.assertEqual(tets.shape[1], 10)
        mid = coords[tets[:, 4]]
        self.assertTrue(np.allclose(mid, 0.5 * (coords[tets[:, 0]] + coords[tets[:, 1]]), atol=1e-6))

    def test_fea_check_wrapper_keeps_legacy_contract(self):
        proc = subprocess.run([sys.executable, str(SCRIPTS / "fea_check.py"), str(self.beam), "--load-n", "100",
                               "--modulus-gpa", "200", "--yield-mpa", "250", "--min-sf", "1.5",
                               "--mesh-size-mm", "6"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        for key in ("nodes", "tetrahedra", "mesh_volume_mm3", "max_displacement_mm", "mean_tip_z_deflection_mm",
                    "max_von_mises_mpa", "p99_von_mises_mpa", "reaction_z_n", "equilibrium_rel_error"):
            self.assertIn(key, out["result"])
        self.assertAlmostEqual(out["result"]["reaction_z_n"], 100.0, places=3)
        self.assertAlmostEqual(out["result"]["mesh_volume_mm3"], 20000.0, delta=1.0)

    @unittest.skipUnless(HAVE_TRIMESH, "trimesh not installed")
    def test_stl_input_and_open_mesh_error(self):
        import trimesh
        box = trimesh.creation.box(extents=(40, 10, 6))
        closed = self.root / "box.stl"
        box.export(closed)
        coords, tets, info = fea.mesh_model(closed, 3.0, timeout_s=120, order=1)
        vol = fea.element_B(coords, tets)[1].sum()
        self.assertAlmostEqual(vol, 40 * 10 * 6, delta=2.0)
        broken = trimesh.Trimesh(box.vertices, box.faces[:-4], process=False)
        open_stl = self.root / "open.stl"
        broken.export(open_stl)
        with self.assertRaisesRegex(fea.FeaError, "volume model"):
            fea.mesh_model(open_stl, 3.0, timeout_s=60, order=1)


if __name__ == "__main__":
    unittest.main()

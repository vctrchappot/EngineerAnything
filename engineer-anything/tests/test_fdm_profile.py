"""WP7: FDM machine/material profile in the project (init, validate build-volume gate, registry)."""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
ENG = SKILL_DIR / "scripts" / "engineer.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import fdm_rules  # noqa: E402


def box_stl(path, x, y, z):
    v = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7),
         (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    data = bytearray(80) + struct.pack("<I", len(f))
    for t in f:
        data += struct.pack("<12fH", 0, 0, 0, *v[t[0]], *v[t[1]], *v[t[2]], 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))


def eng(*args):
    return subprocess.run([sys.executable, str(ENG), *map(str, args)], capture_output=True, text=True)


class FdmProfileTests(unittest.TestCase):
    def test_init_writes_profile_and_marks_defaults_unconfirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = eng("init", Path(tmp) / "a", "--disciplines", "mechanical-cad,additive-manufacturing")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            iface = json.loads((Path(tmp) / "a" / "interfaces.json").read_text(encoding="utf-8"))
            fdm = iface["fabrication"]["fdm"]
            self.assertEqual(fdm["bed_mm"], [220.0, 220.0, 220.0])
            self.assertFalse(fdm["confirmed"])
            self.assertIn("ask the user", fdm["note"])
            product = json.loads((Path(tmp) / "a" / "requirements" / "product.json").read_text(encoding="utf-8"))
            self.assertEqual(product["processes"], ["fdm"])

            proc = eng("init", Path(tmp) / "b", "--domain", "mechanical", "--bed", "180", "180", "180",
                       "--layer", "0.16", "--material", "ASA")
            fdm = json.loads(proc.stdout)["fdm"]
            self.assertTrue(fdm["confirmed"])
            self.assertEqual((fdm["bed_mm"], fdm["layer_mm"], fdm["material"]), ([180.0] * 3, 0.16, "ASA"))
            self.assertNotEqual(eng("init", Path(tmp) / "c", "--domain", "mechanical", "--layer", "0.8").returncode, 0)

            proc = eng("init", Path(tmp) / "d", "--domain", "software")
            self.assertNotIn("fdm", json.loads(proc.stdout))

    def test_validate_fails_gate_for_oversized_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "p"
            self.assertEqual(eng("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing",
                                 "--bed", "180", "180", "180").returncode, 0)
            box_stl(proj / "exports" / "ok.stl", 170, 20, 5)
            box_stl(proj / "exports" / "diagonal.stl", 200, 20, 5)    # fits only rotated ~45 deg
            proc = eng("validate", proj)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["fdm"]["status"], "pass")
            diag = next(r for r in res["fdm"]["parts"] if r["part"].endswith("diagonal.stl"))
            self.assertAlmostEqual(diag["rotation_deg"] % 90, 45, delta=10)

            box_stl(proj / "exports" / "too_long.stl", 260, 20, 5)
            proc = eng("validate", proj)
            self.assertEqual(proc.returncode, 2)
            res = json.loads(proc.stdout)
            self.assertEqual(res["gate_failures"][0]["gate"], "fdm")
            self.assertIn("too_long.stl", res["gate_failures"][0]["reason"])
            self.assertIn("gate failed", proc.stderr)

    def test_stdlib_fit_and_registry_ids(self):
        self.assertTrue(fdm_rules.fit_in_bed([(0, 0, 0), (200, 0, 0), (200, 20, 0), (0, 20, 10)], (180, 180, 180))["fits"])
        self.assertFalse(fdm_rules.fit_in_bed([(0, 0, 0), (100, 0, 0), (0, 100, 200)], (180, 180, 180))["fits_z"])
        with self.assertRaises(ValueError):
            fdm_rules.validate_fdm_profile({"bed_mm": [180, 180]})
        reg = {t["id"]: t for t in json.loads((SKILL_DIR / "assets" / "tools.json").read_text(encoding="utf-8"))["tools"]}
        expected = {"prusaslicer": "Prusa3D.PrusaSlicer", "orcaslicer": "SoftFever.OrcaSlicer",
                    "blender": "BlenderFoundation.Blender", "kicad": "KiCad.KiCad", "gmsh": "gmsh.gmsh"}
        for tool, winget_id in expected.items():
            self.assertIn(winget_id, reg[tool]["package_managers"]["winget"], tool)
        for tool in ("prusaslicer", "orcaslicer", "blender", "kicad"):
            self.assertIn("scoop install extras/", reg[tool]["package_managers"]["scoop"])


if __name__ == "__main__":
    unittest.main()

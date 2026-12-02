"""WP9: print-ready package (engineer.py package / scripts/package.py), stdlib only."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_DIR / "scripts"
ENGINEER = SCRIPTS / "engineer.py"
sys.path.insert(0, str(SCRIPTS))

import package  # noqa: E402


def box(x0, y0, z0, x1, y1, z1):
    """Closed, outward-oriented axis-aligned box as triangles."""
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    tris = []
    for a, b, c, d in quads:
        tris += [(v[a], v[b], v[c]), (v[a], v[c], v[d])]
    return tris


BOM_A = {"schema": "engineer-anything/fastener-bom@1", "items": [
    {"kind": "screw", "standard": "DIN 7991", "size": "M3", "length_mm": 16, "qty": 4, "notes": ["countersunk"]},
    {"kind": "nut", "standard": "DIN 934", "size": "M3", "length_mm": None, "qty": 4, "notes": []}]}
BOM_B = {"schema": "engineer-anything/fastener-bom@1", "items": [
    {"kind": "screw", "standard": "ISO 4762", "size": "M3", "length_mm": 12, "qty": 2, "notes": ["split joint"]},
    {"kind": "nut", "standard": "DIN 934", "size": "M3", "length_mm": None, "qty": 2, "notes": []}]}


def project(tmp, oversize=False):
    root = Path(tmp) / "mount"
    subprocess.run([sys.executable, str(ENGINEER), "init", str(root), "--disciplines",
                    "mechanical-cad,additive-manufacturing", "--bed", "180", "180", "180", "--material", "PETG"],
                   check=True, capture_output=True)
    exports = root / "exports"
    package.write_stl(exports / "base.stl", box(0, 0, 0, 120, 80, 6))
    # mushroom exported stem-down: 4x4 mm contact only -> must be flipped onto its 40x40 cap
    package.write_stl(exports / "knob.stl", box(18, 18, 0, 22, 22, 10) + box(0, 0, 10, 40, 40, 14))
    if oversize:
        package.write_stl(exports / "frame.stl", box(0, 0, 0, 240, 170, 10))
    (exports / "bom-fasteners.json").write_text(json.dumps(BOM_A), encoding="utf-8")
    (root / "split").mkdir()
    (root / "split" / "bom-fasteners.json").write_text(json.dumps(BOM_B), encoding="utf-8")
    (root / "split" / "split-report.json").write_text(json.dumps({
        "joint": "tab", "pieces": [{"stl": "split/base_a.stl"}, {"stl": "split/base_b.stl"}],
        "hardware": [{"kind": "screw", "standard": "ISO 4762", "size": "M3", "length_mm": 12}],
        "assumptions": ["Cross screw torque by hand only"]}), encoding="utf-8")
    (root / "cad").mkdir()
    (root / "cad" / "mount.py").write_text("# parametric source\n", encoding="utf-8")
    return root


def run_package(root, *args):
    proc = subprocess.run([sys.executable, str(ENGINEER), "package", str(root), *args], capture_output=True,
                          text=True, encoding="utf-8")
    return proc.returncode, (json.loads(proc.stdout) if proc.stdout.strip() else None), proc.stderr


class PackageTests(unittest.TestCase):
    def test_one_command_package_with_screw_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp)
            code, rep, err = run_package(root, "--lang", "en")
            self.assertEqual(code, 0, err)
            self.assertTrue(rep["pass"], rep["gate_failures"])
            out = Path(rep["package"])
            self.assertEqual(out, root.resolve() / "deliverables" / "mount-v0.1.0")
            stls = sorted(p.name for p in (out / "1_print_STL").iterdir())
            self.assertEqual(stls, ["01_base.stl", "02_knob.stl"])
            knob = next(p for p in rep["parts"] if p["source"] == "exports/knob.stl")
            self.assertEqual(knob["rotation"], "x180")                      # flipped onto the flat cap
            self.assertAlmostEqual(knob["bed_contact_mm2"], 1600.0, delta=0.5)
            flipped = package.mesh_stats(package.read_triangles(out / knob["file"]))
            self.assertAlmostEqual(flipped["min"][2], 0.0, places=4)
            base = next(p for p in rep["parts"] if p["source"] == "exports/base.stl")
            self.assertEqual(base["rotation"], "as-exported")
            self.assertAlmostEqual(base["solid_g"], 120 * 80 * 6 / 1000 * 1.27, delta=0.2)
            self.assertLess(base["estimated_g"], base["solid_g"])
            self.assertTrue((out / "3_source" / "cad" / "mount.py").is_file())
            self.assertIn("bed_shape = 0x0,180x0,180x180,0x180", (out / "print-settings.ini").read_text())

            fasteners = {(f["standard"], f["length_mm"]): f["qty"] for f in rep["fasteners"]}
            self.assertEqual(fasteners, {("DIN 7991", 16): 4, ("ISO 4762", 12): 2, ("DIN 934", None): 6})
            readme = (out / "README.md").read_text(encoding="utf-8")
            self.assertIn("| 4 | Screw | DIN 7991 | M3 × 16 |", readme)
            self.assertIn("| 6 | Nut | DIN 934 | M3 |", readme)
            self.assertIn("Join base_a and base_b at the split (tab joint)", readme)
            self.assertIn("Cross screw torque by hand only", readme)
            self.assertIn("240 °C", readme)
            manifest = json.loads((out / "package.json").read_text(encoding="utf-8"))
            self.assertIn("README.md", manifest["sha256"])

            code, rep_de, err = run_package(root, "--lang", "de")
            self.assertEqual(code, 0, err)
            readme_de = (out / "README.md").read_text(encoding="utf-8")
            self.assertIn("| 4 | Schraube | DIN 7991 | M3 × 16 |", readme_de)
            self.assertIn("Montagereihenfolge", readme_de)

    def test_gates_oversize_part_and_missing_slicer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp, oversize=True)
            code, rep, err = run_package(root)
            self.assertEqual(code, 2)
            self.assertIn("build-volume", {f["gate"] for f in rep["gate_failures"]})
            res = package.build_package(root, Path(tmp) / "pkg", parts=["exports/base.stl"], slice_parts=True,
                                        slicer=None)
            self.assertFalse(res["pass"])
            self.assertEqual([f["gate"] for f in res["gate_failures"]], ["slice"])
            self.assertIn("PrusaSlicer", res["gate_failures"][0]["reason"])

    def test_validate_gate_checks_packaged_parts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp)
            code, rep, _ = run_package(root, "--lang", "en")
            self.assertEqual(code, 0)
            proc = subprocess.run([sys.executable, str(ENGINEER), "validate", str(root)], capture_output=True,
                                  text=True)
            fdm = json.loads(proc.stdout)["fdm"]
            packaged = [p for p in fdm["parts"] if "1_print_STL" in p["part"]]
            self.assertEqual(len(packaged), 2)
            self.assertTrue(all(p["fits"] for p in packaged))

    def test_slice_and_gcode_audit_when_prusaslicer_is_installed(self):
        import engineer
        slicer = engineer.find_slicer()
        if not slicer or "orca" in Path(slicer).name.lower():
            self.skipTest("PrusaSlicer not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp)
            code, rep, err = run_package(root, "--slice", "--part", "exports/base.stl")
            self.assertEqual(code, 0, err)
            files = rep["slicing"]["files"]
            self.assertEqual(len(files), 1)
            self.assertTrue(files[0]["audit"]["pass"])


if __name__ == "__main__":
    unittest.main()

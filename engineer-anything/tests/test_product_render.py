"""Product renderings: scene schema (stdlib), fastener placements (build123d), Blender checks/renders (bpy).

Three layers, each skipped when its dependency is missing:
* stdlib: render_scene.py loads/validates scenes, fastener dimensions come from assets/fasteners.json;
* build123d: cad_features records placements on the hole axes, the demo regenerates identically;
* bpy (render venv, ``engineer.py setup --profile render``): the demo scene loads in Blender, every fastener
  sits on its hole axis, no shot is cropped, faults are detected, a tiny render and the final-gate work.
"""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_DIR / "scripts"
DEMO = SKILL_DIR / "assets" / "examples" / "render-demo"
sys.path.insert(0, str(SCRIPTS))
import cad_env  # noqa: E402
import engineer  # noqa: E402
import render_scene as rs  # noqa: E402

HAVE_B123D = importlib.util.find_spec("build123d") is not None
RENDER_PYTHON = cad_env.resolve_render_python()["python"]
STUDIO = SCRIPTS / "blender_studio.py"


def _write_scene(tmp, mutate):
    """Copy the demo scene into ``tmp`` with absolute file paths, apply ``mutate(dict)``, return the path."""
    raw = json.loads((DEMO / "scene.json").read_text(encoding="utf-8"))
    for p in raw["parts"]:
        p["file"] = str(DEMO / p["file"])
    raw["fasteners"]["bom"] = str(DEMO / raw["fasteners"]["bom"])
    mutate(raw)
    path = Path(tmp) / "scene.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


class SceneSchemaTests(unittest.TestCase):
    def test_demo_scene_loads_with_all_presets_and_counts(self):
        scene = rs.load_scene(DEMO / "scene.json")
        self.assertEqual([s["preset"] for s in scene["shots"]], list(rs.DEFAULT_SHOTS))
        self.assertEqual(len(scene["parts"]), 3)
        self.assertEqual(len(scene["fasteners"]), 8)
        counts = rs.count_check(scene)
        self.assertTrue(counts["match"], counts)
        self.assertEqual(counts["totals"], {"screw": {"bom_qty": 4, "placed": 4}, "nut": {"bom_qty": 4, "placed": 4}})
        self.assertEqual([p["id"] for p in scene["parts"] if p["cover"]], ["lid"])
        self.assertEqual([h["id"] for h in scene["helpers"] if h["estimated"]], ["battery"])

    def test_group_colours_distinct_and_not_fastener_metals(self):
        scene = rs.load_scene(DEMO / "scene.json")
        cols = list(scene["groups"].values())
        for i, a in enumerate(cols):
            for b in cols[i + 1:]:
                self.assertGreater(rs.delta_e(a, b), 20)
        self.assertGreater(rs.delta_e(rs.MATERIALS["steel"]["rgb"], rs.MATERIALS["brass"]["rgb"]), 20)

    def test_look_defaults_match_tested_start_values(self):
        L = rs.LOOK
        self.assertEqual((L["view_transform"], L["exposure"]), ("Standard", -0.4))
        self.assertEqual((L["world_color"], L["world_strength"]), ((0.82, 0.83, 0.86), 0.6))
        self.assertEqual([s[1] for s in L["suns"]], [2.6, 0.9, 0.7])
        self.assertEqual([s[2] for s in L["suns"]], [18.0, 40.0, 25.0])
        self.assertEqual(rs.QUALITY, {"draft": {"width": 700, "samples": 12}, "final": {"width": 2200, "samples": 128}})
        self.assertTrue(all(85 <= s["lens"] <= 110 for s in rs.SHOT_PRESETS.values()))
        self.assertTrue(0.42 <= rs.MATERIALS["plastic"]["roughness"] <= 0.45)
        self.assertEqual((rs.MATERIALS["steel"]["roughness"], rs.MATERIALS["brass"]["roughness"]), (0.28, 0.32))
        self.assertFalse(rs.SHOT_PRESETS["exploded"]["floor"])

    def test_fastener_geometry_from_catalogue(self):
        g = rs.fastener_geometry("screw", "DIN 7991", "M3", 16)
        self.assertAlmostEqual(g["head_h"], (6.0 - 3.0) / 2.0)    # 90 deg cone
        self.assertEqual((g["head_d"], g["key_af"], g["length_mm"]), (6.0, 2.0, 16.0))
        n = rs.fastener_geometry("nut", "DIN 934", "M4")
        self.assertEqual((n["af"], n["h"]), (7.0, 3.2))
        with self.assertRaises(ValueError):
            rs.fastener_geometry("nut", "ISO 4762", "M3")
        with self.assertRaises(ValueError):
            rs.fastener_geometry("screw", "ISO 4762", "M7")

    def test_positions_are_never_guessed_and_errors_are_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            def bad(raw):
                raw["fasteners"]["items"] = [{"kind": "screw", "standard": "ISO 4762", "size": "M3"}]
                raw["shots"].append({"preset": "glamour"})
            with self.assertRaises(ValueError) as ctx:
                rs.load_scene(_write_scene(tmp, bad))
            msg = str(ctx.exception)
            self.assertIn("never guessed", msg)
            self.assertIn("glamour", msg)

    def test_explicit_items_count_and_unplaced_bom_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            def extra(raw):
                raw["fasteners"]["items"] = [{"kind": "nut", "standard": "DIN 934", "size": "M3",
                                              "positions": [[0, 0, 40]], "count_in_bom": False}]
            counts = rs.count_check(rs.load_scene(_write_scene(tmp, extra)))
            self.assertFalse(counts["match"])
            row = next(r for r in counts["rows"] if r["item"].startswith("nut|DIN 934|M3"))
            self.assertEqual((row["bom_qty"], row["placed"]), (2, 3))

    def test_look_overrides_are_whitelisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            scene = rs.load_scene(_write_scene(tmp, lambda r: r.update(look={"exposure": -0.8, "sun_scale": 0.5})))
            self.assertEqual(scene["look"]["exposure"], -0.8)
            self.assertEqual(scene["look"]["suns"][0][1], 1.3)
            with self.assertRaises(ValueError):
                rs.load_scene(_write_scene(tmp, lambda r: r.update(look={"view_transform": "AgX"})))

    def test_auto_explode_stacks_by_height(self):
        out = rs.auto_explode({"top": ([0, 0, 20], [10, 10, 24]), "bottom": ([0, 0, 0], [10, 10, 20])})
        self.assertEqual(out["bottom"], (0.0, 0.0, 0.0))
        self.assertGreater(out["top"][2], 10.0)


class RenderEnvTests(unittest.TestCase):
    def test_render_venv_resolution_order(self):
        res = cad_env.resolve_render_python(environ={"EA_RENDER_PYTHON": "/x/py"}, platform="linux",
                                            home="/home/ada", exists=lambda p: True, probe=lambda p, m: True)
        self.assertEqual((res["source"], res["python"]), ("env:EA_RENDER_PYTHON", "/x/py"))
        res = cad_env.resolve_render_python(environ={}, platform="win32", home=r"C:\Users\ada",
                                            exists=lambda p: True, probe=lambda p, m: "render-venv" in p)
        self.assertEqual(res["source"], "render-venv")
        self.assertTrue(res["python"].endswith(r"render-venv\Scripts\python.exe"))
        res = cad_env.resolve_render_python(environ={}, exists=lambda p: False, probe=lambda p, m: False)
        self.assertIsNone(res["python"])

    def test_setup_render_profile_dry_run(self):
        # uv and a host Python 3.11 are mocked: the plan must not depend on what this machine has installed
        target = SKILL_DIR / "nonexistent-render-venv-for-test"
        with mock.patch.object(engineer.shutil, "which", lambda name: "/opt/uv" if name == "uv" else None):
            out = engineer.setup_env("render", venv=str(target))
        self.assertEqual((out["python_version_target"], out["packages"]), ("3.11", ["bpy==4.5.*"]))
        self.assertEqual((out["backend"], out["env_var"]), ("uv", "EA_RENDER_PYTHON"))
        self.assertIn("3.11", out["steps"][0])
        self.assertFalse(out["applied"])
        self.assertFalse(target.exists())

    def test_setup_render_profile_without_uv_or_python_311_says_what_to_install(self):
        with mock.patch.object(engineer, "_base_python_command", lambda version: None):
            with self.assertRaisesRegex(ValueError, r"uv.*3\.11"):
                engineer.setup_env("render", venv=str(SKILL_DIR / "nonexistent-render-venv-for-test"), use_uv=False)


@unittest.skipUnless(HAVE_B123D, "build123d not installed (engineer.py setup --profile cad)")
class PlacementTests(unittest.TestCase):
    def test_demo_regenerates_same_placements(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(DEMO / "build_demo.py"), tmp], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            new = json.loads((Path(tmp) / "bom-fasteners.json").read_text(encoding="utf-8"))
            old = json.loads((DEMO / "bom-fasteners.json").read_text(encoding="utf-8"))
            self.assertEqual(new["placements"], old["placements"])
            self.assertEqual(new["items"], old["items"])

    def test_blocks_record_positions_with_part_offset(self):
        import cad_features as cf
        cf.BOM.clear()
        with cf.BOM.part("lid", offset=(0, 0, 30)):
            cf.counterbore("M3", 5, 6, 4, 4, clamp_mm=10)
            cf.countersink("M3", -5, 6, 0, 4, axis="+z", clamp_mm=8, nut=False)
        cf.nut_trap("M4", 1, 2, 3, slot_dir="+y", record=False)
        pl = cf.BOM.placements
        self.assertEqual(pl[0]["position"], [5.0, 6.0, 30 + 4 - 3.2])      # bore floor = head bearing
        self.assertEqual((pl[0]["part"], pl[0]["axis"]), ("lid", "-z"))
        self.assertEqual((pl[1]["position"], pl[1]["axis"]), ([-5.0, 6.0, 30.0], "+z"))
        self.assertEqual((pl[2]["kind"], pl[2]["explode_dir"], pl[2]["part"]), ("nut", "+y", None))
        self.assertEqual(sum(1 for e in cf.BOM.entries if e["kind"] == "nut"), 1)   # counterbore's nut only
        cf.BOM.clear()


@unittest.skipUnless(RENDER_PYTHON, "bpy render environment missing (engineer.py setup --profile render --apply)")
class BlenderSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.report = cls.run_studio(DEMO / "scene.json", Path(cls.tmp.name) / "demo", "--checks-only")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def run_studio(scene, out, *extra, expect=None):
        proc = subprocess.run([sys.executable, str(STUDIO), "--scene", str(scene), "--output-dir", str(out), *extra],
                              capture_output=True, text=True)
        if expect is not None:
            assert proc.returncode == expect, proc.stdout[-2000:] + proc.stderr[-2000:]
        quality = "final" if "final" in extra else "draft"
        path = Path(out) / quality / "render_report.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"returncode": proc.returncode,
                                                                                    "stderr": proc.stderr}

    def test_scene_loads_and_passes(self):
        self.assertEqual(self.report["verdict"], "pass", json.dumps(self.report["shots"], indent=1)[:3000])
        self.assertEqual([s["preset"] for s in self.report["shots"]], list(rs.DEFAULT_SHOTS))

    def test_fasteners_sit_on_hole_axes(self):
        rows = self.report["fastener_hole_checks"]
        self.assertEqual(len(rows), 8)
        for r in rows:
            self.assertTrue(r["on_hole_axis"], r)
            self.assertTrue(r["seated"], r)
            self.assertLessEqual(r["axis_in_material_mm"], 0.2)
        self.assertTrue(self.report["fastener_counts"]["match"])

    def test_no_shot_is_cropped(self):
        for s in self.report["shots"]:
            self.assertFalse(s["crop"]["cropped"], s["name"])
            self.assertGreaterEqual(s["crop"]["min_margin"], 0.0, s["name"])
        detail = next(s for s in self.report["shots"] if s["preset"] == "detail")
        self.assertGreater(detail["focus"]["visible_fraction"], 0.25)

    def test_open_hides_cover_and_its_screws(self):
        open_ = next(s for s in self.report["shots"] if s["preset"] == "open")
        self.assertNotIn("lid", open_["visible"])
        self.assertEqual(open_["fasteners_visible"], 6)

    def test_estimated_bodies_and_disclaimer_reported(self):
        self.assertEqual([e["id"] for e in self.report["estimated_bodies"]], ["battery"])
        self.assertIn("not proof of function", self.report["disclaimer"])

    def test_faults_are_detected(self):
        def shift_and_float(raw):
            raw["fasteners"]["items"] = [{"kind": "screw", "standard": "ISO 4762", "size": "M3", "length_mm": 10,
                                          "positions": [[-20, 10, 8]], "axis": "-z", "count_in_bom": False}]
            raw["helpers"][0]["center"] = [0, -24.5, 52]           # battery hovering above the lid
            raw["shots"] = [{"preset": "hero", "azimuth": -62, "elevation": 34, "margin": 1.0,
                             "lens": 85}, {"preset": "detail", "focus": {"fastener": 2}}]
        with tempfile.TemporaryDirectory() as tmp:
            rep = self.run_studio(_write_scene(tmp, shift_and_float), Path(tmp) / "out", "--checks-only")
        self.assertEqual(rep["verdict"], "fail")
        bad = [r for r in rep["fastener_hole_checks"] if not r["passed"]]
        self.assertEqual([r["id"] for r in bad], ["screw-08"])               # in the solid floor
        self.assertFalse(rep["fastener_counts"]["match"])
        hero = next(s for s in rep["shots"] if s["preset"] == "hero")
        self.assertIn("battery", [f["id"] for f in hero["floating"]])
        detail = next(s for s in rep["shots"] if s["preset"] == "detail")
        self.assertIn("focus hidden", detail["problems"])                     # M4 screw under the base

    def test_tiny_draft_render_and_final_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            rep = self.run_studio(DEMO / "scene.json", out, "--quality", "final", "--shots", "hero", expect=1)
            self.assertIn("refused", rep["stderr"])
            rep = self.run_studio(DEMO / "scene.json", out, "--shots", "hero,exploded", "--width", "160",
                                  "--samples", "2", "--device", "cpu", expect=0)
            self.assertTrue(Path(rep["contact_sheet"]).is_file())
            for s in rep["shots"]:
                self.assertTrue(Path(s["file"]).is_file())
                self.assertEqual(s["resolution"][0], 160)
                self.assertFalse(s["image"]["overexposed"], s["image"])


if __name__ == "__main__":
    unittest.main()

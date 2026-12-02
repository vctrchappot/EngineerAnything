"""Phase-4A tests: CNC/laser DXF auditor (dxf_audit.py) and ISO drawing generator v2 (drawing.py).

Fixtures are generated at test time with known ground truth (corner counts, hole counts,
closure), so each assertion checks a geometric fact rather than a previously recorded output.
"""
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
DXF_AUDIT = SKILL_DIR / "scripts" / "dxf_audit.py"
DRAWING = SKILL_DIR / "scripts" / "drawing.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import cad_env  # noqa: E402

CANDIDATES = tuple(path for _, path in cad_env.cad_python_candidates())


def _python_with(*modules):
    probe = "import " + ", ".join(modules)
    for cand in CANDIDATES:
        if Path(cand).exists() and subprocess.run([cand, "-c", probe], capture_output=True).returncode == 0:
            return cand
    return None


EZDXF_PY = _python_with("ezdxf")
CAD_PY = _python_with("build123d", "ezdxf")

FIXTURES = textwrap.dedent('''
    import sys, ezdxf
    out = sys.argv[1]

    def new(units=4):
        d = ezdxf.new("R2010"); d.header["$INSUNITS"] = units; return d, d.modelspace()

    # 1+2. Rectangular plate with a sharp square pocket, wound CCW and CW (winding must not matter)
    for name, pocket in (("pocket_ccw", [(40, 20), (60, 20), (60, 40), (40, 40)]),
                         ("pocket_cw", [(40, 20), (40, 40), (60, 40), (60, 20)])):
        d, m = new(); m.add_lwpolyline([(0, 0), (100, 0), (100, 60), (0, 60)], close=True)
        m.add_lwpolyline(pocket, close=True); d.saveas(f"{out}/{name}.dxf")

    # 3. L-profile from loose LINEs (1 reflex corner) + LINE-built CW pocket (4) + a Ø6 hole
    d, m = new(); L = [(0, 0), (60, 0), (60, 20), (20, 20), (20, 50), (0, 50)]
    for i in range(len(L)): m.add_line(L[i], L[(i + 1) % len(L)])
    Q = [(5, 5), (5, 15), (15, 15), (15, 5)]
    for i in range(4): m.add_line(Q[i], Q[(i + 1) % 4])
    m.add_circle((40, 10), 3); d.saveas(f"{out}/l_lines.dxf")

    # 4. Fully filleted plate (bulge arcs R4) with holes: clean for a R3 cutter
    d, m = new()
    m.add_lwpolyline([(4, 0, 0), (96, 0, 0.41421356), (100, 4, 0), (100, 56, 0.41421356), (96, 60, 0),
                      (4, 60, 0.41421356), (0, 56, 0), (0, 4, 0.41421356)], format="xyb", close=True)
    m.add_circle((20, 30), 3.3); m.add_circle((80, 30), 1.5); d.saveas(f"{out}/clean.dxf")

    # 5. Open contour (one edge missing)
    d, m = new()
    for a, b in (((0, 0), (50, 0)), ((50, 0), (50, 30)), ((50, 30), (0, 30))): m.add_line(a, b)
    d.saveas(f"{out}/open.dxf")

    # 6. Unitless drawing
    d, m = new(units=0); m.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
    d.saveas(f"{out}/unitless.dxf")

    # 7. Same outline drawn twice (LINEs + LWPOLYLINE)
    d, m = new(); P = [(0, 0), (30, 0), (30, 30), (0, 30)]
    for i in range(4): m.add_line(P[i], P[(i + 1) % 4])
    m.add_lwpolyline(P, close=True); d.saveas(f"{out}/duplicate.dxf")
''')


def _audit(py, path, *args):
    p = subprocess.run([py, str(DXF_AUDIT), str(path), *args], capture_output=True, text=True)
    return p.returncode, json.loads(p.stdout)


@unittest.skipUnless(EZDXF_PY, "ezdxf not installed")
class DxfAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="ea-dxf-")
        cls.d = Path(cls._tmp.name)
        subprocess.run([EZDXF_PY, "-c", FIXTURES, str(cls.d)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_sharp_pocket_corners_independent_of_winding(self):
        for name in ("pocket_ccw", "pocket_cw"):
            rc, r = _audit(EZDXF_PY, self.d / f"{name}.dxf")
            self.assertEqual(rc, 0)
            self.assertEqual((r["outer_profiles"], r["pockets"]), (1, 1), name)
            self.assertEqual(r["sharp_internal_corner_count"], 4, name)
            self.assertTrue(all(c["contour"] == "pocket" for c in r["sharp_internal_corners"]))
            self.assertEqual(r["verdict"], "warn")

    def test_laser_process_ignores_cutter_corners(self):
        _, r = _audit(EZDXF_PY, self.d / "pocket_cw.dxf", "--process", "laser")
        self.assertEqual(r["sharp_internal_corner_count"], 0)
        self.assertEqual(r["verdict"], "pass")

    def test_chained_lines_form_profile_and_pocket(self):
        _, r = _audit(EZDXF_PY, self.d / "l_lines.dxf")
        self.assertEqual((r["outer_profiles"], r["pockets"], r["dangling_endpoints"]), (1, 1, 0))
        self.assertEqual(r["sharp_internal_corner_count"], 5)  # 1 reflex L corner + 4 pocket corners
        profile_corners = [c["point_mm"] for c in r["sharp_internal_corners"] if c["contour"] == "profile"]
        self.assertEqual(profile_corners, [[20.0, 20.0]])

    def test_filleted_part_passes_and_flags_drilled_hole(self):
        rc, r = _audit(EZDXF_PY, self.d / "clean.dxf", "--min-tool-radius", "3.0", "--thickness", "6")
        self.assertEqual(rc, 0)
        self.assertEqual(r["verdict"], "pass")
        self.assertAlmostEqual(r["min_arc_radius_mm"], 4.0, places=3)
        self.assertEqual(r["drilled_hole_count"], 1)  # Ø3.0 < Ø6 cutter -> drill op (info only)
        self.assertEqual(r["bounding_box_mm"], [100.0, 60.0])

    def test_tight_arc_and_undersized_drill_warn(self):
        _, r = _audit(EZDXF_PY, self.d / "clean.dxf", "--min-tool-radius", "5.0", "--min-drill", "3.5")
        codes = {f["code"] for f in r["findings"]}
        self.assertIn("DXF_ARC_UNDER_TOOL_RADIUS", codes)
        self.assertIn("DXF_SMALL_HOLE", codes)

    def test_laser_hole_to_thickness_rule(self):
        _, r = _audit(EZDXF_PY, self.d / "clean.dxf", "--process", "laser", "--thickness", "4")
        small = [f for f in r["findings"] if f["code"] == "DXF_SMALL_HOLE"]
        self.assertEqual(len(small), 1)  # Ø3.0 < 1.0 x 4 mm; Ø6.6 passes

    def test_open_contour_blocks_with_exit_2(self):
        rc, r = _audit(EZDXF_PY, self.d / "open.dxf")
        self.assertEqual(rc, 2)
        self.assertEqual(r["verdict"], "block")
        self.assertEqual(r["dangling_endpoints"], 2)

    def test_unitless_drawing_blocks(self):
        rc, r = _audit(EZDXF_PY, self.d / "unitless.dxf")
        self.assertEqual(rc, 2)
        self.assertIn("DXF_UNITS", {f["code"] for f in r["findings"]})

    def test_duplicate_contours_detected(self):
        _, r = _audit(EZDXF_PY, self.d / "duplicate.dxf")
        self.assertEqual(r["duplicate_contours"], 1)
        self.assertEqual(r["outer_profiles"], 1)

    def test_unreadable_file_exit_1(self):
        bad = self.d / "bad.dxf"
        bad.write_text("not a dxf", encoding="utf-8")
        p = subprocess.run([EZDXF_PY, str(DXF_AUDIT), str(bad)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["verdict"], "error")


DRAW_FIXTURE = textwrap.dedent('''
    import sys
    from build123d import Align, Box, Cylinder, Pos, export_step
    MIN = (Align.MIN,) * 3; BASE = (Align.CENTER, Align.CENTER, Align.MIN)
    # Asymmetric 120x60x6 plate: 4x Ø6.6 holes on one side, 2x Ø4.5 on the other, Ø20 boss with Ø5 bore
    part = Box(120, 60, 6, align=MIN)
    for x, y in ((12, 12), (12, 48), (28, 12), (28, 48)):
        part -= Pos(x, y, -1) * Cylinder(3.3, 8, align=BASE)
    for x, y in ((104, 18), (104, 42)):
        part -= Pos(x, y, -1) * Cylinder(2.25, 8, align=BASE)
    part += Pos(66, 30, 6) * Cylinder(10, 4, align=BASE)
    part -= Pos(66, 30, -1) * Cylinder(2.5, 12, align=BASE)
    export_step(part, sys.argv[1])
''')


@unittest.skipUnless(CAD_PY, "build123d CAD environment not present")
class DrawingV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="ea-draw-")
        cls.d = Path(cls._tmp.name)
        cls.step = cls.d / "plate.step"
        subprocess.run([CAD_PY, "-c", DRAW_FIXTURE, str(cls.step)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _draw(self, name, *args):
        svg = self.d / f"{name}.svg"
        p = subprocess.run([CAD_PY, str(DRAWING), str(self.step), str(svg), "--date", "2026-01-01", *args],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout), svg.read_text(encoding="utf-8")

    def test_holes_detected_bosses_excluded(self):
        res, svg = self._draw("holes")
        # 4x Ø6.6 + 2x Ø4.5 + the Ø5 bore; the Ø20 boss is a full circle but not a hole
        self.assertEqual(sorted(res["hole_callouts"]), ["2x Ø4.50", "4x Ø6.60", "Ø5.00"])
        self.assertEqual(res["hole_count"], 7)
        self.assertGreaterEqual(res["centerline_count"], 8)  # boss and bore get centerlines too
        self.assertEqual(svg.count('class="hole-callout"'), 3)

    def test_iso_5455_scale_and_true_orthographic_views(self):
        res, _ = self._draw("scale")
        self.assertIn(res["scale"], ("1:1", "1:2", "1:5"))
        self.assertEqual(res["dimensions_mm"], [120.0, 60.0, 10.0])
        # Measured on this fixture: a camera aimed at the centre of mass (build123d default) is
        # tilted and yields 122 visible ortho edges; aimed at the bbox centre it yields 27
        # (+37 isometric = 64). The bound separates the two cases with margin.
        self.assertLess(res["visible_edge_count"], 100)

    def test_section_view_and_cut_plane_position(self):
        res, svg = self._draw("section", "--section", "Y=12")
        self.assertEqual(res["views"][2], "SECTION A-A (Y=12)")
        self.assertGreaterEqual(res["section_face_count"], 3)  # Y=12 cuts through two Ø6.6 holes
        self.assertIn('class="cut-plane"', svg)
        self.assertIn('fill="url(#hatch45)"', svg)

    def test_first_angle_layout_and_symbol(self):
        third, _ = self._draw("third")
        first, svg = self._draw("first", "--projection", "first")
        self.assertEqual(third["views"][2], "RIGHT VIEW (YZ)")
        self.assertEqual(first["views"][2], "LEFT VIEW (YZ)")
        self.assertIn("SCALE (FIRST-ANGLE)", svg)

    def test_reproducible_with_fixed_date(self):
        _, a = self._draw("repro_a", "--section", "Y=30")
        _, b = self._draw("repro_b", "--section", "Y=30")
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()

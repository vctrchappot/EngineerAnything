"""WP8: lightweight z-buffer renderer (scripts/preview.py) without Blender or a GPU."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))
HAVE = all(importlib.util.find_spec(m) for m in ("numpy", "trimesh", "PIL"))


def assembly():
    """Large base plate (z 0..5) and four parts standing on it, two boxes and two cylinders."""
    import trimesh
    plate = trimesh.creation.box((200, 140, 5))
    plate.apply_translation((0, 0, 2.5))
    parts = [plate]
    for i, (x, y) in enumerate(((-60, -35), (60, -35), (-60, 35), (60, 35))):
        part = trimesh.creation.box((30, 30, 30)) if i % 2 == 0 else trimesh.creation.cylinder(radius=14, height=30)
        part.apply_translation((x, y, 5 + 15))
        parts.append(part)
    return parts


@unittest.skipUnless(HAVE, "numpy/trimesh/pillow not installed")
class PreviewTests(unittest.TestCase):
    def test_occlusion_of_assembly_on_base_plate(self):
        import preview
        meshes = assembly()
        _, bottom = preview.render(meshes, "bottom", (400, 300))
        vis = bottom["visible_pixels_per_part"]
        self.assertGreater(vis[0], 0)
        self.assertEqual(vis[1:], [0, 0, 0, 0])                 # parts sit on top: hidden from below

        _, top = preview.render(meshes, "top", (400, 300))
        self.assertTrue(all(v > 0 for v in top["visible_pixels_per_part"]))

        _, front = preview.render(meshes, "front", (400, 300))  # looking along +Y: rear parts hidden behind front ones
        f = front["visible_pixels_per_part"]
        self.assertGreater(f[1], 0)
        self.assertGreater(f[2], 0)
        self.assertLess(f[3], f[1] * 0.2)
        self.assertLess(f[4], f[2] * 0.2)

    def test_colors_explode_and_dimensions(self):
        import preview
        meshes = assembly()
        img, info = preview.render(meshes, "top", (400, 300), supersample=1)
        rgb = img.convert("RGB")
        cam = preview.camera("top")
        x, y, _ = preview.project([[-60, -35, 35]], cam, info["frame"])   # top face of part 1 (box)
        px = rgb.getpixel((int(round(float(x[0]))), int(round(float(y[0])))))
        part_rgb = [255 * c for c in preview.hex_rgb(preview.PALETTE[1])]
        plate_rgb = [255 * c for c in preview.hex_rgb(preview.PALETTE[0])]

        def dist(a, b):
            return sum((float(p) - float(q)) ** 2 for p, q in zip(a, b)) ** 0.5
        self.assertLess(dist(px, part_rgb), dist(px, plate_rgb))

        _, packed = preview.render(meshes, "top", (400, 300))
        _, exploded = preview.render(meshes, "top", (400, 300), explode=1.0, frame=packed["frame"])
        # parts move away from the hub, past the plate edges, so more of the plate becomes visible
        self.assertGreater(exploded["visible_pixels_per_part"][0], packed["visible_pixels_per_part"][0] * 1.05)

        _, dims = preview.render(meshes, "iso", (400, 300), dims=True)
        size = dims["dimensions_mm"]
        self.assertAlmostEqual(size[0], 200.0, delta=0.5)
        self.assertAlmostEqual(size[1], 140.0, delta=0.5)
        self.assertAlmostEqual(size[2], 35.0, delta=0.5)

    def test_cli_writes_sheet_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, mesh in enumerate(assembly()):
                p = Path(tmp) / f"part{i}.stl"
                mesh.export(p)
                paths.append(str(p))
            out = Path(tmp) / "sheet.png"
            proc = subprocess.run([sys.executable, str(SCRIPTS / "preview.py"), str(out), *paths,
                                   "--views", "iso,bottom", "--size", "320", "240", "--dims"],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rep = json.loads(proc.stdout)
            self.assertTrue(out.is_file() and out.stat().st_size > 1000)
            self.assertEqual(rep["views"]["bottom"]["visible_pixels_per_part"][1:], [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()

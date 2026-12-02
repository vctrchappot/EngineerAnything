"""WP6: splitting oversized parts into printable pieces (scripts/split.py)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SPLIT = SKILL_DIR / "scripts" / "split.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
HAVE = all(importlib.util.find_spec(m) for m in ("build123d", "trimesh", "shapely"))

FRAME = """
import sys
from build123d import Align, Box, Cylinder, Pos, export_step
BASE = (Align.CENTER, Align.CENTER, Align.MIN)
L, W, H, RAIL = (float(v) for v in sys.argv[2:6])
frame = Box(L, W, H, align=BASE) - Pos(0, 0, -1) * Box(L - 2 * RAIL, W - 2 * RAIL, H + 2, align=BASE)
for x in (-(L - RAIL) / 2, 0.0, (L - RAIL) / 2):           # mounting holes, one right where a naive cut would go
    for y in (-(W - RAIL) / 2, (W - RAIL) / 2):
        frame -= Pos(x, y, -1) * Cylinder(1.7, H + 2, align=BASE)
export_step(frame, sys.argv[1])
"""


@unittest.skipUnless(HAVE, "build123d/trimesh/shapely not installed")
class SplitTests(unittest.TestCase):
    def frame(self, tmp, L=240, W=170, H=10, rail=15):
        path = Path(tmp) / "frame.step"
        subprocess.run([sys.executable, "-c", FRAME, str(path), str(L), str(W), str(H), str(rail)], check=True,
                       capture_output=True)
        return path

    def test_frame_240x170_into_two_printable_pieces(self):
        with tempfile.TemporaryDirectory() as tmp:
            step = self.frame(tmp)
            out = Path(tmp) / "out"
            proc = subprocess.run([sys.executable, str(SPLIT), str(step), "--bed", "180", "180", "180",
                                   "--gap", "0.2", "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout[-2000:])
            rep = json.loads(proc.stdout)
            self.assertTrue(rep["pass"], rep["checks"])
            self.assertEqual(rep["axis"], "X")
            self.assertEqual(rep["overlap_mm3"], 0.0)
            self.assertAlmostEqual(rep["min_gap_mm"], 0.2, delta=0.02)
            self.assertGreater(abs(rep["at_mm"]), 1.7 + 3.0)                  # not through the hole at x=0
            self.assertEqual(len(rep["pieces"]), 2)
            for piece in rep["pieces"]:
                self.assertEqual(piece["printability"]["blocking"], 0, piece["printability"]["findings"])
                self.assertTrue(piece["printability"]["bed_fit"]["fits"])
                self.assertTrue(all(v <= 180.0 for v in piece["bbox_mm"]))
                self.assertTrue(Path(piece["stl"]).is_file() and Path(piece["step"]).is_file())
            bom = json.loads((out / "bom-fasteners.json").read_text(encoding="utf-8"))
            kinds = {i["kind"]: i["qty"] for i in bom["items"]}
            self.assertEqual(kinds, {"screw": 2, "nut": 2})                    # one cross screw per rail

    def test_impossible_and_splice_zone(self):
        import split
        from build123d import import_step
        with tempfile.TemporaryDirectory() as tmp:
            long_part = import_step(str(self.frame(tmp, L=420, W=60)))
            with self.assertRaisesRegex(ValueError, "more than one cut"):
                split.split_part(long_part, (180, 180, 180))
            part = import_step(str(self.frame(tmp)))
            ranked, _ = split.candidate_positions(part, 0, (180, 180, 180), 16.0, 3.0, (20.0, 40.0))
            self.assertTrue(20.0 <= ranked[0]["at"] <= 40.0)
            self.assertTrue(ranked[0]["in_splice_zone"])


if __name__ == "__main__":
    unittest.main()

"""Unit tests for Phase-3B critique harness, Phase-3C adapters, and reference circuit blocks."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
CRITIQUE = SKILL_DIR / "scripts" / "critique.py"
FETCH_PBR = SKILL_DIR / "scripts" / "adapters" / "fetch_pbr.py"
CIRCUITS_DIR = SKILL_DIR / "assets" / "circuits"


class Phase3ModuleTests(unittest.TestCase):
    def test_maker_checker_review_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Clean approval with zero blockers
            ok_file = t / "approve.json"
            ok_file.write_text(json.dumps({
                "reviewer_role": "DFM Mechanical Reviewer",
                "target_revision": "1.0.0",
                "verdict": "approve",
                "findings": [
                    {
                        "id": "DFM-001", "severity": "info", "discipline": "mechanical-cad",
                        "artifact": "part.step", "issue": "Outer chamfer optional",
                        "recommendation": "Add 0.5 mm chamfer for ergonomics",
                    }
                ],
            }), encoding="utf-8")
            p = subprocess.run([sys.executable, str(CRITIQUE), "review-contract", str(ok_file)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(json.loads(p.stdout)["pass"])

            # 2. Unresolved blocker -> exit 2
            blk_file = t / "block.json"
            blk_file.write_text(json.dumps({
                "reviewer_role": "PCB EE Reviewer",
                "target_revision": "1.0.0",
                "verdict": "block",
                "findings": [
                    {
                        "id": "EE-001", "severity": "block", "discipline": "pcb-electronics",
                        "artifact": "board.kicad_sch", "issue": "CC1 and CC2 tied together on USB-C",
                        "recommendation": "Use two independent 5.1 kOhm 1% resistors to GND",
                    }
                ],
            }), encoding="utf-8")
            p2 = subprocess.run([sys.executable, str(CRITIQUE), "review-contract", str(blk_file)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(p2.returncode, 2)
            self.assertEqual(json.loads(p2.stdout)["unresolved_blockers"], 1)

            # 3. Dishonest approve despite unresolved blocker -> exit 1 error
            bad_file = t / "dishonest.json"
            bad_file.write_text(json.dumps({
                "reviewer_role": "Reviewer", "target_revision": "1.0.0", "verdict": "approve",
                "findings": [
                    {
                        "id": "B-1", "severity": "block", "discipline": "safety",
                        "artifact": "housing.step", "issue": "Standoff pierces LiPo",
                        "recommendation": "Move standoff outside LiPo bay",
                    }
                ],
            }), encoding="utf-8")
            p3 = subprocess.run([sys.executable, str(CRITIQUE), "review-contract", str(bad_file)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(p3.returncode, 1)

    def test_critique_cgi_mesh_stdlib(self):
        # Reuse minimal GLB generator from test_checks
        from test_checks import write_minimal_glb
        with tempfile.TemporaryDirectory() as tmp:
            glb = Path(tmp) / "hero.glb"
            write_minimal_glb(glb, with_uvs=True)
            p = subprocess.run(
                [sys.executable, str(CRITIQUE), "mesh", str(glb), "--process", "cgi", "--max-triangles", "100"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            out = json.loads(p.stdout)
            self.assertEqual(out["blocking_count"], 0)

    def test_fetch_pbr_mock_catalog_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            mock = Path(tmp) / "polyhaven.json"
            mock.write_text(json.dumps({
                "studio_small_09": {"name": "Studio Small 09", "categories": ["studio"], "tags": ["softbox", "neutral"]},
                "brushed_metal_01": {"name": "Brushed Metal 01", "categories": ["metal"], "tags": ["aluminum", "anodized"]},
            }), encoding="utf-8")
            p = subprocess.run(
                [sys.executable, str(FETCH_PBR), "search", "--type", "hdris", "--query", "studio", "--mock-catalog", str(mock)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
            )
            res = json.loads(p.stdout)
            self.assertEqual(res["count"], 1)
            self.assertEqual(res["results"][0]["id"], "studio_small_09")
            self.assertEqual(res["results"][0]["license"], "CC0 1.0 Public Domain")

    def test_reference_circuit_blocks_valid(self):
        self.assertTrue((CIRCUITS_DIR / "rc_lowpass_1khz.cir").is_file())
        spec = json.loads((CIRCUITS_DIR / "rc_lowpass_1khz.spec.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(spec["assertions"]), 4)
        for name in ("usbc_5v_esd.json", "ldo_3v3_reg.json", "lipo_charger_mcp73831.json"):
            data = json.loads((CIRCUITS_DIR / name).read_text(encoding="utf-8"))
            self.assertTrue(data["mandatory_rules"], f"{name} missing mandatory_rules")
            self.assertTrue(data["bom_reference"], f"{name} missing bom_reference")


if __name__ == "__main__":
    unittest.main()

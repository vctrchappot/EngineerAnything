"""Unit and integration tests for scripts/engineering.py."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
ENG = SKILL_DIR / "scripts" / "engineering.py"


def run_eng(*args, expect_ok=True):
    proc = subprocess.run(
        [sys.executable, str(ENG), *map(str, args)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if expect_ok:
        if proc.returncode != 0:
            raise AssertionError(f"engineering.py failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout)
    return proc


class EngineeringCliTests(unittest.TestCase):
    def test_discover_and_doctor(self):
        cad = run_eng("discover", "--capability", "cad")
        ids = {t["id"] for t in cad["tools"]}
        self.assertIn("build123d", ids)
        self.assertIn("freecad", ids)
        bad = run_eng("discover", "--capability", "nonexistent-cap", expect_ok=False)
        self.assertNotEqual(bad.returncode, 0)

        doc = run_eng("doctor")
        self.assertIn("domain_readiness", doc)
        self.assertEqual(set(doc["domain_readiness"]), {"mechanical", "electronic", "hybrid"})
        self.assertIn("build123d", doc["verified_in_registry"])

    def test_init_validate_manifest_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "widget"
            res = run_eng("init", proj, "--domain", "mechanical")
            self.assertEqual(res["domain"], "mechanical")
            for expected in (
                "requirements/product.json", "validation.json", "cost.json",
                "interfaces.json", "bom.csv", "assembly.md", "test-plan.md", "changelog.md",
            ):
                self.assertTrue((proj / expected).is_file(), f"Missing {expected}")

            # Draft project validates structurally
            val = run_eng("validate", proj)
            self.assertEqual(val["state"], "draft")
            self.assertEqual(val["structural_check"], "pass")

            # Promoting to digital without passing evidence must fail
            vpath = proj / "validation.json"
            vdata = json.loads(vpath.read_text(encoding="utf-8"))
            vdata["state"] = "digital"
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            fail = run_eng("validate", proj, expect_ok=False)
            self.assertNotEqual(fail.returncode, 0)

            # Create real evidence artifact and promote to digital
            ev = proj / "evidence.txt"
            ev.write_text("measured=42.0mm\n", encoding="utf-8")
            ok_entry = {
                "status": "pass", "method": "test", "result": "42.0 mm",
                "date": "2026-12-01", "artifacts": ["evidence.txt"],
            }
            vdata["requirements"]["REQ-001"] = ok_entry
            for g in ("requirements", "architecture", "geometry", "dimensions", "assembly", "material", "reproducibility"):
                vdata["gates"][g] = ok_entry
            for g in ("fdm", "resin", "electrical", "integrity", "firmware"):
                vdata["gates"][g] = {"status": "na", "notes": "Not applicable to baseline"}
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            self.assertEqual(run_eng("validate", proj)["state"], "digital")

            # Path traversal artifact must fail
            vdata["requirements"]["REQ-001"]["artifacts"] = ["../escape.txt"]
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            self.assertNotEqual(run_eng("validate", proj, expect_ok=False).returncode, 0)

            # Symlink artifact must fail
            sym = proj / "link.txt"
            sym.symlink_to(ev)
            vdata["requirements"]["REQ-001"]["artifacts"] = ["link.txt"]
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            self.assertNotEqual(run_eng("validate", proj, expect_ok=False).returncode, 0)
            sym.unlink()

            # Restore valid artifact, generate manifest, verify, then tamper
            vdata["requirements"]["REQ-001"]["artifacts"] = ["evidence.txt"]
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            manifest = proj / "manifest.json"
            run_eng("manifest", proj, "--output", manifest)
            self.assertEqual(run_eng("verify", proj, manifest)["manifest_check"], "pass")

            ev.write_text("tampered\n", encoding="utf-8")
            self.assertNotEqual(run_eng("verify", proj, manifest, expect_ok=False).returncode, 0)

    def test_cost_accounting_moq_packs_and_missing_tiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfile = Path(tmp) / "cost.json"
            # Needs 2, MOQ 5, pack 4 -> rounds up to 8; tier >=5 is $1.50 -> $12.00 + $10 ship = $22.00
            cfile.write_text(json.dumps({
                "currency": "USD",
                "requested_units": 1,
                "budget": 25.0,
                "lines": [
                    {
                        "item": "IC",
                        "needed": 2,
                        "minimum": 5,
                        "pack": 4,
                        "tiers": [
                            {"minimum": 1, "unit_price": "2.00"},
                            {"minimum": 5, "unit_price": "1.50"},
                            {"minimum": 25, "unit_price": "1.00"},
                        ],
                        "source": "DigiKey",
                        "as_of": "2026-12-01",
                    },
                    {
                        "item": "Shipping",
                        "needed": 1,
                        "minimum": 1,
                        "pack": 1,
                        "tiers": [{"minimum": 1, "unit_price": "10.00"}],
                        "source": "DigiKey",
                        "as_of": "2026-12-01",
                    },
                ],
            }), encoding="utf-8")
            out = run_eng("cost", cfile)
            self.assertEqual(out["lines"][0]["purchase_quantity"], 8)
            self.assertEqual(out["lines"][0]["subtotal"], "12.00")
            self.assertEqual(out["landed_total"], "22.00")
            self.assertTrue(out["budget_met"])

            # Missing price tier leaves landed_total & budget_met None (never $0)
            cfile.write_text(json.dumps({
                "currency": "USD", "requested_units": 1, "budget": 50.0,
                "lines": [{"item": "Unknown", "needed": 1, "tiers": [], "source": "", "as_of": ""}],
            }), encoding="utf-8")
            out2 = run_eng("cost", cfile)
            self.assertIsNone(out2["landed_total"])
            self.assertIsNone(out2["budget_met"])

    def test_multi_client_install_and_sync_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            # Dry run leaves workspace untouched
            dry = run_eng("install", ws, "--client", "all", "--all-skills")
            self.assertTrue(all(not a["applied"] for a in dry["actions"]))
            self.assertEqual(list(ws.iterdir()), [])

            # Symlink install across all supported clients
            applied = run_eng("sync", ws, "--client", "all", "--all-skills", "--apply")
            self.assertTrue(all(a["applied"] for a in applied["actions"]))
            for client_dir in (".agents/skills", ".claude/skills", ".cursor/skills", ".gemini/skills"):
                for skill in ("hardware-engineering", "parametric-cad", "additive-manufacturing", "pcb-electronics", "embedded-firmware"):
                    self.assertTrue((ws / client_dir / skill / "SKILL.md").is_file())

            # Check reports linked
            status = run_eng("sync", ws, "--client", "all", "--all-skills", "--check")
            self.assertTrue(all(a["status"] == "linked" for a in status["actions"]))

            # Copy mode + drift detection
            ws2 = Path(tmp) / "copy-ws"
            ws2.mkdir()
            run_eng("install", ws2, "--client", "claude", "--mode", "copy", "--apply")
            self.assertEqual(
                run_eng("install", ws2, "--client", "claude", "--check")["actions"][0]["status"],
                "copied",
            )
            (ws2 / ".claude/skills/hardware-engineering/SKILL.md").write_text("modified", encoding="utf-8")
            self.assertEqual(
                run_eng("install", ws2, "--client", "claude", "--check")["actions"][0]["status"],
                "drifted",
            )


if __name__ == "__main__":
    unittest.main()

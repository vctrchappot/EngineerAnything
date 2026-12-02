"""Unit and integration tests for scripts/engineer.py."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
ENG = SKILL_DIR / "scripts" / "engineer.py"
ALL_11_SKILLS = (
    "engineer-anything", "parametric-cad", "cgi-3d-assets",
    "additive-manufacturing", "subtractive-manufacturing", "pcb-electronics",
    "embedded-firmware", "software-interfaces", "engineering-simulation",
    "robotics-mechatronics", "systems-industrial-design",
)


def run_eng(*args, expect_ok=True):
    proc = subprocess.run(
        [sys.executable, str(ENG), *map(str, args)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if expect_ok:
        if proc.returncode != 0:
            raise AssertionError(f"engineer.py failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout)
    return proc


class EngineerCliTests(unittest.TestCase):
    def test_discover_and_doctor(self):
        cad = run_eng("discover", "--capability", "cad")
        ids = {t["id"] for t in cad["tools"]}
        self.assertIn("build123d", ids)
        self.assertIn("freecad", ids)
        gltf = run_eng("discover", "--capability", "gltf")
        self.assertIn("pygltflib", {t["id"] for t in gltf["tools"]})
        bad = run_eng("discover", "--capability", "nonexistent-cap", expect_ok=False)
        self.assertNotEqual(bad.returncode, 0)

        doc = run_eng("doctor")
        self.assertIn("discipline_readiness", doc)
        self.assertIn("cgi-3d-assets", doc["discipline_readiness"])
        self.assertIn("subtractive-manufacturing", doc["discipline_readiness"])
        self.assertIn("build123d", doc["verified_in_registry"])

    def test_multi_discipline_init_validate_and_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Pure digital CGI project
            cgi_proj = Path(tmp) / "jet"
            res = run_eng("init", cgi_proj, "--disciplines", "cgi-3d-assets", "--digital-only")
            self.assertEqual(res["disciplines"], ["cgi-3d-assets"])
            self.assertFalse(res["physical_deliverable"])
            self.assertEqual(run_eng("validate", cgi_proj)["state"], "draft")

            # Promote digital-only project to digital (manufacturing/cost/physical allowed to be NA)
            ev = cgi_proj / "jet.glb"
            ev.write_bytes(b"glTF-dummy-evidence")
            vpath = cgi_proj / "validation.json"
            vdata = json.loads(vpath.read_text(encoding="utf-8"))
            vdata["state"] = "digital"
            ok = {"status": "pass", "method": "audit", "result": "ok", "date": "2026-12-01", "artifacts": ["jet.glb"]}
            vdata["requirements"]["REQ-001"] = ok
            for g in ("requirements", "architecture", "geometry", "asset", "safety", "reproducibility"):
                vdata["gates"][g] = ok
            for g in vdata["gates"]:
                if vdata["gates"][g]["status"] == "pending" and g != "production":
                    vdata["gates"][g] = {"status": "na", "notes": "Pure digital CGI asset"}
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            self.assertEqual(run_eng("validate", cgi_proj)["state"], "digital")

            # Path traversal must fail
            vdata["requirements"]["REQ-001"]["artifacts"] = ["../escape.glb"]
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            self.assertNotEqual(run_eng("validate", cgi_proj, expect_ok=False).returncode, 0)

            # Symlink artifact must fail
            sym = cgi_proj / "link.glb"
            try:
                sym.symlink_to(ev)
            except OSError:  # Windows without symlink privilege: nothing to reject
                sym = None
            if sym is not None:
                vdata["requirements"]["REQ-001"]["artifacts"] = ["link.glb"]
                vpath.write_text(json.dumps(vdata), encoding="utf-8")
                self.assertNotEqual(run_eng("validate", cgi_proj, expect_ok=False).returncode, 0)
                sym.unlink()

            # Restore, seal manifest, verify, tamper
            vdata["requirements"]["REQ-001"]["artifacts"] = ["jet.glb"]
            vpath.write_text(json.dumps(vdata), encoding="utf-8")
            manifest = cgi_proj / "manifest.json"
            run_eng("manifest", cgi_proj, "--output", manifest)
            self.assertEqual(run_eng("verify", cgi_proj, manifest)["manifest_check"], "pass")
            ev.write_bytes(b"tampered")
            self.assertNotEqual(run_eng("verify", cgi_proj, manifest, expect_ok=False).returncode, 0)

            # 2. Full-product domain preset activates 5 disciplines
            fp = Path(tmp) / "product"
            fp_res = run_eng("init", fp, "--domain", "full-product")
            self.assertTrue(fp_res["physical_deliverable"])
            self.assertIn("software-interfaces", fp_res["disciplines"])
            self.assertIn("systems-industrial-design", fp_res["disciplines"])

    def test_cost_accounting_moq_packs_and_missing_tiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfile = Path(tmp) / "cost.json"
            cfile.write_text(json.dumps({
                "currency": "USD", "requested_units": 1, "budget": 25.0,
                "lines": [
                    {
                        "item": "IC", "needed": 2, "minimum": 5, "pack": 4,
                        "tiers": [{"minimum": 1, "unit_price": "2.00"}, {"minimum": 5, "unit_price": "1.50"}],
                        "source": "DigiKey", "as_of": "2026-12-01",
                    },
                    {
                        "item": "Shipping", "needed": 1, "minimum": 1, "pack": 1,
                        "tiers": [{"minimum": 1, "unit_price": "10.00"}],
                        "source": "DigiKey", "as_of": "2026-12-01",
                    },
                ],
            }), encoding="utf-8")
            out = run_eng("cost", cfile)
            self.assertEqual(out["lines"][0]["purchase_quantity"], 8)
            self.assertEqual(out["landed_total"], "22.00")
            self.assertTrue(out["budget_met"])

            cfile.write_text(json.dumps({
                "currency": "USD", "requested_units": 1, "budget": 50.0,
                "lines": [{"item": "Unknown", "needed": 1, "tiers": [], "source": "", "as_of": ""}],
            }), encoding="utf-8")
            out2 = run_eng("cost", cfile)
            self.assertIsNone(out2["landed_total"])
            self.assertIsNone(out2["budget_met"])

    def test_multi_client_sync_all_11_skills(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            dry = run_eng("sync", ws, "--client", "all", "--all-skills")
            self.assertTrue(all(not a["applied"] for a in dry["actions"]))
            self.assertEqual(list(ws.iterdir()), [])

            applied = run_eng("sync", ws, "--client", "all", "--all-skills", "--apply")
            self.assertTrue(all(a["applied"] for a in applied["actions"]))
            for client_dir in (".agents/skills", ".claude/skills", ".cursor/skills", ".gemini/skills"):
                for skill in ALL_11_SKILLS:
                    self.assertTrue((ws / client_dir / skill / "SKILL.md").is_file(), f"Missing {client_dir}/{skill}")

            status = run_eng("sync", ws, "--client", "all", "--all-skills", "--check")
            self.assertTrue(all(a["status"] == "linked" for a in status["actions"]))

            ws2 = Path(tmp) / "copy-ws"
            ws2.mkdir()
            run_eng("install", ws2, "--client", "claude", "--mode", "copy", "--apply")
            self.assertEqual(
                run_eng("install", ws2, "--client", "claude", "--check")["actions"][0]["status"],
                "copied",
            )
            (ws2 / ".claude/skills/engineer-anything/SKILL.md").write_text("modified", encoding="utf-8")
            self.assertEqual(
                run_eng("install", ws2, "--client", "claude", "--check")["actions"][0]["status"],
                "drifted",
            )


    def test_resources_producers_and_blender_probe(self):
        cad_res = run_eng("resources", "--category", "cots-cad")
        self.assertGreaterEqual(cad_res["count"], 5)
        self.assertIn("mcmaster-carr", {r["id"] for r in cad_res["resources"]})

        noctua = run_eng("resources", "--search", "noctua")
        self.assertEqual(noctua["count"], 1)

        eu_pcb = run_eng("producers", "--process", "pcb", "--region", "EU")
        self.assertGreaterEqual(eu_pcb["count"], 2)

        api_prods = run_eng("producers", "--api-only")
        self.assertGreaterEqual(api_prods["count"], 3)

        bproc = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "blender_studio.py"), "--check-install"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
        )
        binfo = json.loads(bproc.stdout)
        self.assertIn("blender_installed", binfo)
        self.assertTrue(binfo["download_url"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()

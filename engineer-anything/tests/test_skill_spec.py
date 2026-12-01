"""Validate Agent Skills spec compliance, markdown links, tool registry, and MCP templates."""
import json
import re
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = TESTS_DIR.parent
REPO_ROOT = SKILL_DIR.parent
EXPECTED_SKILLS = (
    "engineer-anything",
    "parametric-cad",
    "cgi-3d-assets",
    "additive-manufacturing",
    "subtractive-manufacturing",
    "pcb-electronics",
    "embedded-firmware",
    "software-interfaces",
    "engineering-simulation",
    "robotics-mechatronics",
    "systems-industrial-design",
)
REQUIRED_TOOLS = {
    "build123d", "build123d-mcp", "freecad", "freecad-mcp", "agentcad", "zoo",
    "img2cad", "opencascade", "blender", "blender-mcp", "trimesh", "calculix",
    "gmsh", "orcaslicer", "bambu-studio", "prusaslicer", "lychee", "chitubox",
    "uvtools", "kicad", "kicad-mcp-pro", "konnect", "atopile", "tscircuit",
    "kicad-happy", "hardware-kit", "kibot", "ngspice", "openems", "freerouting",
    "platformio", "esp-idf", "zephyr", "wokwi", "renode", "jlcpcb", "lcsc",
    "digikey", "mouser", "pcbway", "jlc3dp",
    "pygltflib", "openusd", "gltf-transform", "ezdxf", "scipy", "elmer-fem",
    "openfoam", "mujoco", "ros2", "clang", "nodejs", "playwright",
}


def parse_frontmatter(text):
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not match:
        return None, text
    raw, body = match.groups()
    fields = {}
    for line in raw.splitlines():
        if not line.strip() or line.startswith(" "):
            continue
        key, _, val = line.partition(":")
        fields[key.strip()] = val.strip().strip('"').strip("'")
    return fields, body


class SkillSpecTests(unittest.TestCase):
    def test_all_11_skills_follow_agentskills_spec(self):
        for name in EXPECTED_SKILLS:
            skill_md = REPO_ROOT / name / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
            text = skill_md.read_text(encoding="utf-8")
            fm, body = parse_frontmatter(text)
            self.assertIsNotNone(fm, f"{name}/SKILL.md missing YAML frontmatter")
            self.assertEqual(fm.get("name"), name)
            self.assertRegex(name, r"^[a-z0-9-]+$")
            self.assertLessEqual(len(name), 64)
            self.assertTrue(fm.get("description"), f"{name} missing description")
            self.assertLessEqual(len(fm["description"]), 1024)
            self.assertTrue(fm.get("compatibility"), f"{name} missing compatibility")
            self.assertLess(len(body.splitlines()), 120, f"{name}/SKILL.md should stay concise")

    def test_no_broken_relative_markdown_links(self):
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        md_files = [p for p in REPO_ROOT.rglob("*.md") if ".git" not in p.parts]
        self.assertGreaterEqual(len(md_files), 20)
        for md in md_files:
            text = md.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                rel = target.split("#", 1)[0]
                if not rel:
                    continue
                resolved = (md.parent / rel).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"Broken link {target!r} in {md.relative_to(REPO_ROOT)}",
                )

    def test_tool_registry_integrity(self):
        reg = json.loads((SKILL_DIR / "assets" / "tools.json").read_text(encoding="utf-8"))
        self.assertEqual(reg["schema_version"], 1)
        tools = reg["tools"]
        ids = [t["id"] for t in tools]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate tool IDs")
        self.assertTrue(REQUIRED_TOOLS.issubset(set(ids)), f"Missing tools: {REQUIRED_TOOLS - set(ids)}")
        id_set = set(ids)
        for t in tools:
            self.assertTrue(t["capabilities"], f"{t['id']} has empty capabilities")
            self.assertTrue(t["platforms"], f"{t['id']} has empty platforms")
            for fb in t["fallback"]:
                self.assertIn(fb, id_set, f"{t['id']} fallback {fb!r} not in registry")
            if t["validated"]:
                self.assertEqual(t["source_status"], "verified")
                for entry in t["validated"]:
                    for key in ("version", "environment", "date", "command", "checks"):
                        self.assertTrue(entry.get(key), f"{t['id']} validated entry missing {key}")
            else:
                self.assertIn(
                    t["source_status"],
                    {"documented; function untested", "unresolved identity"},
                )

    def test_mcp_templates_valid_and_secret_free(self):
        mcp_dir = SKILL_DIR / "assets" / "mcp"
        json_files = sorted(mcp_dir.glob("*.json"))
        self.assertGreaterEqual(len(json_files), 5)
        for jf in json_files:
            data = json.loads(jf.read_text(encoding="utf-8"))
            self.assertIn("mcpServers", data)
            for name, cfg in data["mcpServers"].items():
                self.assertIn("command", cfg, f"{jf.name}:{name} missing command")
                self.assertIsInstance(cfg.get("args"), list)
                raw = json.dumps(cfg)
                self.assertNotRegex(raw, r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,})")
        toml_file = mcp_dir / "codex.config.toml"
        self.assertTrue(toml_file.is_file())
        content = toml_file.read_text(encoding="utf-8")
        try:
            import tomllib
            parsed = tomllib.loads(content)
            self.assertIn("mcp_servers", parsed)
        except ModuleNotFoundError:
            self.assertIn("[mcp_servers.", content)


    def test_resources_and_producers_catalogs(self):
        res = json.loads((SKILL_DIR / "assets" / "resources.json").read_text(encoding="utf-8"))
        self.assertEqual(res["schema_version"], 1)
        items = res["resources"]
        self.assertGreaterEqual(len(items), 20)
        ids = [r["id"] for r in items]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate resource IDs")
        for r in items:
            for field in ("name", "category", "url", "download_url", "license", "best_for"):
                self.assertTrue(r.get(field), f"Resource {r['id']} missing {field}")
            self.assertTrue(r["url"].startswith("https://"), f"Resource {r['id']} url must be https")
            self.assertTrue(r["formats"], f"Resource {r['id']} missing formats")

        prod = json.loads((SKILL_DIR / "assets" / "producers.json").read_text(encoding="utf-8"))
        self.assertEqual(prod["schema_version"], 1)
        prods = prod["producers"]
        self.assertGreaterEqual(len(prods), 14)
        pids = [x["id"] for x in prods]
        self.assertEqual(len(pids), len(set(pids)), "Duplicate producer IDs")
        for x in prods:
            self.assertTrue(x["url"].startswith("https://"), f"Producer {x['id']} url must be https")
            self.assertTrue(x["processes"], f"Producer {x['id']} missing processes")
            self.assertTrue(x["authorization_required"], f"Producer {x['id']} must require user authorization")


if __name__ == "__main__":
    unittest.main()

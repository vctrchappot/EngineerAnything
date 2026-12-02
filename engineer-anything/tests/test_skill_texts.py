"""WP10: skill texts, gates sentence, FDM rules reference and FDM routing prompts."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO = SKILL_DIR.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import eval_skills  # noqa: E402


class SkillTextTests(unittest.TestCase):
    def test_every_domain_skill_points_to_master_gates(self):
        for name in eval_skills.SKILLS[1:]:
            text = (REPO / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("**Gates:**", text, name)
            self.assertIn("engineer.py validate", text, name)

    def test_fdm_rules_reference_is_linked_and_complete(self):
        rules = SKILL_DIR / "references" / "fdm-design-rules.md"
        text = rules.read_text(encoding="utf-8").lower()
        for topic in ("load path", "preload", "line width", "45°", "bridge", "half-lap", "flush", "preserve"):
            self.assertIn(topic, text, topic)
        for name in ("parametric-cad", "additive-manufacturing"):
            self.assertIn("references/fdm-design-rules.md", (REPO / name / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("references/fdm-design-rules.md", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"))

    def test_fdm_prompts_route_within_budget(self):
        proc = subprocess.run([sys.executable, str(SKILL_DIR / "scripts" / "eval_skills.py")], capture_output=True,
                              text=True, encoding="utf-8")
        out = json.loads(proc.stdout)
        self.assertTrue(out["pass"])
        self.assertLessEqual(out["estimated_discovery_tokens"], 993)            # v3.0 baseline 903 + 10 %
        prompts = {p for p, _ in eval_skills.FDM_PROMPTS}
        fdm = [r for r in out["prompt_results"] if r["prompt"] in prompts]
        fem = [r for r in fdm if "FEM" in r["prompt"]]
        self.assertGreaterEqual(len(fdm), 8)
        self.assertEqual(len(fem), 2)
        for r in fdm:
            self.assertTrue({"parametric-cad", "additive-manufacturing"} <= set(r["predicted"]), r)
        for r in fem:
            self.assertIn("engineering-simulation", r["predicted"])


if __name__ == "__main__":
    unittest.main()

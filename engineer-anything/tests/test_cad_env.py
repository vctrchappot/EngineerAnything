"""WP1: cross-platform CAD interpreter resolution (scripts/cad_env.py) and `engineer.py setup` planning."""
import json
import subprocess
import sys
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import cad_env  # noqa: E402

ENG = SKILL_DIR / "scripts" / "engineer.py"
PLATFORMS = {
    "win32": (PureWindowsPath, ("Scripts", "python.exe"), r"C:\Users\ada"),
    "darwin": (PurePosixPath, ("bin", "python"), "/Users/ada"),
    "linux": (PurePosixPath, ("bin", "python"), "/home/ada"),
}


class PathResolutionTests(unittest.TestCase):
    def test_venv_layout_per_platform(self):
        for plat, (pure, tail, home) in PLATFORMS.items():
            with self.subTest(platform=plat), mock.patch.object(sys, "platform", plat):
                py = cad_env.venv_python(cad_env.default_venv(home))
                self.assertIsInstance(py, pure)
                self.assertEqual(py.parts[-2:], tail)
                self.assertEqual(py.parts[-4:-2], (".engineer-anything", "venv"))
                legacy = cad_env.venv_python(cad_env.LEGACY_VENV)
                self.assertIn("hardware-engineering-venv", legacy.parts)
                self.assertEqual(legacy.parts[-2:], tail)

    def test_candidate_order_and_env_override(self):
        for plat, (pure, tail, home) in PLATFORMS.items():
            with self.subTest(platform=plat), mock.patch.object(sys, "platform", plat):
                env = {"HARDWARE_CAD_PYTHON": "/opt/custom/python"}
                rows = cad_env.cad_python_candidates(environ=env, home=home, executable="/usr/bin/python3")
                self.assertEqual([s for s, _ in rows],
                                 ["env:HARDWARE_CAD_PYTHON", "default-venv", "legacy-venv", "sys.executable"])
                self.assertEqual(rows[0][1], "/opt/custom/python")
                self.assertEqual(pure(rows[1][1]).parts[-2:], tail)
                no_env = cad_env.cad_python_candidates(environ={}, home=home, executable="/usr/bin/python3")
                self.assertEqual(no_env[0][0], "default-venv")

    def test_resolution_prefers_first_existing_with_modules(self):
        home = "/home/ada"
        default = str(cad_env.venv_python(cad_env.default_venv(home, "linux"), "linux"))
        legacy = str(cad_env.venv_python(cad_env.LEGACY_VENV, "linux"))

        # Default venv exists and imports -> chosen
        res = cad_env.resolve_cad_python(("build123d",), environ={}, platform="linux", home=home,
                                         executable="/usr/bin/python3", exists=lambda p: True,
                                         probe=lambda p, m: True)
        self.assertEqual((res["source"], res["python"]), ("default-venv", default))

        # Default venv broken (cannot import) -> legacy venv
        res = cad_env.resolve_cad_python(("build123d",), environ={}, platform="linux", home=home,
                                         executable="/usr/bin/python3", exists=lambda p: True,
                                         probe=lambda p, m: p == legacy)
        self.assertEqual(res["python"], legacy)

        # Nothing on disk -> sys.executable fallback
        res = cad_env.resolve_cad_python(("build123d",), environ={}, platform="win32", home=r"C:\Users\ada",
                                         executable=r"C:\Python315\python.exe", exists=lambda p: False,
                                         probe=lambda p, m: False)
        self.assertEqual((res["source"], res["python"]), ("sys.executable", r"C:\Python315\python.exe"))

        # Explicit HARDWARE_CAD_PYTHON is honoured even if the probe would fail
        res = cad_env.resolve_cad_python(("build123d",), environ={"HARDWARE_CAD_PYTHON": "/x/python"},
                                         platform="darwin", home="/Users/ada", executable="/usr/bin/python3",
                                         exists=lambda p: True, probe=lambda p, m: False)
        self.assertEqual(res["python"], "/x/python")

    def test_env_var_command(self):
        self.assertTrue(cad_env.env_var_command(r"C:\v\python.exe", "win32").startswith("setx HARDWARE_CAD_PYTHON"))
        self.assertTrue(cad_env.env_var_command("/v/bin/python", "linux").startswith("export HARDWARE_CAD_PYTHON="))

    def test_query_distributions_runs_in_target_interpreter(self):
        res = cad_env.query_distributions(sys.executable, ["pip", "definitely-not-installed-xyz"])
        self.assertIsNone(res["error"])
        self.assertEqual(res["python_version"].split(".")[:2], [str(v) for v in sys.version_info[:2]])
        self.assertIsNone(res["versions"]["definitely-not-installed-xyz"])
        missing = cad_env.query_distributions("/nonexistent/python", ["pip"])
        self.assertIsNotNone(missing["error"])
        self.assertIsNone(missing["versions"]["pip"])


class SetupCommandTests(unittest.TestCase):
    def run_eng(self, *args):
        proc = subprocess.run([sys.executable, str(ENG), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_setup_dry_run_plans_pinned_install(self):
        out = self.run_eng("setup", "--profile", "sim", "--venv", str(SKILL_DIR / "nonexistent-venv-for-test"))
        self.assertFalse(out["applied"])
        self.assertEqual(out["python_version_target"], "3.12")
        self.assertTrue(all("==" in p for p in out["packages"]))
        names = {p.split("==")[0] for p in out["packages"]}
        self.assertTrue({"gmsh", "scipy", "shapely", "networkx"} <= names)
        self.assertTrue(out["steps"], "dry-run must list the commands it would run")
        self.assertIn("HARDWARE_CAD_PYTHON", out["env_var_command"])
        self.assertFalse((SKILL_DIR / "nonexistent-venv-for-test").exists())

    def test_requirements_are_fully_pinned_and_include_new_packages(self):
        sys.path.insert(0, str(SKILL_DIR / "scripts"))
        import engineer
        pins = engineer.parse_requirements()
        for name in ("build123d", "shapely", "gmsh", "networkx", "trimesh", "scipy"):
            self.assertIn(name, pins)

    def test_doctor_reports_resolved_interpreter(self):
        doc = self.run_eng("doctor")
        self.assertIn("cad_python", doc)
        self.assertIn(doc["cad_python"]["source"], {"env:HARDWARE_CAD_PYTHON", "default-venv", "legacy-venv", "sys.executable"})
        self.assertIn("fea", doc["discipline_readiness"]["engineering-simulation"]["present_capabilities"].keys()
                      | set(doc["discipline_readiness"]["engineering-simulation"]["missing_capabilities"]))


if __name__ == "__main__":
    unittest.main()

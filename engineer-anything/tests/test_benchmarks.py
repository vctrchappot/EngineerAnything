"""End-to-end integration test executing all 15 EngineerAnything benchmarks (as far as local images allow)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
RUN_BENCH = SKILL_DIR / "benchmarks" / "run.py"


def _has_cad_env():
    for cand in (sys.executable, "/tmp/hardware-engineering-venv/bin/python"):
        if Path(cand).exists():
            p = subprocess.run(
                [cand, "-c", "import build123d, trimesh, matplotlib, pygltflib, ezdxf"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if p.returncode == 0:
                return True
    return False


def _docker_mode():
    docker = shutil.which("docker")
    if not docker:
        return "none"
    for img, mode in (("engineer-anything-studio:debian13", "studio"), ("hardware-engineering-bench:debian13", "bench")):
        p = subprocess.run([docker, "image", "inspect", img], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if p.returncode == 0:
            return mode
    return "none"


def _has_firmware_image():
    docker = shutil.which("docker")
    return bool(docker) and subprocess.run(
        [docker, "image", "inspect", "engineer-anything-firmware:debian13"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


class BenchmarkIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(_has_cad_env(), "CAD/CGI Python environment not present")
    def test_end_to_end_benchmarks(self):
        with tempfile.TemporaryDirectory(prefix="ea-bench-test-") as tmp:
            # EA_BENCH_OUTPUT keeps the evidence (CI uploads it as an artifact)
            out_dir = Path(os.environ.get("EA_BENCH_OUTPUT") or Path(tmp) / "out")
            mode = _docker_mode()
            cmd = [sys.executable, str(RUN_BENCH), "--output", str(out_dir), "--skip-repro"]
            if mode == "none":
                cmd.append("--no-docker")
                expected = [
                    "fdm-bracket", "sla-relief", "image-plate", "cgi-fighter-jet",
                    "cnc-mounting-plate", "embedded-control-system",
                    "rugged-lora-enclosure", "aerodynamic-fan-duct",
                    "carbon-drone-chassis", "rust-safety-actuator",
                ]
            elif mode == "bench":
                expected = [
                    "fdm-bracket", "sla-relief", "image-plate", "pcb-divider",
                    "hybrid-enclosure", "cgi-fighter-jet", "cnc-mounting-plate",
                    "embedded-control-system", "rugged-lora-enclosure", "aerodynamic-fan-duct",
                    "carbon-drone-chassis", "rust-safety-actuator",
                ]
                for b in expected:
                    cmd.extend(["--bench", b])
            else:
                expected = [
                    "fdm-bracket", "sla-relief", "image-plate", "pcb-divider",
                    "hybrid-enclosure", "cgi-fighter-jet", "cnc-mounting-plate",
                    "embedded-control-system", "rugged-lora-enclosure", "aerodynamic-fan-duct",
                    "fea-3d-bracket", "studio-spice-blender",
                    "carbon-drone-chassis", "rust-safety-actuator",
                ]
                if _has_firmware_image():
                    expected.append("mcu-env-node")
                for b in expected:
                    cmd.extend(["--bench", b])

            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(proc.returncode, 0, f"Benchmark runner failed:\n{proc.stderr}\n{proc.stdout}")
            summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["benchmarks_passed"], expected)
            for name in expected:
                entry = summary["results"][name]
                self.assertEqual(entry["validation"]["structural_check"], "pass")
                self.assertEqual(entry["manifest_verify"]["manifest_check"], "pass")


if __name__ == "__main__":
    unittest.main()

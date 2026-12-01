"""End-to-end integration test executing all 10 EngineerAnything benchmarks."""
import json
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


def _has_bench_docker():
    docker = shutil.which("docker")
    if not docker:
        return False
    p = subprocess.run(
        [docker, "image", "inspect", "hardware-engineering-bench:debian13"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return p.returncode == 0


class BenchmarkIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(_has_cad_env(), "CAD/CGI Python environment not present")
    def test_end_to_end_benchmarks(self):
        with tempfile.TemporaryDirectory(prefix="ea-bench-test-") as tmp:
            out_dir = Path(tmp) / "out"
            cmd = [sys.executable, str(RUN_BENCH), "--output", str(out_dir), "--skip-repro"]
            full = _has_bench_docker()
            if not full:
                cmd.append("--no-docker")
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(proc.returncode, 0, f"Benchmark runner failed:\n{proc.stderr}\n{proc.stdout}")
            summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
            expected = (
                [
                    "fdm-bracket", "sla-relief", "image-plate", "pcb-divider",
                    "hybrid-enclosure", "cgi-fighter-jet", "cnc-mounting-plate",
                    "embedded-control-system", "rugged-lora-enclosure", "aerodynamic-fan-duct",
                ]
                if full else
                [
                    "fdm-bracket", "sla-relief", "image-plate", "cgi-fighter-jet",
                    "cnc-mounting-plate", "embedded-control-system",
                    "rugged-lora-enclosure", "aerodynamic-fan-duct",
                ]
            )
            self.assertEqual(summary["benchmarks_passed"], expected)
            for name in expected:
                entry = summary["results"][name]
                self.assertEqual(entry["validation"]["structural_check"], "pass")
                self.assertEqual(entry["manifest_verify"]["manifest_check"], "pass")


if __name__ == "__main__":
    unittest.main()

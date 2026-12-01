"""Unit tests for scripts/checks.py deterministic engineering checks."""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
CHECKS = SKILL_DIR / "scripts" / "checks.py"


def run_checks(*args, expect_code=0):
    proc = subprocess.run(
        [sys.executable, str(CHECKS), *map(str, args)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if proc.returncode != expect_code:
        raise AssertionError(
            f"Expected exit {expect_code}, got {proc.returncode}\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
        )
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def make_gray_png(width, height, pixels):
    """Build a valid 8-bit grayscale PNG from a 2D list of 0..255 pixel values."""
    def chunk(ctype, payload):
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I4s", len(payload), ctype) + payload + struct.pack(">I", crc)

    raw = bytearray()
    for row in pixels:
        raw.append(0)  # Filter None
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )


def write_sl1(path, layers):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("config.ini", f"layerHeight = 0.05\nnumFast = {len(layers)}\nnumSlow = 0\nusedMaterial = 0.5\nprintTime = 100\n")
        for idx, grid in enumerate(layers):
            h, w = len(grid), len(grid[0])
            zf.writestr(f"layer_{idx:04d}.png", make_gray_png(w, h, grid))


class ChecksTests(unittest.TestCase):
    def test_tolerance_stackup(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "tol.json"
            spec.write_text(json.dumps({
                "name": "slot_fit",
                "units": "mm",
                "min_clearance": 0.2,
                "contributors": [
                    {"name": "slot", "sign": 1, "nominal": 10.6, "plus": 0.1, "minus": 0.1},
                    {"name": "tab", "sign": -1, "nominal": 10.0, "plus": 0.1, "minus": 0.1},
                ],
            }), encoding="utf-8")
            out = run_checks("tolerance", spec, expect_code=0)
            self.assertAlmostEqual(out["worst_case_min"], 0.4)
            self.assertTrue(out["worst_case_pass"])

            # Tighten requirement to force worst-case fail
            spec.write_text(json.dumps({
                "name": "slot_fit_tight",
                "min_clearance": 0.5,
                "contributors": [
                    {"name": "slot", "sign": 1, "nominal": 10.6, "plus": 0.1, "minus": 0.1},
                    {"name": "tab", "sign": -1, "nominal": 10.0, "plus": 0.1, "minus": 0.1},
                ],
            }), encoding="utf-8")
            out2 = run_checks("tolerance", spec, expect_code=2)
            self.assertFalse(out2["worst_case_pass"])

    def test_circuit_divider_and_derating(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "cir.json"
            spec.write_text(json.dumps({
                "vin_v": 10.0, "r1_ohm": 10000, "r2_ohm": 10000,
                "resistor_tolerance_pct": 1.0, "resistor_rated_w": 0.25,
                "expected_vout_v": 5.0, "vout_tolerance_v": 0.1,
            }), encoding="utf-8")
            out = run_checks("circuit", spec, expect_code=0)
            self.assertTrue(out["pass"])
            self.assertAlmostEqual(out["vout_nominal_v"], 5.0)
            self.assertAlmostEqual(out["thevenin_impedance_ohm"], 5000.0)

            # Overload small resistor -> derating failure
            spec.write_text(json.dumps({
                "vin_v": 24.0, "r1_ohm": 100, "r2_ohm": 100,
                "resistor_tolerance_pct": 1.0, "resistor_rated_w": 0.25,
            }), encoding="utf-8")
            out2 = run_checks("circuit", spec, expect_code=2)
            self.assertFalse(out2["derating_pass"])

    def test_kicad_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            erc = t / "erc.json"
            drc = t / "drc.json"
            xml = t / "net.xml"
            exp = t / "exp.json"
            erc.write_text(json.dumps({"sheets": [{"violations": []}]}), encoding="utf-8")
            drc.write_text(json.dumps({"violations": [], "unconnected_items": [], "schematic_parity": []}), encoding="utf-8")
            xml.write_text('<export><nets><net name="/A"><node ref="R1" pin="1"/><node ref="J1" pin="1"/></net></nets></export>', encoding="utf-8")
            exp.write_text(json.dumps({"/A": ["J1:1", "R1:1"]}), encoding="utf-8")
            out = run_checks("kicad-audit", "--erc", erc, "--drc", drc, "--netlist", xml, "--expected-nets", exp, expect_code=0)
            self.assertTrue(out["pass"])

            # Introduce DRC unconnected item -> exit 2
            drc.write_text(json.dumps({"violations": [], "unconnected_items": [{"type": "unconnected"}], "schematic_parity": []}), encoding="utf-8")
            out2 = run_checks("kicad-audit", "--drc", drc, expect_code=2)
            self.assertFalse(out2["drc"]["pass"])

    def test_gcode_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            g = Path(tmp) / "part.gcode"
            g.write_text(
                "; generated by PrusaSlicer 2.9.2\n"
                "; filament used [mm] = 100.5\n"
                ";LAYER_CHANGE\nG1 Z0.2\nG1 X10 Y10 E0.5\n"
                ";LAYER_CHANGE\nG1 Z0.4\nG1 X20 Y10 E0.5\n",
                encoding="utf-8",
            )
            out = run_checks("gcode-audit", g, "--min-layers", "2", expect_code=0)
            self.assertEqual(out["layer_count"], 2)
            self.assertAlmostEqual(out["z_max_mm"], 0.4)
            self.assertTrue(out["pass"])

    def test_sla_audit_valid_island_and_cavity_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Valid solid stepped stack: 6x6 base then 4x4 top centered -> pass
            solid_base = [[255 if 2 <= x < 8 and 2 <= y < 8 else 0 for x in range(10)] for y in range(10)]
            solid_top = [[255 if 3 <= x < 7 and 3 <= y < 7 else 0 for x in range(10)] for y in range(10)]
            sl1_ok = t / "ok.sl1"
            write_sl1(sl1_ok, [solid_base, solid_top])
            out_ok = run_checks("sla-audit", sl1_ok, expect_code=0)
            self.assertTrue(out_ok["pass"])
            self.assertEqual(out_ok["unsupported_island_layers"], [])
            self.assertEqual(out_ok["enclosed_cavity_layers"], [])

            # 2. Unsupported floating island on layer 1 (disjoint from layer 0) -> fail
            island = [[255 if 8 <= x < 10 and 8 <= y < 10 else 0 for x in range(10)] for y in range(10)]
            layer1_with_island = [
                [max(solid_top[y][x], island[y][x]) for x in range(10)]
                for y in range(10)
            ]
            sl1_island = t / "island.sl1"
            write_sl1(sl1_island, [solid_base, layer1_with_island])
            out_isl = run_checks("sla-audit", sl1_island, expect_code=2)
            self.assertFalse(out_isl["pass"])
            self.assertEqual(len(out_isl["unsupported_island_layers"]), 1)

            # 3. Enclosed hollow suction cavity (ring with unvented dark center) -> fail
            ring = [
                [255 if (2 <= x < 8 and 2 <= y < 8 and not (4 <= x < 6 and 4 <= y < 6)) else 0 for x in range(10)]
                for y in range(10)
            ]
            sl1_cav = t / "cavity.sl1"
            write_sl1(sl1_cav, [solid_base, ring])
            out_cav = run_checks("sla-audit", sl1_cav, expect_code=2)
            self.assertFalse(out_cav["pass"])
            self.assertEqual(len(out_cav["enclosed_cavity_layers"]), 1)
            self.assertEqual(out_cav["enclosed_cavity_layers"][0]["enclosed_pixels"], 4)


if __name__ == "__main__":
    unittest.main()

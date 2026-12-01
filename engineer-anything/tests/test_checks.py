"""Unit tests for all 9 deterministic auditors in scripts/checks.py."""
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
    def chunk(ctype, payload):
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I4s", len(payload), ctype) + payload + struct.pack(">I", crc)

    raw = bytearray()
    for row in pixels:
        raw.append(0)
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


def write_sl1(path, layers):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("config.ini", f"layerHeight = 0.05\nnumFast = {len(layers)}\nnumSlow = 0\nusedMaterial = 0.5\nprintTime = 100\n")
        for idx, grid in enumerate(layers):
            zf.writestr(f"layer_{idx:04d}.png", make_gray_png(len(grid[0]), len(grid), grid))


def write_minimal_glb(path, with_uvs=True):
    """Create a valid minimal binary glTF 2.0 triangle mesh with pure stdlib."""
    gltf = {
        "asset": {"version": "2.0", "generator": "unit-test"},
        "nodes": [{"name": "tri", "mesh": 0}],
        "materials": [{"name": "test_pbr"}],
        "accessors": [
            {"count": 3, "min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]},
            {"count": 3},
            {"count": 3},
        ],
        "meshes": [{
            "name": "tri",
            "primitives": [{
                "attributes": {"POSITION": 0, "NORMAL": 1, **({"TEXCOORD_0": 2} if with_uvs else {})},
                "material": 0,
                "mode": 4,
            }],
        }],
    }
    jbytes = json.dumps(gltf).encode("utf-8")
    while len(jbytes) % 4 != 0:
        jbytes += b" "
    bin_bytes = b"\x00" * 16
    total = 12 + 8 + len(jbytes) + 8 + len(bin_bytes)
    data = (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<II", len(jbytes), 0x4E4F534A) + jbytes
        + struct.pack("<II", len(bin_bytes), 0x004E4942) + bin_bytes
    )
    Path(path).write_bytes(data)


class ChecksTests(unittest.TestCase):
    def test_tolerance_stackup(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "tol.json"
            spec.write_text(json.dumps({
                "name": "slot_fit", "units": "mm", "min_clearance": 0.2,
                "contributors": [
                    {"name": "slot", "sign": 1, "nominal": 10.6, "plus": 0.1, "minus": 0.1},
                    {"name": "tab", "sign": -1, "nominal": 10.0, "plus": 0.1, "minus": 0.1},
                ],
            }), encoding="utf-8")
            out = run_checks("tolerance", spec, expect_code=0)
            self.assertAlmostEqual(out["worst_case_min"], 0.4)

    def test_structural_beam_pass_and_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "beam.json"
            spec.write_text(json.dumps({
                "support_type": "cantilever_end_load",
                "length_mm": 80, "width_mm": 32, "thickness_mm": 6,
                "load_n": 150, "modulus_gpa": 68.9, "yield_mpa": 276,
                "min_safety_factor": 2.0, "max_deflection_mm": 1.0,
            }), encoding="utf-8")
            out = run_checks("structural", spec, expect_code=0)
            self.assertTrue(out["pass"])
            self.assertGreater(out["safety_factor"], 4.0)

            # Overload -> fail with exit 2
            spec.write_text(json.dumps({
                "support_type": "cantilever_end_load",
                "length_mm": 200, "width_mm": 10, "thickness_mm": 3,
                "load_n": 500, "modulus_gpa": 68.9, "yield_mpa": 276,
                "min_safety_factor": 2.0,
            }), encoding="utf-8")
            out2 = run_checks("structural", spec, expect_code=2)
            self.assertFalse(out2["safety_factor_pass"])

    def test_thermal_network_pass_and_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "therm.json"
            spec.write_text(json.dumps({
                "power_w": 10.0, "ambient_c": 40.0,
                "r_jc_c_per_w": 1.5, "r_cs_c_per_w": 0.5, "r_sa_c_per_w": 4.0,
                "t_j_max_c": 150.0, "min_margin_c": 20.0,
            }), encoding="utf-8")
            out = run_checks("thermal", spec, expect_code=0)
            self.assertAlmostEqual(out["junction_temp_c"], 100.0)
            self.assertAlmostEqual(out["margin_c"], 50.0)

            spec.write_text(json.dumps({
                "power_w": 25.0, "ambient_c": 50.0,
                "r_jc_c_per_w": 1.5, "r_cs_c_per_w": 0.5, "r_sa_c_per_w": 4.0,
                "t_j_max_c": 150.0, "min_margin_c": 20.0,
            }), encoding="utf-8")
            out2 = run_checks("thermal", spec, expect_code=2)
            self.assertFalse(out2["pass"])

    def test_control_sim_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "pid.json"
            spec.write_text(json.dumps({
                "dt_s": 0.05, "duration_s": 15.0,
                "initial_value": 25.0, "setpoint": 65.0,
                "kp": 2.2, "ki": 0.8, "kd": 0.05,
                "plant_gain": 0.8, "plant_tau_s": 2.5,
                "u_min": 0.0, "u_max": 100.0,
                "max_overshoot_pct": 5.0, "max_steady_state_error": 0.5, "max_settling_s": 8.0,
            }), encoding="utf-8")
            out = run_checks("control-sim", spec, expect_code=0)
            self.assertTrue(out["pass"])
            self.assertLess(out["steady_state_error"], 0.5)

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

    def test_kicad_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            erc, drc, xml, exp = t / "erc.json", t / "drc.json", t / "net.xml", t / "exp.json"
            erc.write_text(json.dumps({"sheets": [{"violations": []}]}), encoding="utf-8")
            drc.write_text(json.dumps({"violations": [], "unconnected_items": [], "schematic_parity": []}), encoding="utf-8")
            xml.write_text('<export><nets><net name="/A"><node ref="R1" pin="1"/><node ref="J1" pin="1"/></net></nets></export>', encoding="utf-8")
            exp.write_text(json.dumps({"/A": ["J1:1", "R1:1"]}), encoding="utf-8")
            out = run_checks("kicad-audit", "--erc", erc, "--drc", drc, "--netlist", xml, "--expected-nets", exp, expect_code=0)
            self.assertTrue(out["pass"])

    def test_gcode_and_sla_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            g = t / "part.gcode"
            g.write_text(";LAYER_CHANGE\nG1 Z0.2\nG1 X10 E0.5\n;LAYER_CHANGE\nG1 Z0.4\nG1 X20 E0.5\n", encoding="utf-8")
            self.assertTrue(run_checks("gcode-audit", g, "--min-layers", "2", expect_code=0)["pass"])

            solid_base = [[255 if 2 <= x < 8 and 2 <= y < 8 else 0 for x in range(10)] for y in range(10)]
            solid_top = [[255 if 3 <= x < 7 and 3 <= y < 7 else 0 for x in range(10)] for y in range(10)]
            write_sl1(t / "ok.sl1", [solid_base, solid_top])
            self.assertTrue(run_checks("sla-audit", t / "ok.sl1", expect_code=0)["pass"])

            ring = [[255 if (2 <= x < 8 and 2 <= y < 8 and not (4 <= x < 6 and 4 <= y < 6)) else 0 for x in range(10)] for y in range(10)]
            write_sl1(t / "cav.sl1", [solid_base, ring])
            self.assertFalse(run_checks("sla-audit", t / "cav.sl1", expect_code=2)["pass"])

    def test_asset_audit_glb_and_obj(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb_ok = t / "ok.glb"
            write_minimal_glb(glb_ok, with_uvs=True)
            out = run_checks("asset-audit", glb_ok, "--max-triangles", "10", expect_code=0)
            self.assertTrue(out["pass"])
            self.assertEqual(out["triangle_count"], 1)

            glb_no_uv = t / "nouv.glb"
            write_minimal_glb(glb_no_uv, with_uvs=False)
            out2 = run_checks("asset-audit", glb_no_uv, expect_code=2)
            self.assertFalse(out2["has_uvs"])

            obj = t / "box.obj"
            obj.write_text(
                "o mesh\nusemtl mat1\nv 0 0 0\nv 1 0 0\nv 1 1 1\nvt 0 0\nvt 1 0\nvt 1 1\nvn 0 0 1\nf 1/1/1 2/2/1 3/3/1\n",
                encoding="utf-8",
            )
            out3 = run_checks("asset-audit", obj, expect_code=0)
            self.assertTrue(out3["pass"])


if __name__ == "__main__":
    unittest.main()

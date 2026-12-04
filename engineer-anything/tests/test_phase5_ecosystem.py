"""Phase-5 Ecosystem Expansion, Capability Architecture, Semantic EDA, ICD, HIL & Security Gate Tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
BENCH_DIR = SKILL_DIR / "benchmarks"

for d in (SCRIPTS_DIR, SCRIPTS_DIR / "eda", SCRIPTS_DIR / "adapters"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import ecosystem_pipeline as eco_pipe  # noqa: E402
import eval_ecosystem  # noqa: E402
import hil_link  # noqa: E402
import icd_check  # noqa: E402
import pcb_review  # noqa: E402
import sch_audit  # noqa: E402

SAMPLE_KICAD_SCH = """(kicad_sch
  (version 20250114)
  (generator "eeschema")
  (lib_symbols
    (symbol "Device:R"
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "~") (number "1"))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "~") (number "2"))
      )
    )
    (symbol "Device:C"
      (symbol "C_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "~") (number "1"))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "~") (number "2"))
      )
    )
    (symbol "Device:Crystal"
      (symbol "Crystal_1_1"
        (pin passive line (at -5.08 0 0) (length 2.54) (name "1") (number "1"))
        (pin passive line (at 5.08 0 180) (length 2.54) (name "2") (number "2"))
      )
    )
    (symbol "power:GND"
      (symbol "GND_0_1"
        (pin power_in line (at 0 0 270) (length 0) (name "GND") (number "1"))
      )
    )
  )
  (symbol (lib_id "Device:R") (at 100 100 0)
    (property "Reference" "R1")
    (property "Value" "10k")
    (property "Footprint" "Resistor_SMD:R_0603_1608Metric")
  )
  (symbol (lib_id "Device:C") (at 120 100 0)
    (property "Reference" "C1")
    (property "Value" "10nF")
    (property "Footprint" "Capacitor_SMD:C_0603_1608Metric")
  )
  (symbol (lib_id "Device:Crystal") (at 150 100 0)
    (property "Reference" "Y1")
    (property "Value" "16MHz")
    (property "Footprint" "Crystal:Crystal_SMD_3225")
  )
  (symbol (lib_id "power:GND") (at 120 103.81 0)
    (property "Reference" "#PWR01")
    (property "Value" "GND")
  )
  (wire (pts (xy 100 103.81) (xy 120 96.19)))
  (label "VIN" (at 100 96.19 0))
  (label "VFILT" (at 120 96.19 0))
  (label "XTAL_IN" (at 144.92 100 0))
  (label "XTAL_OUT" (at 155.08 100 0))
)
"""


class CapabilityRuntimeTests(unittest.TestCase):
    def test_registry_integrity_and_dag(self):
        res = cap_rt.validate_registry()
        self.assertTrue(res["valid"], res["errors"])
        self.assertGreaterEqual(res["capability_count"], 35)
        self.assertEqual(len(res["disciplines_covered"]), 10)

    def test_engineer_cli_capabilities_and_route(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "engineer.py"), "capabilities", "--discipline", "pcb-electronics"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
        )
        data = json.loads(proc.stdout)
        ids = {c["id"] for c in data["capabilities"]}
        self.assertIn("eda.schematic.semantic-audit", ids)
        self.assertIn("eda.pcb.dfm-review", ids)

        proc2 = subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "engineer.py"),
                "route", "Design a 4-layer USB-C KiCad PCB with waterproof PETG enclosure",
                "--budget-tokens", "5000",
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
        )
        routed = json.loads(proc2.stdout)
        self.assertEqual(set(routed["active_skills"]), {"pcb-electronics", "parametric-cad", "additive-manufacturing"})
        self.assertTrue(routed["cross_disciplinary"])
        self.assertIn("sys.icd.validate", [c["id"] for c in routed["capabilities"]])
        self.assertLessEqual(routed["progressive_disclosure"]["estimated_tokens"], 5000)

    def test_fallback_substitution_when_primary_unavailable(self):
        reg = cap_rt.load_registry()
        cap_map = {c["id"]: c for c in reg["capabilities"]}
        empty_env = {"python_environments": {}, "packages": {}, "binaries": {"python3": sys.executable}, "docker_images": []}
        res = cap_rt.resolve_with_fallback("sim.fea.3d-linear", cap_map, empty_env)
        self.assertTrue(res["fallback_used"])
        self.assertEqual(res["selected_id"], "sim.structural.beam")
        self.assertIn("substituted", res["degradation_note"])

    def test_adapter_contract_validation(self):
        good = cap_rt.make_adapter_result("sys.icd.validate", True, {"ok": 1}, [])
        self.assertTrue(cap_rt.validate_adapter_result(good))
        with self.assertRaises(ValueError):
            cap_rt.validate_adapter_result({"schema": "wrong"})


class SemanticSchematicAuditTests(unittest.TestCase):
    def test_si_value_parser(self):
        self.assertAlmostEqual(sch_audit.parse_si_value("4.7k", "R"), 4700.0)
        self.assertAlmostEqual(sch_audit.parse_si_value("4k7", "R"), 4700.0)
        self.assertAlmostEqual(sch_audit.parse_si_value("5.1k 1%", "R"), 5100.0)
        self.assertAlmostEqual(sch_audit.parse_si_value("100nF", "C"), 1e-7)
        self.assertAlmostEqual(sch_audit.parse_si_value("22pF", "C"), 2.2e-11)

    def test_real_mcu_node_passes_with_mpns(self):
        res = sch_audit.audit_schematic(BENCH_DIR / "mcu_node" / "design.json", require_mpn=True)
        self.assertTrue(res["pass"], res["findings"])
        self.assertEqual(len(res["metrics"]["usb_c_checks"]), 2)
        self.assertEqual(len(res["metrics"]["i2c_buses"]), 2)

    def test_kicad_sch_sexpr_rc_filter_and_missing_crystal_caps(self):
        with tempfile.TemporaryDirectory() as tmp:
            sch_path = Path(tmp) / "filter_xtal.kicad_sch"
            sch_path.write_text(SAMPLE_KICAD_SCH, encoding="utf-8")
            res = sch_audit.audit_schematic(sch_path)
            cap_rt.validate_adapter_result(res)
            self.assertTrue(res["pass"])  # missing crystal load caps is warn, not block
            rc = res["metrics"]["rc_filters"]
            self.assertEqual(len(rc), 1)
            # 1 / (2*pi*10k*10nF) = 1591.549 Hz
            self.assertAlmostEqual(rc[0]["cutoff_hz"], 1591.55, delta=1.0)
            self.assertTrue(any(f["id"] == "SCH-XTAL-001" for f in res["findings"]))


class PcbReviewV2Tests(unittest.TestCase):
    def test_fab_profiles_regimes_and_ampacity(self):
        self.assertGreater(pcb_review.ipc2221_ampacity_a(2.0, copper_oz=2.0, temp_rise_c=10.0), 4.0)
        with tempfile.TemporaryDirectory() as tmp:
            pcb = Path(tmp) / "board.kicad_pcb"
            pcb.write_text(
                '(kicad_pcb (version 20241229)\n'
                '  (layers (0 "F.Cu" signal) (31 "B.Cu" signal))\n'
                '  (net 0 "") (net 1 "GND") (net 2 "PWR")\n'
                '  (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))\n'
                '  (segment (start 2 5) (end 38 5) (width 0.25) (layer "F.Cu") (net 2))\n'
                '  (via (at 10 10) (size 0.45) (drill 0.35) (layers "F.Cu" "B.Cu") (net 1))\n'
                ')\n',
                encoding="utf-8",
            )
            # Annular ring = (0.45 - 0.35)/2 = 0.05 mm < 0.075 mm -> must block!
            r1 = pcb_review.audit_pcb(pcb, fab_profile="jlcpcb-2l", regime="standard")
            self.assertFalse(r1["pass"])
            self.assertTrue(any(f["id"] == "PCB-DFM-004" for f in r1["findings"]))

            # RF regime without GND zone -> must block!
            r2 = pcb_review.audit_pcb(pcb, fab_profile="jlcpcb-2l", regime="rf-lowpower")
            self.assertFalse(r2["pass"])
            self.assertTrue(any(f["id"] == "PCB-RF-001" for f in r2["findings"]))

            # Expected 5A on 0.25mm 1oz trace -> must block!
            r3 = pcb_review.audit_pcb(pcb, expected_current_a=5.0)
            self.assertFalse(r3["pass"])
            self.assertTrue(any(f["id"] == "PCB-REGIME-001" for f in r3["findings"]))


class IcdCheckTests(unittest.TestCase):
    def test_placeholder_blocked_in_digital_allowed_warn_in_draft(self):
        template_icd = SKILL_DIR / "assets" / "project" / "interfaces.json"
        r_draft = icd_check.validate_icd(template_icd, stage="draft")
        self.assertTrue(r_draft["pass"])
        r_digital = icd_check.validate_icd(template_icd, stage="digital")
        self.assertFalse(r_digital["pass"])
        self.assertTrue(any(f["id"] == "ICD-FRAME-003" for f in r_digital["findings"]))

    def test_watchdog_ratio_and_level_shifter_exemption(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "icd.json"
            p.write_text(json.dumps({
                "units": "mm",
                "frame": {"origin": "Center", "axes": "X right Y fwd Z up", "handedness": "right"},
                "electrical": {
                    "buses": [{
                        "name": "I2C1", "type": "i2c", "voltage_v": 5.0,
                        "devices": [{"id": "U2", "address": "0x44", "max_v": 3.3, "level_shifter": True}],
                    }],
                },
                "software": {"protocols": [{"name": "ctrl", "heartbeat_ms": 500, "watchdog_timeout_ms": 600}]},
            }), encoding="utf-8")
            res = icd_check.validate_icd(p, stage="digital")
            self.assertFalse(res["pass"])
            ids = {f["id"] for f in res["findings"]}
            self.assertNotIn("ICD-ELEC-002", ids)  # level_shifter=True exempts voltage mismatch
            self.assertIn("ICD-SW-001", ids)       # watchdog < 2*heartbeat blocks


class HilLinkTests(unittest.TestCase):
    def test_preflight_log_capture_and_authorization_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fw = root / "firmware.elf"
            fw.write_bytes(b"\x7fELF" + b"\x00" * 1020)

            pre = hil_link.preflight_firmware(fw, "STM32F411CEUx", max_bytes=2048)
            self.assertTrue(pre["pass"])
            pre_over = hil_link.preflight_firmware(fw, "STM32F411CEUx", max_bytes=512)
            self.assertFalse(pre_over["pass"])

            log_f = root / "uart.log"
            log_f.write_text("BOOT EA-ENV-01 OK\nTEMP_C=23.45 RH=48.1\n", encoding="utf-8")
            spec_f = root / "spec.json"
            spec_f.write_text(json.dumps({
                "must_contain": ["BOOT EA-ENV-01 OK"],
                "must_not_contain": ["HARDFAULT", "WDT_RESET"],
                "numeric_bounds": [{"name": "temp_c", "regex": r"TEMP_C=([0-9.]+)", "min": 15.0, "max": 35.0}],
            }), encoding="utf-8")
            r_log = hil_link.verify_log_assertions(log_f, spec_f)
            self.assertTrue(r_log["pass"])

            cap_f = root / "i2c.csv"
            cap_f.write_text("time_s,address,rw,data,ack\n0.001,0x44,W,0xFD,1\n0.002,0x44,R,0x66,1\n", encoding="utf-8")
            r_cap = hil_link.verify_bus_capture(cap_f, protocol="i2c", expected_addresses=["0x44"])
            self.assertTrue(r_cap["pass"])

            # Unauthorized flash must be refused with exit 3 and write no log
            audit_log = root / "hil-actions.jsonl"
            code, r_refused = hil_link.gated_hardware_action("flash", "probe-rs", "STM32F411CEUx", fw, authorize="", dry_run=True, log_path=audit_log)
            self.assertEqual(code, 3)
            self.assertEqual(r_refused["status"], "refused")
            self.assertFalse(audit_log.exists())

            # Authorized dry-run passes and writes audit log
            code2, r_ok = hil_link.gated_hardware_action("flash", "probe-rs", "STM32F411CEUx", fw, authorize="Alice 2026-12-04 bench #1", dry_run=True, log_path=audit_log)
            self.assertEqual(code2, 0)
            self.assertTrue(r_ok["pass"])
            self.assertTrue(audit_log.is_file())
            self.assertIn("Alice 2026-12-04", audit_log.read_text(encoding="utf-8"))


class EcosystemPipelineAndBenchmarkTests(unittest.TestCase):
    def test_ecosystem_audit_dedup_and_license_gate(self):
        aud = eco_pipe.audit_ecosystem()
        self.assertTrue(aud["pass"], aud["findings"])

        known = eco_pipe.check_candidate(candidate_id="kicad-happy")
        self.assertTrue(known["already_known"])
        fresh = eco_pipe.check_candidate(candidate_id="brand-new-nonexistent-repo")
        self.assertFalse(fresh["already_known"])

        with tempfile.TemporaryDirectory() as tmp:
            rub = Path(tmp) / "bad_license.json"
            rub.write_text(json.dumps({
                "id": "src-avail-test",
                "license_policy": "source-available-no-code-reuse",
                "decision": "licensed-reuse",
                "scores": {k: 4 for k in ("capability", "engineering_depth", "reliability", "maturity", "interoperability", "maintenance", "license_compatibility", "security", "incremental_value")},
            }), encoding="utf-8")
            sc = eco_pipe.score_candidate(rub)
            self.assertFalse(sc["pass"])
            self.assertEqual(sc["metrics"]["recommended_strategy"], "knowledge-consolidation")

            clean_dir = Path(tmp) / "clean_mit"
            clean_dir.mkdir()
            (clean_dir / "LICENSE").write_text("MIT License\nPermission is hereby granted...", encoding="utf-8")
            (clean_dir / "tool.py").write_text("print('safe')\n", encoding="utf-8")
            scan_ok = eco_pipe.scan_untrusted(clean_dir)
            self.assertTrue(scan_ok["pass"])
            self.assertEqual(scan_ok["metrics"]["detected_license_policy"], "permissive")

    def test_full_ecosystem_benchmark_passes(self):
        res = eval_ecosystem.run_benchmark(probe_env=False)
        self.assertTrue(res["pass"])
        self.assertEqual(res["routing_comparison_26_prompts"]["v4_capability_router"]["f1"], 1.0)
        self.assertGreater(res["routing_comparison_26_prompts"]["delta"]["precision_gain"], 0.15)
        self.assertGreater(res["context_token_efficiency"]["avg_token_savings_pct"], 60.0)
        self.assertEqual(res["defect_detection_and_safety_gates"]["defect_detection_rate_tpr"], 1.0)
        self.assertEqual(res["defect_detection_and_safety_gates"]["false_positive_rate_fpr"], 0.0)


if __name__ == "__main__":
    unittest.main()

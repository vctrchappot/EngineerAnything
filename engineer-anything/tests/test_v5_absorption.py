"""EngineerAnything v5 Unit & Integration Tests: Absorbed Domains, Composition, MDO & Independent Benchmarks."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
DOMAINS_DIR = SCRIPTS_DIR / "domains"
COMP_DIR = SKILL_DIR / "assets" / "compositions"

for d in (SCRIPTS_DIR, DOMAINS_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import compose_runtime  # noqa: E402
import eval_v5_independent  # noqa: E402
import hdl_audit  # noqa: E402
import mdo_optimizer  # noqa: E402
import metrology_qa  # noqa: E402
import optics_imaging  # noqa: E402
import power_battery  # noqa: E402
import thermo_fluids  # noqa: E402


class PowerAndThermoTests(unittest.TestCase):
    def test_battery_pack_pass_and_sag_failure(self):
        ok = power_battery.analyze_battery_pack({
            "series_cells": 4, "parallel_cells": 2, "cell_capacity_ah": 3.0,
            "continuous_load_w": 36.0, "peak_load_w": 90.0, "system_min_v": 11.2, "min_runtime_h": 1.5,
        })
        self.assertTrue(ok["pass"])
        cap_rt.validate_adapter_result(ok)

        bad = power_battery.analyze_battery_pack({
            "series_cells": 4, "parallel_cells": 1, "cell_capacity_ah": 2.0,
            "cell_internal_resistance_mohm": 60.0, "continuous_load_w": 80.0, "peak_load_w": 180.0,
            "system_min_v": 11.5,
        })
        self.assertFalse(bad["pass"])
        fids = {f["id"] for f in bad["findings"]}
        self.assertIn("PWR-BAT-001", fids)
        self.assertIn("PWR-BAT-003", fids)

    def test_buck_converter_sizing_and_saturation_block(self):
        ok = power_battery.analyze_buck_converter({
            "vin_v": 24.0, "vout_v": 12.0, "iout_a": 4.0, "fsw_khz": 300.0,
            "inductance_uh": 22.0, "inductor_isat_a": 8.0,
        })
        self.assertTrue(ok["pass"])
        self.assertGreater(ok["metrics"]["efficiency_pct"], 90.0)

        sat = power_battery.analyze_buck_converter({
            "vin_v": 24.0, "vout_v": 12.0, "iout_a": 6.0, "fsw_khz": 200.0,
            "inductance_uh": 10.0, "inductor_isat_a": 6.5,
        })
        self.assertFalse(sat["pass"])
        self.assertTrue(any(f["id"] == "PWR-BUCK-001" for f in sat["findings"]))

    def test_duct_flow_and_heatsink_solvers(self):
        duct = thermo_fluids.analyze_duct_flow({
            "fluid": "air", "shape": "rectangular", "width_mm": 40.0, "height_mm": 20.0,
            "length_mm": 200.0, "flow_rate_cfm": 10.0, "minor_loss_k": 1.2, "max_pressure_drop_pa": 30.0,
        })
        self.assertTrue(duct["pass"])
        self.assertGreater(duct["metrics"]["reynolds_number"], 2000.0)

        hs = thermo_fluids.analyze_heatsink({
            "power_w": 12.0, "ambient_c": 30.0, "t_j_max_c": 110.0, "min_margin_c": 20.0,
            "base_width_mm": 50.0, "base_length_mm": 50.0, "fin_height_mm": 18.0,
            "fin_thickness_mm": 1.5, "fin_count": 10, "air_velocity_m_s": 1.5,
        })
        self.assertTrue(hs["pass"])
        self.assertGreater(hs["metrics"]["margin_c"], 20.0)


class OpticsMetrologyAndHdlTests(unittest.TestCase):
    def test_abcd_and_imaging_optics(self):
        tr = optics_imaging.trace_abcd({
            "elements": [{"type": "thin_lens", "focal_length_mm": 40.0}],
            "target_efl_mm": 40.0,
        })
        self.assertTrue(tr["pass"])
        self.assertAlmostEqual(tr["metrics"]["efl_mm"], 40.0, places=3)

        img = optics_imaging.analyze_imaging_system({
            "focal_length_mm": 16.0, "f_number": 4.0, "working_distance_mm": 250.0,
            "sensor_width_mm": 7.07, "sensor_height_mm": 5.30, "resolution_x_px": 2048, "resolution_y_px": 1536,
            "max_mm_per_px": 0.06, "min_fov_width_mm": 90.0,
        })
        self.assertTrue(img["pass"])
        self.assertFalse(img["metrics"]["diffraction_limited"])

    def test_iso286_spc_and_flatness(self):
        fit = metrology_qa.analyze_iso286_fit({"nominal_mm": 20.0, "hole": "H7", "shaft": "g6", "expected_fit_type": "clearance"})
        self.assertTrue(fit["pass"])
        self.assertEqual(fit["metrics"]["min_clearance_um"], 7.0)
        self.assertEqual(fit["metrics"]["max_clearance_um"], 41.0)

        flat_ok = metrology_qa.analyze_flatness({
            "max_flatness_mm": 0.02,
            "points_mm": [[0, 0, 1.0], [20, 0, 1.005], [20, 20, 1.002], [0, 20, 0.998], [10, 10, 1.001]],
        })
        self.assertTrue(flat_ok["pass"])
        self.assertLess(flat_ok["metrics"]["flatness_mm"], 0.02)

    def test_hdl_audit_catches_blocking_and_latch(self):
        with tempfile.TemporaryDirectory() as tmp:
            sv = Path(tmp) / "t.sv"
            sv.write_text(
                "module m(input logic clk, input logic d, output logic q, output logic y);\n"
                "  always_ff @(posedge clk) q = d;\n"
                "  always_comb begin if (d) y = 1'b1; end\n"
                "endmodule\n",
                encoding="utf-8",
            )
            res = hdl_audit.audit_rtl(sv)
            self.assertFalse(res["pass"])
            ids = {f["id"] for f in res["findings"]}
            self.assertIn("HDL-SEQ-001", ids)
            self.assertIn("HDL-LATCH-002", ids)


class CompositionAndMdoTests(unittest.TestCase):
    def test_safe_expr_rejects_code_injection(self):
        self.assertAlmostEqual(compose_runtime.safe_eval_expr("a.b * 2 + sqrt(9)", {"a.b": 3.5}), 10.0)
        with self.assertRaises(ValueError):
            compose_runtime.safe_eval_expr("__import__('os').system('id')", {})

    def test_change_elsewhere_does_not_hide_a_failing_stage(self):
        comp = json.loads((COMP_DIR / "electric_actuator_drive.json").read_text(encoding="utf-8"))
        comp["parameters"]["mount.load_n"]["value"] = 2000.0  # overloads the mount only
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken_mount.json"
            path.write_text(json.dumps(comp), encoding="utf-8")
            res = compose_runtime.run_composition(path, overrides={"pcb.enclosure_gap_nominal_mm": 34.0})
        self.assertFalse(res["pass"])
        self.assertFalse(res["metrics"]["stage_results"]["mount_structural"]["pass"])
        self.assertEqual(res["metrics"]["stages_executed"], res["metrics"]["stages_total"])
        self.assertEqual(res["metrics"]["impact"]["affected_stages"], ["enclosure_tolerance"])

    def test_engineer_cli_compose_and_optimize_trade_study(self):
        p1 = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "engineer.py"), "compose", str(COMP_DIR / "smart_vision_camera.json")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
        )
        r1 = json.loads(p1.stdout)
        self.assertTrue(r1["pass"])
        self.assertEqual(r1["metrics"]["stages_executed"], 3)

        with tempfile.TemporaryDirectory() as tmp:
            ts = Path(tmp) / "trade.json"
            ts.write_text(json.dumps({
                "name": "enclosure-process-trade",
                "criteria": [
                    {"name": "unit_cost_usd", "direction": "minimize", "weight": 0.4},
                    {"name": "strength_mpa", "direction": "maximize", "weight": 0.4},
                    {"name": "lead_days", "direction": "minimize", "weight": 0.2},
                ],
                "alternatives": [
                    {"name": "CNC-6061", "scores": {"unit_cost_usd": 42, "strength_mpa": 276, "lead_days": 7}},
                    {"name": "FDM-PETG", "scores": {"unit_cost_usd": 6, "strength_mpa": 50, "lead_days": 1}},
                    {"name": "SLS-PA12", "scores": {"unit_cost_usd": 18, "strength_mpa": 48, "lead_days": 5}},
                ],
            }), encoding="utf-8")
            p2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "engineer.py"), "optimize", str(ts), "--trade-study"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
            )
            r2 = json.loads(p2.stdout)
            self.assertTrue(r2["pass"])
            self.assertIn(r2["metrics"]["winner"], {"CNC-6061", "FDM-PETG", "SLS-PA12"})

    def test_independent_v5_benchmark_suite_passes(self):
        res = eval_v5_independent.run_benchmark()
        self.assertTrue(res["pass"], json.dumps(res, indent=2))
        self.assertTrue(res["infeasible_experiment_honesty"]["honestly_reported_infeasible"])
        self.assertEqual(res["composition_and_domain_defects"]["tpr"], 1.0)
        self.assertEqual(res["composition_and_domain_defects"]["fpr"], 0.0)


if __name__ == "__main__":
    unittest.main()

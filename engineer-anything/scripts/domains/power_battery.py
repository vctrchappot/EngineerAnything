#!/usr/bin/env python3
"""Energy Storage, Battery Pack & DC-DC Power Electronics Deterministic Solver (stdlib only).

Subcommands:
  - battery-pack: Series/parallel pack sizing, C-rate limits, internal resistance voltage sag,
                  Peukert-adjusted runtime, I^2R thermal dissipation & energy density.
  - buck-converter: Synchronous/asynchronous DC-DC buck inductor sizing, peak saturation margin,
                    output ripple (C + ESR), conduction/switching/DCR loss breakdown, efficiency & Tj.

Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import math
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402


def analyze_battery_pack(spec):
    """Analyze an Ns x Np battery pack under continuous and peak load."""
    ns = int(spec["series_cells"])
    np_ = int(spec["parallel_cells"])
    v_nom_cell = float(spec.get("cell_nominal_v", 3.6))
    v_min_cell = float(spec.get("cell_min_v", 3.0))
    v_max_cell = float(spec.get("cell_max_v", 4.2))
    cap_ah_cell = float(spec["cell_capacity_ah"])
    r_int_mohm = float(spec.get("cell_internal_resistance_mohm", 25.0))
    max_cont_c = float(spec.get("cell_max_continuous_c", 2.0))
    max_peak_c = float(spec.get("cell_max_peak_c", 4.0))
    cell_mass_g = float(spec.get("cell_mass_g", 48.0))
    overhead_mass_factor = float(spec.get("pack_mass_overhead_factor", 1.2))
    dod_usable = float(spec.get("usable_dod", 0.85))
    temp_derate = float(spec.get("temp_capacity_derate", 1.0))
    peukert_k = float(spec.get("peukert_exponent", 1.04))

    p_cont_w = float(spec["continuous_load_w"])
    p_peak_w = float(spec.get("peak_load_w", p_cont_w))
    v_sys_min = float(spec.get("system_min_v", ns * v_min_cell))
    min_runtime_h = spec.get("min_runtime_h")
    max_pack_mass_kg = spec.get("max_pack_mass_kg")
    r_th_pack_c_per_w = float(spec.get("pack_r_th_c_per_w", 4.0))
    ambient_c = float(spec.get("ambient_c", 25.0))
    max_cell_temp_c = float(spec.get("max_cell_temp_c", 55.0))

    if any(v <= 0 for v in (ns, np_, v_nom_cell, cap_ah_cell, r_int_mohm, cell_mass_g, p_cont_w)):
        raise ValueError("Battery pack counts, cell parameters, and load power must be positive")
    if not (0.0 < dod_usable <= 1.0) or not (0.1 <= temp_derate <= 1.0):
        raise ValueError("usable_dod and temp_capacity_derate must be in (0, 1]")

    v_nom = ns * v_nom_cell
    v_min_oc = ns * v_min_cell
    v_max = ns * v_max_cell
    cap_ah = np_ * cap_ah_cell * temp_derate
    energy_wh_nom = v_nom * cap_ah
    energy_wh_usable = energy_wh_nom * dod_usable
    r_pack_ohm = (ns / np_) * (r_int_mohm / 1000.0)

    i_cont_a = p_cont_w / v_nom
    i_peak_a = p_peak_w / v_nom
    c_rate_cont = i_cont_a / max(np_ * cap_ah_cell, 1e-9)
    c_rate_peak = i_peak_a / max(np_ * cap_ah_cell, 1e-9)

    v_sag_cont = i_cont_a * r_pack_ohm
    v_sag_peak = i_peak_a * r_pack_ohm
    v_min_under_peak = v_min_oc - v_sag_peak

    # Peukert-adjusted effective capacity at continuous discharge rate (reference 1C = 1h or C/5)
    c_ref_a = np_ * cap_ah_cell * 0.2
    peukert_factor = (c_ref_a / max(i_cont_a, 1e-9)) ** (peukert_k - 1.0) if i_cont_a > c_ref_a else 1.0
    eff_cap_ah = cap_ah * dod_usable * peukert_factor
    runtime_h = eff_cap_ah / max(i_cont_a, 1e-9)

    p_heat_cont_w = (i_cont_a ** 2) * r_pack_ohm
    p_heat_peak_w = (i_peak_a ** 2) * r_pack_ohm
    t_cell_steady_c = ambient_c + p_heat_cont_w * r_th_pack_c_per_w

    pack_mass_kg = (ns * np_ * cell_mass_g * overhead_mass_factor) / 1000.0
    specific_energy_wh_kg = energy_wh_nom / max(pack_mass_kg, 1e-9)

    findings = []

    def add(fid, sev, issue, rec):
        findings.append({"id": fid, "severity": sev, "issue": issue, "recommendation": rec})

    if c_rate_cont > max_cont_c:
        add("PWR-BAT-001", "block", f"Continuous C-rate {c_rate_cont:.2f}C exceeds cell rating {max_cont_c:.2f}C", "Increase parallel cell count Np or select higher-discharge cells.")
    if c_rate_peak > max_peak_c:
        add("PWR-BAT-002", "block", f"Peak C-rate {c_rate_peak:.2f}C exceeds cell pulse rating {max_peak_c:.2f}C", "Increase Np or add bulk supercapacitor/pulse buffer.")
    if v_min_under_peak < v_sys_min:
        add("PWR-BAT-003", "block", f"End-of-discharge voltage under peak sag ({v_min_under_peak:.2f} V) drops below system minimum ({v_sys_min:.2f} V)", "Increase Ns, lower internal resistance (higher Np), or widen DC-DC input range.")
    if t_cell_steady_c > max_cell_temp_c:
        add("PWR-BAT-004", "block", f"Steady-state cell temp {t_cell_steady_c:.1f} C exceeds limit {max_cell_temp_c:.1f} C (I^2R={p_heat_cont_w:.2f} W)", "Lower pack ESR via higher Np or improve pack thermal dissipation.")
    if min_runtime_h is not None and runtime_h < float(min_runtime_h):
        add("PWR-BAT-005", "block", f"Usable runtime {runtime_h:.2f} h < required {float(min_runtime_h):.2f} h", "Increase Np or cell capacity (Ah), or reduce continuous load power.")
    if max_pack_mass_kg is not None and pack_mass_kg > float(max_pack_mass_kg):
        add("PWR-BAT-006", "block", f"Pack mass {pack_mass_kg:.3f} kg exceeds budget {float(max_pack_mass_kg):.3f} kg", "Use higher energy-density cells (Wh/kg) or optimize structural/load power.")

    metrics = {
        "topology": f"{ns}S{np_}P",
        "total_cells": ns * np_,
        "nominal_v": round(v_nom, 3),
        "max_v": round(v_max, 3),
        "min_oc_v": round(v_min_oc, 3),
        "min_under_peak_v": round(v_min_under_peak, 3),
        "pack_resistance_ohm": round(r_pack_ohm, 5),
        "capacity_ah": round(cap_ah, 3),
        "nominal_energy_wh": round(energy_wh_nom, 2),
        "usable_energy_wh": round(energy_wh_usable, 2),
        "continuous_current_a": round(i_cont_a, 3),
        "peak_current_a": round(i_peak_a, 3),
        "c_rate_continuous": round(c_rate_cont, 3),
        "c_rate_peak": round(c_rate_peak, 3),
        "voltage_sag_cont_v": round(v_sag_cont, 3),
        "voltage_sag_peak_v": round(v_sag_peak, 3),
        "runtime_h": round(runtime_h, 3),
        "heat_cont_w": round(p_heat_cont_w, 3),
        "heat_peak_w": round(p_heat_peak_w, 3),
        "steady_cell_temp_c": round(t_cell_steady_c, 2),
        "pack_mass_kg": round(pack_mass_kg, 4),
        "specific_energy_wh_kg": round(specific_energy_wh_kg, 2),
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="pwr.battery.sizing",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (analytic pack & Peukert/ESR model; escalate to PyBaMM for electrochemical aging)"},
    )


def analyze_buck_converter(spec):
    """Size and verify a synchronous DC-DC buck converter (magnetics, ripple, losses, efficiency, Tj)."""
    vin = float(spec["vin_v"])
    vout = float(spec["vout_v"])
    iout = float(spec["iout_a"])
    fsw_hz = float(spec.get("fsw_khz", 400.0)) * 1000.0
    l_uh = float(spec["inductance_uh"])
    l_dcr_mohm = float(spec.get("inductor_dcr_mohm", 25.0))
    l_isat_a = float(spec["inductor_isat_a"])
    cout_uf = float(spec.get("cout_uf", 47.0))
    cout_esr_mohm = float(spec.get("cout_esr_mohm", 10.0))
    rds_hs_mohm = float(spec.get("rds_on_hs_mohm", 20.0))
    rds_ls_mohm = float(spec.get("rds_on_ls_mohm", 15.0))
    t_sw_ns = float(spec.get("switching_edge_ns", 15.0))
    r_ja_c_per_w = float(spec.get("r_ja_c_per_w", 35.0))
    ambient_c = float(spec.get("ambient_c", 40.0))
    tj_max_c = float(spec.get("tj_max_c", 125.0))
    min_eff_pct = float(spec.get("min_efficiency_pct", 85.0))
    max_ripple_mv = float(spec.get("max_vout_ripple_mv", 50.0))

    if vin <= vout or vout <= 0 or iout <= 0 or fsw_hz <= 0 or l_uh <= 0 or l_isat_a <= 0:
        raise ValueError("Buck converter requires Vin > Vout > 0, positive Iout, fsw, L, and Isat")

    duty = vout / vin
    l_h = l_uh * 1e-6
    delta_il = ((vin - vout) * duty) / (l_h * fsw_hz)
    ripple_ratio = delta_il / iout
    i_peak = iout + 0.5 * delta_il
    i_rms_l = math.sqrt(iout ** 2 + (delta_il ** 2) / 12.0)

    # Output voltage ripple (capacitive + ESR components)
    dv_esr = delta_il * (cout_esr_mohm / 1000.0)
    dv_cap = delta_il / (8.0 * fsw_hz * (cout_uf * 1e-6))
    v_ripple_mv = (dv_esr + dv_cap) * 1000.0

    # Loss breakdown
    p_cond_hs = (i_rms_l ** 2) * (rds_hs_mohm / 1000.0) * duty
    p_cond_ls = (i_rms_l ** 2) * (rds_ls_mohm / 1000.0) * (1.0 - duty)
    p_sw = 0.5 * vin * iout * (t_sw_ns * 1e-9) * fsw_hz * 2.0
    p_dcr = (i_rms_l ** 2) * (l_dcr_mohm / 1000.0)
    p_total_loss = p_cond_hs + p_cond_ls + p_sw + p_dcr
    p_out = vout * iout
    eff_pct = (p_out / (p_out + p_total_loss)) * 100.0

    # Silicon loss (excluding inductor DCR) drives IC/FET junction temp
    p_silicon_loss = p_cond_hs + p_cond_ls + p_sw
    tj_c = ambient_c + p_silicon_loss * r_ja_c_per_w
    sat_margin_pct = ((l_isat_a - i_peak) / l_isat_a) * 100.0

    findings = []

    def add(fid, sev, issue, rec):
        findings.append({"id": fid, "severity": sev, "issue": issue, "recommendation": rec})

    if i_peak > l_isat_a * 0.85:
        add("PWR-BUCK-001", "block", f"Peak inductor current {i_peak:.2f} A exceeds 85% of Isat ({l_isat_a:.2f} A)", "Select an inductor with >= 25% saturation current margin above I_peak.")
    if v_ripple_mv > max_ripple_mv:
        add("PWR-BUCK-002", "block", f"Output ripple {v_ripple_mv:.2f} mV exceeds limit {max_ripple_mv:.2f} mV", "Increase Cout, select lower-ESR MLCCs, or increase inductance L.")
    if eff_pct < min_eff_pct:
        add("PWR-BUCK-003", "block", f"Predicted efficiency {eff_pct:.2f}% < target {min_eff_pct:.2f}%", "Reduce Rds(on), inductor DCR, or lower switching frequency fsw.")
    if tj_c > tj_max_c - 15.0:
        add("PWR-BUCK-004", "block", f"Estimated junction temp {tj_c:.1f} C violates 15 C thermal margin below {tj_max_c:.1f} C", "Improve PCB thermal copper/vias, reduce R_ja, or select lower-loss FETs.")
    if ripple_ratio > 0.6:
        add("PWR-BUCK-005", "warn", f"Inductor ripple ratio {ripple_ratio*100:.1f}% is high (typical 20-40%)", "Increase inductance to reduce core loss and RMS stress.")

    metrics = {
        "duty_cycle": round(duty, 4),
        "delta_il_a": round(delta_il, 3),
        "ripple_ratio_pct": round(ripple_ratio * 100.0, 2),
        "i_peak_a": round(i_peak, 3),
        "inductor_sat_margin_pct": round(sat_margin_pct, 2),
        "vout_ripple_mv": round(v_ripple_mv, 3),
        "p_out_w": round(p_out, 3),
        "p_loss_total_w": round(p_total_loss, 4),
        "p_loss_silicon_w": round(p_silicon_loss, 4),
        "p_loss_inductor_dcr_w": round(p_dcr, 4),
        "efficiency_pct": round(eff_pct, 3),
        "junction_temp_c": round(tj_c, 2),
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="pwr.dcdc.buck-sizing",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (standard buck magnetics/loss equations; cross-check transients in ngspice)"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("battery-pack").add_argument("spec", type=Path)
    sub.add_parser("buck-converter").add_argument("spec", type=Path)
    args = ap.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        res = analyze_battery_pack(spec) if args.cmd == "battery-pack" else analyze_buck_converter(spec)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"power_battery: {exc}\n")


if __name__ == "__main__":
    main()

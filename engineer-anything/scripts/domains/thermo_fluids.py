#!/usr/bin/env python3
"""Thermodynamics, Pipe/Duct Fluid Dynamics & Finned Heatsink Heat-Transfer Solver (stdlib only).

Subcommands:
  - duct-flow: Darcy-Weisbach pressure drop (Churchill friction factor across laminar/turbulent),
               hydraulic diameter, Reynolds/Mach numbers, minor losses, and fan/pump shaft power.
  - heatsink:  Rectangular fin-array convection + radiation thermal resistance (R_sa),
               fin efficiency, Nusselt correlation (forced/natural), and junction temperature margin.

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

# Built-in standard fluid properties at ~25 C, 1 atm (override in spec or escalate to CoolProp)
FLUIDS = {
    "air": {"rho_kg_m3": 1.184, "mu_pa_s": 1.849e-5, "k_w_mk": 0.0262, "cp_j_kgk": 1007.0, "c_sound_m_s": 346.0},
    "water": {"rho_kg_m3": 997.0, "mu_pa_s": 8.9e-4, "k_w_mk": 0.607, "cp_j_kgk": 4181.0, "c_sound_m_s": 1497.0},
    "glycol_50": {"rho_kg_m3": 1068.0, "mu_pa_s": 3.4e-3, "k_w_mk": 0.40, "cp_j_kgk": 3350.0, "c_sound_m_s": 1650.0},
}

SIGMA_SB = 5.670374419e-8  # W / (m^2 K^4)


def churchill_friction_factor(re_num, rel_roughness):
    """Exact Churchill (1977) explicit Darcy friction factor valid for all Reynolds numbers."""
    if re_num <= 0:
        raise ValueError("Reynolds number must be positive")
    term_a = (2.457 * math.log(1.0 / ((7.0 / re_num) ** 0.9 + 0.27 * rel_roughness))) ** 16
    term_b = (37530.0 / re_num) ** 16
    return 8.0 * (((8.0 / re_num) ** 12) + 1.0 / ((term_a + term_b) ** 1.5)) ** (1.0 / 12.0)


def analyze_duct_flow(spec):
    """Darcy-Weisbach internal flow pressure drop and fan/pump power audit."""
    fluid_name = spec.get("fluid", "air")
    fprops = {**FLUIDS.get(fluid_name, FLUIDS["air"]), **spec.get("fluid_properties", {})}
    rho = float(fprops["rho_kg_m3"])
    mu = float(fprops["mu_pa_s"])
    c_sound = float(fprops.get("c_sound_m_s", 346.0))

    shape = spec.get("shape", "circular")
    if shape == "circular":
        d_m = float(spec["diameter_mm"]) / 1000.0
        area_m2 = math.pi * (d_m ** 2) / 4.0
        dh_m = d_m
    elif shape == "rectangular":
        w_m = float(spec["width_mm"]) / 1000.0
        h_m = float(spec["height_mm"]) / 1000.0
        area_m2 = w_m * h_m
        dh_m = (2.0 * w_m * h_m) / (w_m + h_m)
    else:
        raise ValueError(f"Unsupported duct shape {shape!r}")

    length_m = float(spec["length_mm"]) / 1000.0
    roughness_m = float(spec.get("roughness_mm", 0.015)) / 1000.0
    k_minor = float(spec.get("minor_loss_k", 0.0))
    eta_pump = float(spec.get("pump_efficiency", 0.65))
    max_dp_pa = spec.get("max_pressure_drop_pa")
    max_vel_m_s = spec.get("max_velocity_m_s")

    if "flow_rate_m3_s" in spec:
        q_m3_s = float(spec["flow_rate_m3_s"])
    elif "flow_rate_lpm" in spec:
        q_m3_s = float(spec["flow_rate_lpm"]) / 60000.0
    elif "flow_rate_cfm" in spec:
        q_m3_s = float(spec["flow_rate_cfm"]) * 0.00047194745
    elif "velocity_m_s" in spec:
        q_m3_s = float(spec["velocity_m_s"]) * area_m2
    else:
        raise ValueError("Provide flow_rate_m3_s, flow_rate_lpm, flow_rate_cfm, or velocity_m_s")

    if area_m2 <= 0 or length_m <= 0 or q_m3_s <= 0 or eta_pump <= 0:
        raise ValueError("Geometry, flow rate, and efficiency must be positive")

    vel = q_m3_s / area_m2
    re_num = (rho * vel * dh_m) / mu
    regime = "laminar" if re_num < 2300.0 else ("transitional" if re_num < 4000.0 else "turbulent")
    f_darcy = churchill_friction_factor(re_num, roughness_m / dh_m)

    dyn_p = 0.5 * rho * (vel ** 2)
    dp_major = f_darcy * (length_m / dh_m) * dyn_p
    dp_minor = k_minor * dyn_p
    dp_total = dp_major + dp_minor
    p_hydraulic_w = dp_total * q_m3_s
    p_shaft_w = p_hydraulic_w / eta_pump
    mach = vel / c_sound

    findings = []

    def add(fid, sev, issue, rec):
        findings.append({"id": fid, "severity": sev, "issue": issue, "recommendation": rec})

    if max_dp_pa is not None and dp_total > float(max_dp_pa):
        add("FLD-DP-001", "block", f"Total pressure drop {dp_total:.2f} Pa exceeds limit {float(max_dp_pa):.2f} Pa", "Increase hydraulic diameter, reduce bends (K_minor), or shorten duct.")
    if max_vel_m_s is not None and vel > float(max_vel_m_s):
        add("FLD-VEL-001", "block", f"Mean velocity {vel:.2f} m/s exceeds limit {float(max_vel_m_s):.2f} m/s", "Increase cross-sectional area to reduce noise/erosion and pressure loss.")
    if mach > 0.3:
        add("FLD-COMP-001", "warn", f"Mach number {mach:.3f} > 0.3; incompressible Darcy-Weisbach assumption loses accuracy", "Escalate to compressible CFD (SU2 / OpenFOAM).")

    metrics = {
        "fluid": fluid_name,
        "hydraulic_diameter_mm": round(dh_m * 1000.0, 3),
        "area_mm2": round(area_m2 * 1e6, 3),
        "flow_rate_m3_s": round(q_m3_s, 6),
        "velocity_m_s": round(vel, 4),
        "reynolds_number": round(re_num, 1),
        "flow_regime": regime,
        "darcy_friction_factor": round(f_darcy, 5),
        "dp_major_pa": round(dp_major, 3),
        "dp_minor_pa": round(dp_minor, 3),
        "dp_total_pa": round(dp_total, 3),
        "hydraulic_power_w": round(p_hydraulic_w, 4),
        "shaft_power_w": round(p_shaft_w, 4),
        "mach_number": round(mach, 4),
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="sim.thermo.duct-flow",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (Darcy-Weisbach / Churchill correlation; escalate to CoolProp/fluids/OpenFOAM for complex 3D flows)"},
    )


def analyze_heatsink(spec):
    """Rectangular plate-fin heatsink convection + radiation solver & thermal margin audit."""
    power_w = float(spec["power_w"])
    t_amb_c = float(spec.get("ambient_c", 25.0))
    tj_max_c = float(spec.get("t_j_max_c", 105.0))
    min_margin_c = float(spec.get("min_margin_c", 15.0))
    r_jc = float(spec.get("r_jc_c_per_w", 0.8))
    r_cs = float(spec.get("r_cs_c_per_w", 0.3))

    base_w_m = float(spec["base_width_mm"]) / 1000.0
    base_l_m = float(spec["base_length_mm"]) / 1000.0  # airflow direction
    base_t_m = float(spec.get("base_thickness_mm", 4.0)) / 1000.0
    fin_h_m = float(spec["fin_height_mm"]) / 1000.0
    fin_t_m = float(spec["fin_thickness_mm"]) / 1000.0
    n_fins = int(spec["fin_count"])
    k_mat = float(spec.get("material_k_w_mk", 167.0))  # 6061-T6 default
    rho_mat = float(spec.get("material_density_kg_m3", 2700.0))
    emissivity = float(spec.get("emissivity", 0.85))  # black anodized default
    air_vel = float(spec.get("air_velocity_m_s", 0.0))  # 0 => natural convection
    max_mass_g = spec.get("max_mass_g")

    if any(v <= 0 for v in (power_w, base_w_m, base_l_m, base_t_m, fin_h_m, fin_t_m, k_mat)) or n_fins < 2:
        raise ValueError("Heatsink dimensions, power, conductivity must be positive and fin_count >= 2")

    fin_gap_m = (base_w_m - n_fins * fin_t_m) / (n_fins - 1)
    findings = []

    def add(fid, sev, issue, rec):
        findings.append({"id": fid, "severity": sev, "issue": issue, "recommendation": rec})

    if fin_gap_m <= 0.0008:
        add("THM-HS-001", "block", f"Fin channel spacing {fin_gap_m*1000:.2f} mm <= 0.8 mm (unmanufacturable / choked flow)", "Reduce fin count or fin thickness to open inter-fin channels.")
        return cap_rt.make_adapter_result("sim.thermo.heatsink", False, {"fin_gap_mm": round(fin_gap_m * 1000.0, 3)}, findings)

    air = FLUIDS["air"]
    nu_air = air["mu_pa_s"] / air["rho_kg_m3"]
    pr_air = (air["cp_j_kgk"] * air["mu_pa_s"]) / air["k_w_mk"]

    # Channel hydraulic diameter for forced convection
    dh_ch = (2.0 * fin_gap_m * fin_h_m) / (fin_gap_m + fin_h_m)
    if air_vel > 0.05:
        re_ch = (air_vel * dh_ch) / nu_air
        if re_ch < 2300.0:
            # Developing laminar duct (Sieder-Tate / Shah-London conservative floor)
            gz = (dh_ch / base_l_m) * re_ch * pr_air
            nu_num = 3.66 + (0.0668 * gz) / (1.0 + 0.04 * (gz ** (2.0 / 3.0)))
        else:
            nu_num = 0.023 * (re_ch ** 0.8) * (pr_air ** 0.4)
        h_conv = (nu_num * air["k_w_mk"]) / dh_ch
        f_ch = churchill_friction_factor(max(re_ch, 1.0), 0.0001)
        dp_ch_pa = f_ch * (base_l_m / dh_ch) * 0.5 * air["rho_kg_m3"] * (air_vel ** 2)
    else:
        # Elenbaas vertical/horizontal channel natural convection estimate (dT ~ 35 K nominal)
        dt_est = 35.0
        beta = 1.0 / (t_amb_c + 273.15 + dt_est / 2.0)
        ra_s = (9.81 * beta * dt_est * (fin_gap_m ** 3) * pr_air) / (nu_air ** 2)
        ra_star = ra_s * (fin_gap_m / base_l_m)
        nu_s = ((576.0 / (max(ra_star, 1e-6) ** 2)) + (2.873 / math.sqrt(max(ra_star, 1e-6)))) ** (-0.5)
        h_conv = (nu_s * air["k_w_mk"]) / fin_gap_m
        dp_ch_pa = 0.0

    # Fin efficiency: m = sqrt(2*h / (k*t))
    m_fin = math.sqrt((2.0 * h_conv) / (k_mat * fin_t_m))
    ml = m_fin * fin_h_m
    eta_fin = math.tanh(ml) / ml if ml > 1e-6 else 1.0

    area_fin_total = n_fins * (2.0 * fin_h_m * base_l_m + fin_t_m * base_l_m)
    area_base_exposed = (n_fins - 1) * fin_gap_m * base_l_m
    area_eff = area_base_exposed + eta_fin * area_fin_total

    # Effective radiation from outer bounding envelope
    area_rad_env = base_w_m * base_l_m + 2.0 * fin_h_m * (base_w_m + base_l_m)
    t_mean_k = t_amb_c + 273.15 + 25.0
    h_rad = 4.0 * emissivity * SIGMA_SB * (t_mean_k ** 3)

    g_total = h_conv * area_eff + h_rad * area_rad_env
    r_sa = 1.0 / max(g_total, 1e-9)
    r_cond_base = base_t_m / (k_mat * base_w_m * base_l_m)
    r_total = r_jc + r_cs + r_cond_base + r_sa

    t_sink_c = t_amb_c + power_w * (r_sa + r_cond_base)
    t_j_c = t_amb_c + power_w * r_total
    margin_c = tj_max_c - t_j_c

    vol_m3 = base_w_m * base_l_m * base_t_m + n_fins * fin_t_m * fin_h_m * base_l_m
    mass_g = vol_m3 * rho_mat * 1000.0

    if margin_c < min_margin_c:
        add("THM-HS-002", "block", f"Thermal margin {margin_c:.2f} C < required {min_margin_c:.2f} C (Tj={t_j_c:.2f} C)", "Increase fin area/height, add forced airflow, or switch to higher-conductivity alloy.")
    if max_mass_g is not None and mass_g > float(max_mass_g):
        add("THM-HS-003", "block", f"Heatsink mass {mass_g:.1f} g exceeds budget {float(max_mass_g):.1f} g", "Optimize fin thickness/base thickness via mdo_optimizer.py.")

    metrics = {
        "fin_gap_mm": round(fin_gap_m * 1000.0, 3),
        "h_conv_w_m2k": round(h_conv, 2),
        "h_rad_w_m2k": round(h_rad, 2),
        "fin_efficiency": round(eta_fin, 4),
        "effective_area_cm2": round(area_eff * 1e4, 2),
        "r_sa_c_per_w": round(r_sa, 4),
        "r_total_c_per_w": round(r_total, 4),
        "heatsink_temp_c": round(t_sink_c, 2),
        "junction_temp_c": round(t_j_c, 2),
        "margin_c": round(margin_c, 2),
        "channel_dp_pa": round(dp_ch_pa, 2),
        "mass_g": round(mass_g, 2),
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="sim.thermo.heatsink",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (Elenbaas/Sieder-Tate/Dittus-Boelter fin-array correlations; escalate to CalebBell/ht or OpenFOAM for 3D CHT)"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("duct-flow").add_argument("spec", type=Path)
    sub.add_parser("heatsink").add_argument("spec", type=Path)
    args = ap.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        res = analyze_duct_flow(spec) if args.cmd == "duct-flow" else analyze_heatsink(spec)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"thermo_fluids: {exc}\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Geometrical Optics, ABCD Paraxial Ray Tracer & Camera/Sensor Imaging Solver (stdlib only).

Subcommands:
  - abcd-trace: Multi-element paraxial ABCD ray-transfer matrix tracer (EFL, BFL, principal planes).
  - imaging:    Camera/lens FOV, spatial resolution (mm/px), Nyquist vs Airy diffraction limit,
                Depth of Field (near/far/hyperfocal), and f-number/working-distance compliance.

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


def _mat2_mul(a, b):
    return [
        [a[0][0] * b[0][0] + a[0][1] * b[1][0], a[0][0] * b[0][1] + a[0][1] * b[1][1]],
        [a[1][0] * b[0][0] + a[1][1] * b[1][0], a[1][0] * b[0][1] + a[1][1] * b[1][1]],
    ]


def trace_abcd(spec):
    """Compute system ABCD matrix, EFL, BFL, and output ray height/angle across optical elements."""
    elements = spec.get("elements", [])
    if not elements:
        raise ValueError("Provide a non-empty elements[] list of free_space / thin_lens / interface items")

    # Forward propagation: M_total = M_n * ... * M_2 * M_1
    m = [[1.0, 0.0], [0.0, 1.0]]
    for el in elements:
        etype = el["type"]
        if etype == "free_space":
            d = float(el["distance_mm"])
            step = [[1.0, d], [0.0, 1.0]]
        elif etype == "thin_lens":
            f = float(el["focal_length_mm"])
            if abs(f) < 1e-9:
                raise ValueError("thin_lens focal_length_mm cannot be zero")
            step = [[1.0, 0.0], [-1.0 / f, 1.0]]
        elif etype == "refract":
            n1 = float(el["n1"])
            n2 = float(el["n2"])
            r = el.get("radius_mm")
            c_term = 0.0 if (r is None or r == 0) else (n1 - n2) / (n2 * float(r))
            step = [[1.0, 0.0], [c_term, n1 / n2]]
        else:
            raise ValueError(f"Unsupported optical element type {etype!r}")
        m = _mat2_mul(step, m)

    a, b = m[0][0], m[0][1]
    c, d = m[1][0], m[1][1]
    efl = (-1.0 / c) if abs(c) > 1e-12 else None
    bfl = (-a / c) if abs(c) > 1e-12 else None

    ray_in = spec.get("input_ray", {"height_mm": 5.0, "angle_rad": 0.0})
    y0, th0 = float(ray_in["height_mm"]), float(ray_in["angle_rad"])
    y_out = a * y0 + b * th0
    th_out = c * y0 + d * th0

    findings = []
    if efl is None:
        findings.append({"id": "OPT-ABCD-001", "severity": "info", "issue": "Optical stack is afocal (C ~= 0, infinite EFL)", "recommendation": "Confirm afocal beam-expander / telescope intent."})
    if spec.get("target_efl_mm") is not None and efl is not None:
        tgt = float(spec["target_efl_mm"])
        tol_pct = float(spec.get("efl_tolerance_pct", 5.0))
        if abs(efl - tgt) / abs(tgt) * 100.0 > tol_pct:
            findings.append({"id": "OPT-ABCD-002", "severity": "block", "issue": f"System EFL {efl:.3f} mm differs from target {tgt:.3f} mm by > {tol_pct}%", "recommendation": "Adjust element spacing or lens focal lengths."})
    if bfl is not None and bfl < float(spec.get("min_bfl_mm", 0.0)):
        findings.append({"id": "OPT-ABCD-003", "severity": "block", "issue": f"Back focal length {bfl:.3f} mm < required mechanical clearance {spec.get('min_bfl_mm')} mm", "recommendation": "Use a retrofocus layout or shorten rear element thickness."})

    metrics = {
        "matrix_abcd": [[round(a, 6), round(b, 6)], [round(c, 6), round(d, 6)]],
        "efl_mm": round(efl, 4) if efl is not None else None,
        "bfl_mm": round(bfl, 4) if bfl is not None else None,
        "output_ray": {"height_mm": round(y_out, 5), "angle_rad": round(th_out, 6)},
        "element_count": len(elements),
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="opt.ray.abcd-trace",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (paraxial ABCD matrix optics; escalate to Optiland/rayoptics for aberrations & non-paraxial ray tracing)"},
    )


def analyze_imaging_system(spec):
    """Verify camera sensor + lens FOV, spatial resolution, Nyquist vs Airy diffraction, and DOF."""
    f_mm = float(spec["focal_length_mm"])
    f_num = float(spec["f_number"])
    wd_mm = float(spec["working_distance_mm"])
    sensor_w_mm = float(spec["sensor_width_mm"])
    sensor_h_mm = float(spec["sensor_height_mm"])
    res_x = int(spec["resolution_x_px"])
    res_y = int(spec["resolution_y_px"])
    wavelength_nm = float(spec.get("wavelength_nm", 550.0))

    max_mm_per_px = spec.get("max_mm_per_px")
    min_fov_w_mm = spec.get("min_fov_width_mm")
    min_dof_mm = spec.get("min_dof_mm")
    allow_diffraction_limited = bool(spec.get("allow_diffraction_limited", False))

    if any(v <= 0 for v in (f_mm, f_num, wd_mm, sensor_w_mm, sensor_h_mm, res_x, res_y, wavelength_nm)):
        raise ValueError("All optical and sensor parameters must be positive")
    if wd_mm <= f_mm:
        raise ValueError("working_distance_mm must exceed focal_length_mm for real image formation")

    pixel_pitch_um = (sensor_w_mm / res_x) * 1000.0
    mag = f_mm / (wd_mm - f_mm)
    fov_w_mm = sensor_w_mm / mag
    fov_h_mm = sensor_h_mm / mag
    hfov_deg = 2.0 * math.degrees(math.atan(sensor_w_mm / (2.0 * f_mm)))
    vfov_deg = 2.0 * math.degrees(math.atan(sensor_h_mm / (2.0 * f_mm)))
    mm_per_px = fov_w_mm / res_x

    # Diffraction limit: Airy disk diameter d_airy = 2.44 * lambda * N (in um)
    airy_um = 2.44 * (wavelength_nm / 1000.0) * f_num
    nyquist_lp_mm = 1000.0 / (2.0 * pixel_pitch_um)
    diffraction_cutoff_lp_mm = 1000.0 / ((wavelength_nm / 1000.0) * f_num)
    diffraction_limited = airy_um > (2.0 * pixel_pitch_um)

    # Depth of field using CoC = 2 * pixel_pitch (in mm)
    coc_mm = (float(spec.get("coc_pixels", 2.0)) * pixel_pitch_um) / 1000.0
    hyperfocal_mm = (f_mm ** 2) / (f_num * coc_mm) + f_mm
    dof_near_mm = (wd_mm * (hyperfocal_mm - f_mm)) / (hyperfocal_mm + wd_mm - 2.0 * f_mm)
    if wd_mm < hyperfocal_mm:
        dof_far_mm = (wd_mm * (hyperfocal_mm - f_mm)) / max(hyperfocal_mm - wd_mm, 1e-9)
        dof_total_mm = dof_far_mm - dof_near_mm
    else:
        dof_far_mm = None
        dof_total_mm = float("inf")

    findings = []

    def add(fid, sev, issue, rec):
        findings.append({"id": fid, "severity": sev, "issue": issue, "recommendation": rec})

    if max_mm_per_px is not None and mm_per_px > float(max_mm_per_px):
        add("OPT-IMG-001", "block", f"Spatial resolution {mm_per_px:.4f} mm/px coarser than limit {float(max_mm_per_px):.4f} mm/px", "Increase focal length, reduce working distance, or use a higher-resolution sensor.")
    if min_fov_w_mm is not None and fov_w_mm < float(min_fov_w_mm):
        add("OPT-IMG-002", "block", f"Horizontal FOV {fov_w_mm:.2f} mm < required {float(min_fov_w_mm):.2f} mm", "Decrease focal length, increase working distance, or select a larger sensor.")
    if min_dof_mm is not None and dof_total_mm < float(min_dof_mm):
        add("OPT-IMG-003", "block", f"Depth of field {dof_total_mm:.2f} mm < required {float(min_dof_mm):.2f} mm", "Stop down aperture (higher f-number) while checking diffraction limit, or adjust WD/focal length.")
    if diffraction_limited:
        sev = "warn" if allow_diffraction_limited else "block"
        add("OPT-IMG-004", sev, f"Airy disk diameter {airy_um:.2f} um > 2x pixel pitch ({2*pixel_pitch_um:.2f} um) — diffraction-limited blur", "Open aperture (lower f-number), shorten illumination wavelength, or use larger pixels.")

    metrics = {
        "pixel_pitch_um": round(pixel_pitch_um, 3),
        "magnification": round(mag, 5),
        "fov_width_mm": round(fov_w_mm, 3),
        "fov_height_mm": round(fov_h_mm, 3),
        "hfov_deg": round(hfov_deg, 2),
        "vfov_deg": round(vfov_deg, 2),
        "mm_per_px": round(mm_per_px, 5),
        "nyquist_lp_mm": round(nyquist_lp_mm, 2),
        "airy_disk_um": round(airy_um, 3),
        "diffraction_cutoff_lp_mm": round(diffraction_cutoff_lp_mm, 2),
        "diffraction_limited": diffraction_limited,
        "hyperfocal_mm": round(hyperfocal_mm, 2),
        "dof_near_mm": round(dof_near_mm, 2),
        "dof_far_mm": round(dof_far_mm, 2) if dof_far_mm is not None else "inf",
        "dof_total_mm": round(dof_total_mm, 2) if math.isfinite(dof_total_mm) else "inf",
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="opt.imaging.budget",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (paraxial imaging & Rayleigh diffraction optics; escalate to Optiland for MTF/aberrations)"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("abcd-trace").add_argument("spec", type=Path)
    sub.add_parser("imaging").add_argument("spec", type=Path)
    args = ap.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        res = trace_abcd(spec) if args.cmd == "abcd-trace" else analyze_imaging_system(spec)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"optics_imaging: {exc}\n")


if __name__ == "__main__":
    main()

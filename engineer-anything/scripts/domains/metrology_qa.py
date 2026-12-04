#!/usr/bin/env python3
"""Metrology, Statistical Process Control (SPC / Cpk), ISO 286 Fits & 3D GD&T Flatness Auditor (stdlib only).

Subcommands:
  - spc:      Cp, Cpk, DPMO yield, and Western Electric run-rule anomaly detection from measurement samples.
  - iso286:   ISO 286-1/-2 standard hole/shaft tolerance limits, min/max clearance/interference & fit classification.
  - flatness: Pure-stdlib least-squares 3D plane-fit GD&T flatness error from XYZ inspection points.

Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402

# ISO 286-1 nominal diameter bands (min_exclusive, max_inclusive) in mm
ISO286_BANDS = [
    (0.0, 3.0), (3.0, 6.0), (6.0, 10.0), (10.0, 18.0), (18.0, 30.0),
    (30.0, 50.0), (50.0, 80.0), (80.0, 120.0), (120.0, 180.0), (180.0, 250.0),
]

# Standard IT tolerance band widths in micrometers (um) per band (ISO 286-1 Table 1)
ISO286_IT_UM = {
    5:  [4,  5,  6,  8,  9, 11, 13, 15, 18, 20],
    6:  [6,  8,  9, 11, 13, 16, 19, 22, 25, 29],
    7:  [10, 12, 15, 18, 21, 25, 30, 35, 40, 46],
    8:  [14, 18, 22, 27, 33, 39, 46, 54, 63, 72],
    9:  [25, 30, 36, 43, 52, 62, 74, 87, 100, 115],
    10: [40, 48, 58, 70, 84, 100, 120, 140, 160, 185],
    11: [60, 75, 90, 110, 130, 160, 190, 220, 250, 290],
}

# Shaft fundamental deviations in um:
# For a-h: upper deviation es (<= 0). For k-z: lower deviation ei (>= 0). js is symmetric +/- IT/2.
SHAFT_ES_UM = {
    "f": [-6, -10, -13, -16, -20, -25, -30, -36, -43, -50],
    "g": [-2,  -4,  -5,  -6,  -7,  -9, -10, -12, -14, -15],
    "h": [ 0,   0,   0,   0,   0,   0,   0,   0,   0,   0],
}
SHAFT_EI_UM = {
    "k": [0,  1,  1,  1,  2,  2,  2,  3,  3,  4],
    "m": [2,  4,  6,  7,  8,  9, 11, 13, 15, 17],
    "n": [4,  8, 10, 12, 15, 17, 20, 23, 27, 31],
    "p": [6, 12, 15, 18, 22, 26, 32, 37, 43, 50],
}


def _norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def analyze_spc(spec):
    """Evaluate process capability (Cp, Cpk, DPMO) and Western Electric run-rule anomalies."""
    samples = [float(x) for x in spec.get("samples", [])]
    lsl = float(spec["lsl"])
    usl = float(spec["usl"])
    min_cpk = float(spec.get("min_cpk", 1.33))
    target = float(spec.get("target", 0.5 * (lsl + usl)))

    if len(samples) < 5:
        raise ValueError("SPC analysis requires at least 5 measurement samples")
    if usl <= lsl:
        raise ValueError("USL must exceed LSL")

    mean = statistics.mean(samples)
    stdev = statistics.stdev(samples)
    if stdev <= 1e-12:
        cp = cpk = float("inf")
        dpmo = 0.0
    else:
        cp = (usl - lsl) / (6.0 * stdev)
        cpu = (usl - mean) / (3.0 * stdev)
        cpl = (mean - lsl) / (3.0 * stdev)
        cpk = min(cpu, cpl)
        p_below = _norm_cdf((lsl - mean) / stdev)
        p_above = 1.0 - _norm_cdf((usl - mean) / stdev)
        dpmo = (p_below + p_above) * 1e6

    ooc_indices = [i for i, x in enumerate(samples) if x < lsl or x > usl]
    we_violations = []
    if stdev > 1e-12:
        # Rule 1: Point beyond +/- 3 sigma
        beyond_3s = [i for i, x in enumerate(samples) if abs(x - mean) > 3.0 * stdev]
        if beyond_3s:
            we_violations.append({"rule": "WE-1 (>3 sigma)", "indices": beyond_3s})
        # Rule 4: 8 consecutive points on same side of mean
        run_side = 0
        run_len = 0
        for i, x in enumerate(samples):
            side = 1 if x > mean else (-1 if x < mean else 0)
            if side != 0 and side == run_side:
                run_len += 1
            else:
                run_side = side
                run_len = 1 if side != 0 else 0
            if run_len >= 8:
                we_violations.append({"rule": "WE-4 (8+ consecutive on one side of mean)", "ending_index": i})
                break

    findings = []
    if ooc_indices:
        findings.append({"id": "MET-SPC-001", "severity": "block", "issue": f"{len(ooc_indices)} sample(s) out of tolerance [{lsl}, {usl}] at indices {ooc_indices[:10]}", "recommendation": "Quarantine lot and inspect tooling wear, fixture repeatability, or thermal drift."})
    if cpk < min_cpk:
        findings.append({"id": "MET-SPC-002", "severity": "block", "issue": f"Process capability Cpk={cpk:.3f} < required {min_cpk:.2f} (Cp={cp:.3f}, mean={mean:.4f} vs target={target:.4f})", "recommendation": "Center the process mean toward target or reduce variance before production release."})
    if we_violations:
        findings.append({"id": "MET-SPC-003", "severity": "warn", "issue": f"Western Electric statistical control rule triggered: {we_violations}", "recommendation": "Investigate assignable cause / process drift."})

    metrics = {
        "sample_count": len(samples),
        "lsl": lsl,
        "usl": usl,
        "target": target,
        "mean": round(mean, 5),
        "stdev": round(stdev, 6),
        "cp": round(cp, 4) if math.isfinite(cp) else "inf",
        "cpk": round(cpk, 4) if math.isfinite(cpk) else "inf",
        "estimated_dpmo": round(dpmo, 1),
        "estimated_yield_pct": round(max(0.0, 100.0 - dpmo / 1e4), 4),
        "out_of_spec_count": len(ooc_indices),
        "western_electric_flags": we_violations,
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="met.spc.capability",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (standard SPC Cp/Cpk & Western Electric rules)"},
    )


def analyze_iso286_fit(spec):
    """Compute ISO 286-1/-2 hole-basis fit limits (e.g., H7/g6, H7/k6, H7/p6)."""
    nom_mm = float(spec["nominal_mm"])
    hole_code = str(spec.get("hole", "H7")).strip()
    shaft_code = str(spec["shaft"]).strip()
    expected_fit = spec.get("expected_fit_type")  # optional: clearance | transition | interference

    band_idx = next((i for i, (lo, hi) in enumerate(ISO286_BANDS) if lo < nom_mm <= hi), None)
    if band_idx is None:
        raise ValueError(f"nominal_mm={nom_mm} outside supported ISO 286 range (0, 250] mm")

    # Parse hole (supports H5..H11)
    if not hole_code.startswith("H") or not hole_code[1:].isdigit():
        raise ValueError(f"Hole basis supports H5-H11 (got {hole_code!r})")
    h_grade = int(hole_code[1:])
    if h_grade not in ISO286_IT_UM:
        raise ValueError(f"Unsupported IT grade {h_grade}")
    hole_ei_um = 0.0
    hole_es_um = float(ISO286_IT_UM[h_grade][band_idx])

    # Parse shaft (f, g, h, js, k, m, n, p + IT5..IT11)
    if shaft_code.startswith("js"):
        s_letter, s_grade = "js", int(shaft_code[2:])
    else:
        s_letter, s_grade = shaft_code[0], int(shaft_code[1:])
    if s_grade not in ISO286_IT_UM:
        raise ValueError(f"Unsupported shaft IT grade {s_grade}")
    s_it = float(ISO286_IT_UM[s_grade][band_idx])

    if s_letter == "js":
        shaft_es_um = s_it / 2.0
        shaft_ei_um = -s_it / 2.0
    elif s_letter in SHAFT_ES_UM:
        shaft_es_um = float(SHAFT_ES_UM[s_letter][band_idx])
        shaft_ei_um = shaft_es_um - s_it
    elif s_letter in SHAFT_EI_UM:
        shaft_ei_um = float(SHAFT_EI_UM[s_letter][band_idx])
        shaft_es_um = shaft_ei_um + s_it
    else:
        raise ValueError(f"Unsupported shaft deviation letter {s_letter!r} (supported: f, g, h, js, k, m, n, p)")

    hole_min_mm = nom_mm + hole_ei_um / 1000.0
    hole_max_mm = nom_mm + hole_es_um / 1000.0
    shaft_min_mm = nom_mm + shaft_ei_um / 1000.0
    shaft_max_mm = nom_mm + shaft_es_um / 1000.0

    # Clearance = Hole - Shaft (negative => interference)
    min_clearance_um = hole_ei_um - shaft_es_um
    max_clearance_um = hole_es_um - shaft_ei_um
    if min_clearance_um >= 0:
        fit_type = "clearance"
    elif max_clearance_um <= 0:
        fit_type = "interference"
    else:
        fit_type = "transition"

    findings = []
    if expected_fit and fit_type != expected_fit:
        findings.append({
            "id": "MET-ISO-001", "severity": "block",
            "issue": f"Fit {hole_code}/{shaft_code} at {nom_mm} mm produces {fit_type!r} fit (clearance [{min_clearance_um:+.1f}, {max_clearance_um:+.1f}] um), expected {expected_fit!r}",
            "recommendation": "Select matching shaft fundamental deviation (e.g. g6/f7 clearance, k6 transition, p6 interference).",
        })

    metrics = {
        "nominal_mm": nom_mm,
        "designation": f"{hole_code}/{shaft_code}",
        "hole_limits_mm": [round(hole_min_mm, 4), round(hole_max_mm, 4)],
        "shaft_limits_mm": [round(shaft_min_mm, 4), round(shaft_max_mm, 4)],
        "min_clearance_um": round(min_clearance_um, 2),
        "max_clearance_um": round(max_clearance_um, 2),
        "fit_type": fit_type,
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="met.iso286.fit",
        passed=(len(findings) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (ISO 286-1/-2 standard tables)"},
    )


def _jacobi_smallest_eigvec_3x3(mat):
    """Compute smallest eigenvalue & unit eigenvector of a 3x3 symmetric matrix via Jacobi rotations."""
    a = [row[:] for row in mat]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(40):
        # Find largest off-diagonal entry
        p, q, max_off = 0, 1, abs(a[0][1])
        for i, j in ((0, 2), (1, 2)):
            if abs(a[i][j]) > max_off:
                p, q, max_off = i, j, abs(a[i][j])
        if max_off < 1e-14:
            break
        tau = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
        t = (1.0 / (abs(tau) + math.sqrt(1.0 + tau * tau))) * (1.0 if tau >= 0 else -1.0)
        c = 1.0 / math.sqrt(1.0 + t * t)
        s = t * c
        app, aqq, apq = a[p][p], a[q][q], a[p][q]
        a[p][p] = app - t * apq
        a[q][q] = aqq + t * apq
        a[p][q] = a[q][p] = 0.0
        for r in range(3):
            if r != p and r != q:
                arp, arq = a[r][p], a[r][q]
                a[r][p] = a[p][r] = c * arp - s * arq
                a[r][q] = a[q][r] = s * arp + c * arq
        for r in range(3):
            vrp, vrq = v[r][p], v[r][q]
            v[r][p] = c * vrp - s * vrq
            v[r][q] = s * vrp + c * vrq
    eigs = [(a[i][i], [v[0][i], v[1][i], v[2][i]]) for i in range(3)]
    eigs.sort(key=lambda x: x[0])
    return eigs[0]


def analyze_flatness(spec):
    """Compute exact least-squares plane GD&T flatness zone width from 3D XYZ inspection points."""
    pts = [[float(p[0]), float(p[1]), float(p[2])] for p in spec.get("points_mm", [])]
    max_flatness_mm = float(spec["max_flatness_mm"])
    if len(pts) < 4:
        raise ValueError("Flatness evaluation requires at least 4 3D points")

    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    cz = sum(p[2] for p in pts) / n

    cov = [[0.0] * 3 for _ in range(3)]
    for x, y, z in pts:
        d = (x - cx, y - cy, z - cz)
        for i in range(3):
            for j in range(3):
                cov[i][j] += d[i] * d[j]

    _, normal = _jacobi_smallest_eigvec_3x3(cov)
    signed_dists = [
        (p[0] - cx) * normal[0] + (p[1] - cy) * normal[1] + (p[2] - cz) * normal[2]
        for p in pts
    ]
    flatness_mm = max(signed_dists) - min(signed_dists)
    rms_mm = math.sqrt(sum(d * d for d in signed_dists) / n)

    findings = []
    if flatness_mm > max_flatness_mm + 1e-9:
        findings.append({
            "id": "MET-GDT-001", "severity": "block",
            "issue": f"Measured flatness {flatness_mm:.4f} mm exceeds GD&T callout {max_flatness_mm:.4f} mm",
            "recommendation": "Re-machine datum face (face mill / surface grind) or relieve clamping distortion.",
        })

    metrics = {
        "point_count": n,
        "plane_normal": [round(v, 6) for v in normal],
        "flatness_mm": round(flatness_mm, 5),
        "rms_deviation_mm": round(rms_mm, 5),
        "max_flatness_mm": max_flatness_mm,
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="met.gdt.flatness",
        passed=(len(findings) == 0),
        metrics=metrics,
        findings=findings,
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (PCA/Jacobi least-squares plane fit; escalate to Open3D/CloudCompare for dense scans)"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("spc").add_argument("spec", type=Path)
    sub.add_parser("iso286").add_argument("spec", type=Path)
    sub.add_parser("flatness").add_argument("spec", type=Path)
    args = ap.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        if args.cmd == "spc":
            res = analyze_spc(spec)
        elif args.cmd == "iso286":
            res = analyze_iso286_fit(spec)
        else:
            res = analyze_flatness(spec)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"metrology_qa: {exc}\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Cantilever FEA check (backward-compatible wrapper around fea.py).

Clamps every node with X <= X_min + clamp tolerance and applies ``--load-n`` in -Z, spread evenly over the
nodes with X >= X_max - load tolerance. That is a predefined load file for ``fea.py``; use ``fea.py`` directly
for arbitrary supports, several load cases, material presets and variant comparisons.
Exit codes: 0 pass, 2 a check failed, 1 input or meshing error.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fea  # noqa: E402
from fea import isotropic_D, parse_msh2  # noqa: E402,F401  (re-exported for older callers)


def cantilever_spec(load_n, clamp_tol=0.5, load_tol=0.5):
    """The load file this wrapper has always used, expressed with fea.py selectors."""
    return {
        "supports": [{"name": "clamped end", "fix": "xyz",
                      "selector": {"type": "face_x", "value": "min", "tol": clamp_tol}}],
        "load_cases": [{"name": "tip load", "loads": [{
            "selector": {"type": "face_x", "value": "max", "tol": load_tol},
            "force_n": [0.0, 0.0, -float(load_n)], "distribution": "uniform"}]}],
        "criteria": {"min_safety_factor": 0.0, "max_equilibrium_error": 1e-4},
    }


def solve_cantilever(step_file, load_n, E_mpa, nu, yield_mpa, mesh_size, order=1, timeout_s=300.0):
    np = fea._np()
    coords, tets, info = fea.mesh_model(step_file, mesh_size, timeout_s, order)
    material = fea.resolve_material({"name": "user", "E_mpa": E_mpa, "nu": nu, "strength_mpa": yield_mpa})
    spec = cantilever_spec(load_n)
    rep = fea.run_analysis(coords, tets, spec, material, info, keep_fields=True)
    case = rep["load_cases"][0]
    fields = case.pop("_fields")
    load_nodes = fea.select_nodes(coords, spec["load_cases"][0]["loads"][0]["selector"])
    vm = fields["von_mises"]
    result = {
        "nodes": rep["mesh"]["nodes"],
        "tetrahedra": rep["mesh"]["tetrahedra"],
        "element": rep["mesh"]["element"],
        "mesh_volume_mm3": rep["mesh"]["volume_mm3"],
        "max_displacement_mm": round(float(np.linalg.norm(fields["u"], axis=1).max()), 5),
        "mean_tip_z_deflection_mm": round(float(-fields["u"][load_nodes, 2].mean()), 5),
        "max_von_mises_mpa": round(float(vm.max()), 3),
        "p99_von_mises_mpa": round(float(np.percentile(vm, 99)), 3),
        "reaction_z_n": round(case["reaction_force_n"][2], 4),
        "equilibrium_rel_error": case["equilibrium_rel_error"],
    }
    return result, info["mesher"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step_file", type=Path, help="Input 3D STEP solid (mm)")
    parser.add_argument("--load-n", type=float, required=True, help="End load in Newtons (-Z)")
    parser.add_argument("--modulus-gpa", type=float, default=68.9, help="Young's modulus (GPa)")
    parser.add_argument("--poisson", type=float, default=0.33, help="Poisson's ratio")
    parser.add_argument("--yield-mpa", type=float, default=276.0, help="Yield strength (MPa)")
    parser.add_argument("--min-sf", type=float, default=2.0, help="Minimum required safety factor on p99 stress")
    parser.add_argument("--max-deflection-mm", type=float, help="Optional maximum deflection limit (mm)")
    parser.add_argument("--mesh-size-mm", type=float, default=6.0, help="Coarse mesh element size (mm)")
    parser.add_argument("--order", type=int, choices=(1, 2), default=1,
                        help="1 = Tet4 (legacy default), 2 = Tet10 (accurate in bending)")
    parser.add_argument("--convergence", action="store_true", help="Also run refined mesh (0.65x element size) for convergence check")
    args = parser.parse_args()

    E_mpa = args.modulus_gpa * 1000.0
    try:
        coarse, mesher = solve_cantilever(args.step_file, args.load_n, E_mpa, args.poisson, args.yield_mpa,
                                          args.mesh_size_mm, args.order)
        active, conv_info = coarse, None
        if args.convergence:
            fine, _ = solve_cantilever(args.step_file, args.load_n, E_mpa, args.poisson, args.yield_mpa,
                                       args.mesh_size_mm * 0.65, args.order)
            delta = abs(fine["mean_tip_z_deflection_mm"] - coarse["mean_tip_z_deflection_mm"]) \
                / max(fine["mean_tip_z_deflection_mm"], 1e-9) * 100.0
            conv_info = {"coarse": coarse, "fine": fine, "deflection_change_pct": round(delta, 3)}
            active = fine
    except fea.FeaError as exc:
        parser.exit(1, f"fea_check: {exc}\n")

    sf_p99 = args.yield_mpa / max(active["p99_von_mises_mpa"], 1e-9)
    sf_max = args.yield_mpa / max(active["max_von_mises_mpa"], 1e-9)
    sf_pass = sf_p99 >= args.min_sf
    defl_pass = True if args.max_deflection_mm is None else (active["max_displacement_mm"] <= args.max_deflection_mm)
    eq_pass = active["equilibrium_rel_error"] < 1e-4
    passed = sf_pass and defl_pass and eq_pass
    report = {
        "step_file": str(args.step_file),
        "gmsh_version": mesher,
        "material": {"modulus_gpa": args.modulus_gpa, "poisson": args.poisson, "yield_mpa": args.yield_mpa},
        "load_n": args.load_n,
        "result": active,
        "safety_factor_p99": round(sf_p99, 4),
        "safety_factor_peak": round(sf_max, 4),
        "convergence": conv_info,
        "equilibrium_pass": eq_pass,
        "safety_factor_pass": sf_pass,
        "deflection_pass": defl_pass,
        "pass": passed,
    }
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

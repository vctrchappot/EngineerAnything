#!/usr/bin/env python3
"""Multidisciplinary Design Optimization (MDO), Pareto Frontier, TOPSIS & Sensitivity Engine.

Capabilities:
  - optimize:    Seeded Latin Hypercube Design-of-Experiments (DoE) + constraint filtering +
                 exact non-dominated Pareto front extraction + TOPSIS multi-criteria ranking +
                 local pattern-search refinement + OAT normalized sensitivity analysis +
                 quantitative delta vs. baseline proposal.
  - trade-study: Quantitative weighted TOPSIS architecture comparison across discrete design concepts.

Supports built-in physics evaluators (structural-beam, heatsink, battery-powertrain, optics-camera)
or any product-composition-v1 JSON file. Pure Python stdlib core (100% deterministic with --seed).
Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DOMAINS_DIR = SCRIPTS_DIR / "domains"
for d in (SCRIPTS_DIR, DOMAINS_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import checks  # noqa: E402
import compose_runtime  # noqa: E402
import optics_imaging  # noqa: E402
import power_battery  # noqa: E402
import thermo_fluids  # noqa: E402


def latin_hypercube_samples(variables, n_samples, seed=42):
    """Deterministic seeded Latin Hypercube Sampling supporting float and int variables."""
    rng = random.Random(seed)
    n_vars = len(variables)
    cols = []
    for var in variables:
        lo, hi = float(var["min"]), float(var["max"])
        if hi < lo:
            raise ValueError(f"Variable {var['name']}: max < min")
        perm = list(range(n_samples))
        rng.shuffle(perm)
        col = []
        for idx in perm:
            u = (idx + rng.random()) / n_samples
            val = lo + u * (hi - lo)
            if var.get("type") == "int":
                val = int(round(val))
                val = max(int(round(lo)), min(int(round(hi)), val))
            else:
                val = round(val, 6)
            col.append(val)
        cols.append(col)

    samples = []
    for i in range(n_samples):
        samples.append({variables[j]["name"]: cols[j][i] for j in range(n_vars)})
    return samples


def _dominates(a_objs, b_objs, objectives):
    """Return True if candidate A Pareto-dominates B."""
    strictly_better = False
    for obj in objectives:
        name = obj["name"]
        va, vb = float(a_objs[name]), float(b_objs[name])
        if obj["direction"] == "minimize":
            if va > vb + 1e-12:
                return False
            if va < vb - 1e-12:
                strictly_better = True
        else:
            if va < vb - 1e-12:
                return False
            if va > vb + 1e-12:
                strictly_better = True
    return strictly_better


def extract_pareto_front(feasible_candidates, objectives):
    """Extract exact non-dominated Pareto-optimal subset from feasible candidates."""
    front = []
    for i, cand_a in enumerate(feasible_candidates):
        dominated = False
        for j, cand_b in enumerate(feasible_candidates):
            if i == j:
                continue
            if _dominates(cand_b["objectives"], cand_a["objectives"], objectives):
                dominated = True
                break
        if not dominated:
            front.append(cand_a)
    return front


def rank_topsis(candidates, objectives):
    """Rank candidates via vector-normalized TOPSIS multi-criteria closeness score in [0, 1]."""
    if not candidates:
        return []
    weights = [float(o.get("weight", 1.0)) for o in objectives]
    w_sum = sum(weights) or 1.0
    weights = [w / w_sum for w in weights]

    # Vector normalize each objective column
    norms = {}
    for o in objectives:
        name = o["name"]
        ss = sum(float(c["objectives"][name]) ** 2 for c in candidates)
        norms[name] = math.sqrt(ss) if ss > 1e-18 else 1.0

    weighted_rows = []
    for c in candidates:
        row = []
        for idx, o in enumerate(objectives):
            row.append((float(c["objectives"][o["name"]]) / norms[o["name"]]) * weights[idx])
        weighted_rows.append(row)

    ideal_best = []
    ideal_worst = []
    for idx, o in enumerate(objectives):
        col = [r[idx] for r in weighted_rows]
        if o["direction"] == "minimize":
            ideal_best.append(min(col))
            ideal_worst.append(max(col))
        else:
            ideal_best.append(max(col))
            ideal_worst.append(min(col))

    scored = []
    for c, row in zip(candidates, weighted_rows):
        d_best = math.sqrt(sum((row[i] - ideal_best[i]) ** 2 for i in range(len(objectives))))
        d_worst = math.sqrt(sum((row[i] - ideal_worst[i]) ** 2 for i in range(len(objectives))))
        score = d_worst / (d_best + d_worst) if (d_best + d_worst) > 1e-15 else 1.0
        scored.append({**c, "topsis_score": round(score, 5)})

    scored.sort(key=lambda x: -x["topsis_score"])
    return scored


def _build_evaluator(problem):
    """Return callable(params_dict) -> (feasible: bool, objectives_dict, metrics_dict, violation_count: int)."""
    ptype = problem["evaluator"]
    fixed = problem.get("fixed", {})

    if ptype == "structural-beam":
        def eval_beam(x):
            spec = {**fixed, **x}
            res = checks.structural_beam_check(spec)
            rho_kg_m3 = float(fixed.get("density_kg_m3", 2700.0))
            cost_per_kg = float(fixed.get("cost_per_kg_usd", 8.5))
            vol_m3 = (float(spec["length_mm"]) * float(spec["width_mm"]) * float(spec["thickness_mm"])) * 1e-9
            mass_g = vol_m3 * rho_kg_m3 * 1000.0
            mat_cost = (mass_g / 1000.0) * cost_per_kg
            objs = {
                "mass_g": round(mass_g, 3),
                "material_cost_usd": round(mat_cost, 4),
                "safety_factor": res["safety_factor"],
                "max_deflection_mm": res["max_deflection_mm"],
            }
            viols = (0 if res["safety_factor_pass"] else 1) + (0 if res["deflection_pass"] else 1)
            return res["pass"], objs, {**res, "mass_g": objs["mass_g"], "material_cost_usd": objs["material_cost_usd"]}, viols
        return eval_beam

    if ptype == "heatsink":
        def eval_hs(x):
            spec = {**fixed, **x}
            res = thermo_fluids.analyze_heatsink(spec)
            m = res["metrics"]
            objs = {
                "mass_g": float(m.get("mass_g", 1e6)),
                "junction_temp_c": float(m.get("junction_temp_c", 999.0)),
                "margin_c": float(m.get("margin_c", -999.0)),
                "channel_dp_pa": float(m.get("channel_dp_pa", 1e6)),
            }
            return res["pass"], objs, m, res["blocking_count"]
        return eval_hs

    if ptype == "battery-powertrain":
        def eval_pwr(x):
            ns = int(round(x["series_cells"]))
            np_ = int(round(x["parallel_cells"]))
            bat_spec = {
                **fixed.get("battery", {}),
                "series_cells": ns,
                "parallel_cells": np_,
            }
            bat = power_battery.analyze_battery_pack(bat_spec)
            vin = bat["metrics"]["nominal_v"]
            vout = float(fixed.get("vout_v", 12.0))
            p_cont = float(bat_spec["continuous_load_w"])
            iout = p_cont / vout
            buck_spec = {
                **fixed.get("buck", {}),
                "vin_v": vin,
                "vout_v": vout,
                "iout_a": iout,
                "inductance_uh": float(x["inductance_uh"]),
                "fsw_khz": float(x["fsw_khz"]),
            }
            if vin <= vout + 0.5:
                return False, {"pack_mass_kg": 99.0, "efficiency_pct": 0.0, "runtime_h": 0.0, "cell_cost_usd": 9999.0}, {"error": "Vin <= Vout"}, 2
            buck = power_battery.analyze_buck_converter(buck_spec)
            cell_usd = float(fixed.get("cell_unit_cost_usd", 4.5))
            objs = {
                "pack_mass_kg": bat["metrics"]["pack_mass_kg"],
                "efficiency_pct": buck["metrics"]["efficiency_pct"],
                "runtime_h": bat["metrics"]["runtime_h"],
                "cell_cost_usd": round(ns * np_ * cell_usd, 2),
                "junction_temp_c": buck["metrics"]["junction_temp_c"],
            }
            viols = bat["blocking_count"] + buck["blocking_count"]
            return (bat["pass"] and buck["pass"]), objs, {"battery": bat["metrics"], "buck": buck["metrics"]}, viols
        return eval_pwr

    if ptype == "optics-camera":
        def eval_opt(x):
            spec = {**fixed, **x}
            try:
                res = optics_imaging.analyze_imaging_system(spec)
            except ValueError:
                return False, {"dof_total_mm": 0.0, "airy_disk_um": 999.0, "mm_per_px": 999.0}, {}, 2
            m = res["metrics"]
            dof = m["dof_total_mm"]
            dof_num = 1e5 if dof == "inf" else float(dof)
            objs = {
                "dof_total_mm": dof_num,
                "airy_disk_um": float(m["airy_disk_um"]),
                "mm_per_px": float(m["mm_per_px"]),
                "fov_width_mm": float(m["fov_width_mm"]),
            }
            return res["pass"], objs, m, res["blocking_count"]
        return eval_opt

    if ptype == "composition":
        comp_path = Path(problem["composition_path"])
        if not comp_path.is_absolute():
            comp_path = (SCRIPTS_DIR.parent / comp_path).resolve()
        comp_data = json.loads(comp_path.read_text(encoding="utf-8"))
        obj_extractors = problem["objective_extractors"]

        def eval_comp(x):
            impact = compose_runtime.propagate_and_impact(comp_data, overrides=x)
            env = impact["resolved_parameters"]
            stage_res = {}
            viols = 0
            for st in comp_data["stages"]:
                sp = compose_runtime._resolve_value(st["spec"], env)
                r = compose_runtime._eval_builtin(st["evaluator"], sp)
                stage_res[st["id"]] = r["metrics"]
                viols += r["blocking_count"]
            objs = {}
            for oname, path_spec in obj_extractors.items():
                st_id, metric_key = path_spec.split(".", 1)
                objs[oname] = float(stage_res[st_id][metric_key])
            return (viols == 0), objs, stage_res, viols
        return eval_comp

    raise ValueError(f"Unsupported MDO evaluator {ptype!r}")


def _local_pattern_refine(best_params, variables, objectives, eval_fn, steps=20):
    """Deterministic coordinate pattern-search local refinement on continuous variables."""
    current_x = dict(best_params)
    ok, cur_objs, cur_m, _ = eval_fn(current_x)
    if not ok:
        return current_x, cur_objs, cur_m

    # Scalar weighted objective anchored around initial values for local polishing
    weights = [float(o.get("weight", 1.0)) for o in objectives]
    w_sum = sum(weights) or 1.0
    weights = [w / w_sum for w in weights]
    scales = {o["name"]: max(abs(float(cur_objs[o["name"]])), 1e-6) for o in objectives}

    def scalar(objs):
        s = 0.0
        for w, o in zip(weights, objectives):
            v = float(objs[o["name"]]) / scales[o["name"]]
            s += w * (v if o["direction"] == "minimize" else -v)
        return s

    cur_score = scalar(cur_objs)
    step_frac = 0.08
    for _ in range(steps):
        improved = False
        for var in variables:
            if var.get("type") == "int":
                continue
            name = var["name"]
            lo, hi = float(var["min"]), float(var["max"])
            delta = (hi - lo) * step_frac
            for sign in (-1.0, 1.0):
                cand = dict(current_x)
                cand[name] = round(max(lo, min(hi, float(current_x[name]) + sign * delta)), 6)
                if cand[name] == current_x[name]:
                    continue
                c_ok, c_objs, c_m, _ = eval_fn(cand)
                if c_ok and scalar(c_objs) < cur_score - 1e-9:
                    current_x, cur_objs, cur_m, cur_score = cand, c_objs, c_m, scalar(c_objs)
                    improved = True
        if not improved:
            step_frac *= 0.5
            if step_frac < 0.002:
                break
    return current_x, cur_objs, cur_m


def _oat_sensitivity(opt_params, opt_objs, variables, objectives, eval_fn, delta_frac=0.05):
    """Compute normalized one-at-a-time elasticity (df/f) / (dx/x) around the optimum."""
    sens = {}
    for var in variables:
        name = var["name"]
        lo, hi = float(var["min"]), float(var["max"])
        x0 = float(opt_params[name])
        if var.get("type") == "int":
            step = 1.0
        else:
            step = max((hi - lo) * delta_frac, 1e-4)
        xp = min(hi, x0 + step)
        xm = max(lo, x0 - step)
        if var.get("type") == "int":
            xp, xm = int(round(xp)), int(round(xm))
        if xp == xm:
            continue
        p_plus = {**opt_params, name: xp}
        p_minus = {**opt_params, name: xm}
        _, o_plus, _, _ = eval_fn(p_plus)
        _, o_minus, _, _ = eval_fn(p_minus)
        dx = float(xp) - float(xm)
        var_sens = {}
        for o in objectives:
            oname = o["name"]
            f0 = float(opt_objs[oname])
            df = float(o_plus[oname]) - float(o_minus[oname])
            if abs(f0) > 1e-9 and abs(x0) > 1e-9:
                elast = (df / f0) / (dx / x0)
            else:
                elast = df / max(dx, 1e-9)
            var_sens[oname] = round(elast, 4)
        sens[name] = var_sens
    return sens


def run_optimization(problem):
    """Execute full MDO workflow: DoE -> Feasibility -> Pareto -> TOPSIS -> Refine -> Sensitivity."""
    variables = problem["variables"]
    objectives = problem["objectives"]
    n_samples = int(problem.get("n_samples", 120))
    seed = int(problem.get("seed", 42))
    eval_fn = _build_evaluator(problem)

    samples = latin_hypercube_samples(variables, n_samples, seed=seed)
    # Include baseline point in sample pool if provided so comparison is apples-to-apples
    baseline_params = problem.get("baseline")
    baseline_eval = None
    if baseline_params:
        b_ok, b_objs, b_metrics, b_viols = eval_fn(baseline_params)
        baseline_eval = {
            "params": baseline_params,
            "feasible": b_ok,
            "objectives": b_objs,
            "violation_count": b_viols,
        }

    feasible = []
    infeasible = []
    for x in samples:
        ok, objs, metrics, viols = eval_fn(x)
        entry = {"params": x, "objectives": objs, "violation_count": viols}
        if ok:
            feasible.append(entry)
        else:
            infeasible.append(entry)

    if not feasible:
        infeasible.sort(key=lambda e: e["violation_count"])
        best_infeas = infeasible[0] if infeasible else None
        findings = [{
            "id": "MDO-INFEAS-001",
            "severity": "block",
            "issue": f"Zero feasible designs found across {n_samples} Latin Hypercube samples (constraints over-constrained).",
            "recommendation": "Relax conflicting design constraints or widen parameter bounds; never fabricate a passing design.",
        }]
        return cap_rt.make_adapter_result(
            capability_id="sim.mdo.optimize",
            passed=False,
            status="fail",
            metrics={
                "problem": problem.get("name", "mdo"),
                "samples_evaluated": n_samples,
                "feasible_count": 0,
                "pareto_count": 0,
                "least_violated_candidate": best_infeas,
                "baseline": baseline_eval,
                "verification_tier": "deterministic-analytic",
            },
            findings=findings,
            provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything v5 MDO Engine (LHS + Pareto + TOPSIS)"},
        )

    pareto = extract_pareto_front(feasible, objectives)
    ranked = rank_topsis(pareto, objectives)
    top_pareto = ranked[0]

    # Local continuous refinement around top TOPSIS Pareto solution
    ref_x, ref_objs, ref_metrics = _local_pattern_refine(top_pareto["params"], variables, objectives, eval_fn)
    sensitivity = _oat_sensitivity(ref_x, ref_objs, variables, objectives, eval_fn)

    # Quantitative delta vs baseline
    improvement_vs_baseline = None
    if baseline_eval:
        deltas = {}
        for o in objectives:
            oname = o["name"]
            b_val = float(baseline_eval["objectives"][oname])
            o_val = float(ref_objs[oname])
            if abs(b_val) > 1e-9:
                if o["direction"] == "minimize":
                    pct = ((b_val - o_val) / abs(b_val)) * 100.0
                else:
                    pct = ((o_val - b_val) / abs(b_val)) * 100.0
                deltas[oname] = {
                    "baseline": b_val,
                    "optimized": o_val,
                    "improvement_pct": round(pct, 2),
                }
        improvement_vs_baseline = {
            "baseline_feasible": baseline_eval["feasible"],
            "optimized_feasible": True,
            "objective_deltas": deltas,
        }

    return cap_rt.make_adapter_result(
        capability_id="sim.mdo.optimize",
        passed=True,
        metrics={
            "problem": problem.get("name", "mdo"),
            "evaluator": problem["evaluator"],
            "seed": seed,
            "samples_evaluated": n_samples,
            "feasible_count": len(feasible),
            "feasibility_rate_pct": round((len(feasible) / n_samples) * 100.0, 2),
            "pareto_count": len(pareto),
            "top_pareto_candidates": ranked[:5],
            "recommended_optimum": {
                "params": ref_x,
                "objectives": ref_objs,
                "metrics": ref_metrics,
            },
            "sensitivity_elasticities": sensitivity,
            "baseline_comparison": improvement_vs_baseline,
            "verification_tier": "deterministic-analytic",
        },
        findings=[],
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything v5 MDO Engine (LHS + Pareto + TOPSIS + OAT sensitivity; escalate to OpenMDAO/pymoo/SALib for large-scale gradient/Sobol problems)"},
    )


def run_trade_study(spec):
    """Weighted TOPSIS architecture trade study across discrete engineering options."""
    criteria = spec["criteria"]
    alternatives = spec["alternatives"]
    if len(alternatives) < 2:
        raise ValueError("Trade study requires at least 2 alternatives")
    cands = [{"name": a["name"], "objectives": a["scores"], "notes": a.get("notes", "")} for a in alternatives]
    ranked = rank_topsis(cands, criteria)
    return cap_rt.make_adapter_result(
        capability_id="sim.mdo.trade-study",
        passed=True,
        metrics={
            "study_name": spec.get("name", "architecture-trade-study"),
            "winner": ranked[0]["name"],
            "winner_score": ranked[0]["topsis_score"],
            "ranking": ranked,
            "verification_tier": "deterministic-analytic",
        },
        findings=[],
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything v5 Weighted TOPSIS Trade-Study Engine"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("optimize", help="Run MDO DoE, Pareto front, TOPSIS ranking & sensitivity analysis").add_argument("problem", type=Path)
    sub.add_parser("trade-study", help="Run weighted TOPSIS trade study across discrete architectures").add_argument("spec", type=Path)
    args = ap.parse_args()
    try:
        data = json.loads((args.problem if args.cmd == "optimize" else args.spec).read_text(encoding="utf-8"))
        res = run_optimization(data) if args.cmd == "optimize" else run_trade_study(data)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"mdo_optimizer: {exc}\n")


if __name__ == "__main__":
    main()

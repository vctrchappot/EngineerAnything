#!/usr/bin/env python3
"""Cross-Disciplinary Capability Composition, Constraint Propagation & Selective Revalidation Engine.

Allows EngineerAnything to compose multi-discipline product workflows, propagate parameter changes
across mechanical, electrical, power, thermal, optical, metrology, firmware, and cost domains,
identify affected artifacts, and selectively revalidate only impacted verification stages.

Uses a strict AST-whitelisted expression evaluator (never raw eval()).
Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import ast
import json
import math
import operator
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DOMAINS_DIR = SCRIPTS_DIR / "domains"
for d in (SCRIPTS_DIR, DOMAINS_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import capability_runtime as cap_rt  # noqa: E402
import checks  # noqa: E402
import metrology_qa  # noqa: E402
import optics_imaging  # noqa: E402
import power_battery  # noqa: E402
import thermo_fluids  # noqa: E402

_SAFE_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_SAFE_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_SAFE_FUNCS = {
    "min": min, "max": max, "abs": abs, "round": round,
    "sqrt": math.sqrt, "ceil": math.ceil, "floor": math.floor, "log": math.log,
}


def safe_eval_expr(expr, env):
    """Evaluate a pure arithmetic expression using an AST whitelist (zero code execution risk)."""
    # Replace dotted parameter names with safe identifier tokens for Python AST parsing
    token_map = {}
    rewritten = str(expr)
    for idx, key in enumerate(sorted(env.keys(), key=len, reverse=True)):
        if "." in key and key in rewritten:
            tok = f"__p{idx}__"
            token_map[tok] = env[key]
            rewritten = rewritten.replace(key, tok)

    tree = ast.parse(rewritten, mode="eval")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in token_map:
                return float(token_map[node.id])
            if node.id in env:
                return float(env[node.id])
            raise ValueError(f"Unknown parameter {node.id!r} in expression {expr!r}")
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            return _SAFE_BINOPS[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY:
            return _SAFE_UNARY[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            args = [_eval(a) for a in node.args]
            return float(_SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"Disallowed AST node {type(node).__name__} in expression {expr!r}")

    return _eval(tree)


def _eval_builtin(evaluator_name, spec):
    """Dispatch a composition stage to its deterministic engineering evaluator."""
    if evaluator_name == "battery-pack":
        return power_battery.analyze_battery_pack(spec)
    if evaluator_name == "buck-converter":
        return power_battery.analyze_buck_converter(spec)
    if evaluator_name == "heatsink":
        return thermo_fluids.analyze_heatsink(spec)
    if evaluator_name == "duct-flow":
        return thermo_fluids.analyze_duct_flow(spec)
    if evaluator_name == "imaging":
        return optics_imaging.analyze_imaging_system(spec)
    if evaluator_name == "abcd-trace":
        return optics_imaging.trace_abcd(spec)
    if evaluator_name == "iso286":
        return metrology_qa.analyze_iso286_fit(spec)
    if evaluator_name == "spc":
        return metrology_qa.analyze_spc(spec)
    if evaluator_name == "flatness":
        return metrology_qa.analyze_flatness(spec)
    if evaluator_name == "structural-beam":
        raw = checks.structural_beam_check(spec)
        return cap_rt.make_adapter_result(
            "sim.structural.beam", raw["pass"], raw,
            [] if raw["pass"] else [{"id": "COMP-STR-001", "severity": "block", "issue": f"Beam check failed (SF={raw['safety_factor']}, defl={raw['max_deflection_mm']} mm)", "recommendation": "Increase beam thickness/width or upgrade alloy."}],
        )
    if evaluator_name == "thermal-network":
        raw = checks.thermal_network_check(spec)
        return cap_rt.make_adapter_result(
            "sim.thermal.network", raw["pass"], raw,
            [] if raw["pass"] else [{"id": "COMP-THM-001", "severity": "block", "issue": f"Thermal network margin failed (Tj={raw['junction_temp_c']} C, margin={raw['margin_c']} C)", "recommendation": "Lower R_sa or power dissipation."}],
        )
    if evaluator_name == "control-sim":
        raw = checks.control_sim_check(spec)
        return cap_rt.make_adapter_result(
            "sim.control.pid", raw["pass"], raw,
            [] if raw["pass"] else [{"id": "COMP-PID-001", "severity": "block", "issue": f"PID stability/performance failed (overshoot={raw['overshoot_pct']}%, ss_err={raw['steady_state_error']})", "recommendation": "Re-tune PID gains Kp/Ki/Kd."}],
        )
    if evaluator_name == "circuit":
        raw = checks.circuit_check(spec)
        return cap_rt.make_adapter_result(
            "eda.circuit.sizing", raw["pass"], raw,
            [] if raw["pass"] else [{"id": "COMP-CIR-001", "severity": "block", "issue": "Circuit divider/derating/ampacity check failed", "recommendation": "Adjust resistor ratings or trace width."}],
        )
    if evaluator_name == "tolerance":
        raw = checks.tolerance_stack(spec)
        ok = bool(raw["worst_case_pass"])
        return cap_rt.make_adapter_result(
            "cad.tolerance.stackup", ok, raw,
            [] if ok else [{"id": "COMP-TOL-001", "severity": "block", "issue": f"Worst-case tolerance stackup failed ({raw['worst_case_min']}..{raw['worst_case_max']})", "recommendation": "Tighten key dimensional tolerances or widen nominal clearance."}],
        )
    raise ValueError(f"Unknown composition evaluator {evaluator_name!r}")


def _resolve_value(val, param_env):
    if isinstance(val, str) and val.startswith("$"):
        expr = val[1:].strip()
        if expr in param_env:
            return param_env[expr]
        return safe_eval_expr(expr, param_env)
    if isinstance(val, dict):
        return {k: _resolve_value(v, param_env) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve_value(x, param_env) for x in val]
    return val


def propagate_and_impact(comp, overrides=None, changed_params=None):
    """Propagate parameter values through couplings and compute transitive impact cone."""
    params = {k: v["value"] for k, v in comp.get("parameters", {}).items()}
    overrides = dict(overrides or {})
    for k, v in overrides.items():
        if k not in params:
            raise ValueError(f"Unknown override parameter {k!r}")
        params[k] = v

    seed_changed = set(changed_params or []) | set(overrides.keys())
    impacted_params = set(seed_changed)
    derived_values = {}
    affected_disciplines = set()
    affected_artifacts = set()

    for p in seed_changed:
        meta = comp.get("parameters", {}).get(p, {})
        if meta.get("discipline"):
            affected_disciplines.add(meta["discipline"])

    # Topological single-pass (iterative fixed point up to len(couplings)+1) propagation
    couplings = comp.get("couplings", [])
    for c in couplings:
        target = c["target_param"]
        val = safe_eval_expr(c["formula"], params)
        params[target] = round(val, 6)
        derived_values[target] = params[target]
        if any(src in impacted_params for src in c.get("source_params", [])):
            impacted_params.add(target)
            affected_disciplines.update(c.get("affected_disciplines", []))
            affected_artifacts.update(c.get("affected_artifacts", []))

    stages = comp.get("stages", [])
    if not seed_changed:
        affected_stage_ids = [s["id"] for s in stages]
        skipped_stage_ids = []
        for s in stages:
            affected_disciplines.add(s["discipline"])
            affected_artifacts.update(s.get("artifacts", []))
    else:
        affected_set = set()
        # Direct parameter dependence
        for s in stages:
            if any(p in impacted_params for p in s.get("depends_on_params", [])):
                affected_set.add(s["id"])
        # Transitive stage-to-stage dependence
        changed = True
        while changed:
            changed = False
            for s in stages:
                if s["id"] not in affected_set and any(dep in affected_set for dep in s.get("depends_on_stages", [])):
                    affected_set.add(s["id"])
                    changed = True
        affected_stage_ids = [s["id"] for s in stages if s["id"] in affected_set]
        skipped_stage_ids = [s["id"] for s in stages if s["id"] not in affected_set]
        for s in stages:
            if s["id"] in affected_set:
                affected_disciplines.add(s["discipline"])
                affected_artifacts.update(s.get("artifacts", []))

    return {
        "resolved_parameters": params,
        "derived_parameters": derived_values,
        "seed_changed_params": sorted(seed_changed),
        "impacted_params": sorted(impacted_params),
        "affected_disciplines": sorted(affected_disciplines),
        "affected_artifacts": sorted(affected_artifacts),
        "affected_stages": affected_stage_ids,
        "skipped_stages": skipped_stage_ids,
        "selective_savings_pct": round((len(skipped_stage_ids) / max(len(stages), 1)) * 100.0, 2),
    }


def run_composition(comp_path, overrides=None, changed_params=None, dry_run=False):
    """Execute a full or selectively revalidated cross-disciplinary product composition."""
    comp_path = Path(comp_path)
    comp = json.loads(comp_path.read_text(encoding="utf-8"))
    impact = propagate_and_impact(comp, overrides=overrides, changed_params=changed_params)
    env = impact["resolved_parameters"]

    stage_results = {}
    findings = []
    if not dry_run:
        affected = set(impact["affected_stages"])
        for stage in comp.get("stages", []):
            if stage["id"] not in affected:
                continue
            spec = _resolve_value(stage["spec"], env)
            res = _eval_builtin(stage["evaluator"], spec)
            stage_results[stage["id"]] = {
                "capability_id": stage["capability_id"],
                "discipline": stage["discipline"],
                "pass": res["pass"],
                "status": res["status"],
                "metrics": res["metrics"],
                "findings": res["findings"],
            }
            for f in res["findings"]:
                findings.append({
                    **f,
                    "stage": stage["id"],
                    "discipline": stage["discipline"],
                })

    all_passed = all(r["pass"] for r in stage_results.values()) if stage_results else True
    return cap_rt.make_adapter_result(
        capability_id="sys.compose.propagate",
        passed=all_passed,
        metrics={
            "composition_id": comp["id"],
            "composition_name": comp["name"],
            "mode": "dry-run-impact" if dry_run else ("selective-revalidation" if impact["seed_changed_params"] else "full-validation"),
            "stages_total": len(comp.get("stages", [])),
            "stages_executed": len(stage_results),
            "stages_skipped": len(impact["skipped_stages"]),
            "selective_savings_pct": impact["selective_savings_pct"],
            "impact": impact,
            "stage_results": stage_results,
            "verification_tier": "deterministic-analytic",
        },
        findings=findings,
        evidence_artifacts=[str(comp_path)],
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything v5 Cross-Discipline Composition Engine"},
    )


def _parse_overrides(pairs):
    out = {}
    for item in (pairs or []):
        if "=" not in item:
            raise ValueError(f"Invalid override {item!r} (expected key=value)")
        k, v = item.split("=", 1)
        try:
            out[k.strip()] = float(v.strip())
        except ValueError:
            out[k.strip()] = v.strip()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name in ("run", "impact"):
        p = sub.add_parser(name, help="Run composition or dry-run change-impact analysis")
        p.add_argument("composition", type=Path)
        p.add_argument("--set", dest="overrides", action="append", default=[], help="Override param as key=value")
        p.add_argument("--changed", action="append", default=[], help="Mark parameter as modified for selective revalidation")

    args = ap.parse_args()
    try:
        overrides = _parse_overrides(args.overrides)
        res = run_composition(
            args.composition,
            overrides=overrides,
            changed_params=args.changed,
            dry_run=(args.cmd == "impact"),
        )
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"compose_runtime: {exc}\n")


if __name__ == "__main__":
    main()

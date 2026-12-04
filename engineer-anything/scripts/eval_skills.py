#!/usr/bin/env python3
"""Cross-Client Skill Discovery, Token-Budget & Bilingual Prompt-Routing Eval Harness (v4)."""
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
REPO_ROOT = SKILL_DIR.parent

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402

SKILLS = (
    "engineer-anything",
    "parametric-cad",
    "cgi-3d-assets",
    "additive-manufacturing",
    "subtractive-manufacturing",
    "pcb-electronics",
    "embedded-firmware",
    "software-interfaces",
    "engineering-simulation",
    "robotics-mechatronics",
    "systems-industrial-design",
)

# Bilingual (EN + DE) representative user prompts -> expected domain skill(s) activated alongside engineer-anything
EVAL_PROMPTS = [
    ("Create a stealth fighter jet 3D model for After Effects with PBR materials", ["cgi-3d-assets"]),
    ("Erstelle ein Low-Poly Game Asset Kit mit sauberen UVs für Blender und Unreal", ["cgi-3d-assets"]),
    ("Design a parametric 3D-printable PETG bracket for a 12 mm cable bundle", ["parametric-cad", "additive-manufacturing"]),
    ("Konstruiere ein wasserdichtes SLA-Resin-Gehäuse mit O-Ring-Nut", ["parametric-cad", "additive-manufacturing"]),
    ("Generate a 6061-T6 CNC milled mounting flange with DXF and ISO drawing", ["parametric-cad", "subtractive-manufacturing"]),
    ("Schneide einen 3K-Carbon-FPV-Drohnenrahmen per CNC und prüfe die Propeller-Freigängigkeit", ["subtractive-manufacturing", "robotics-mechatronics"]),
    ("Design a 4-layer USB-C ESP32 sensor PCB in KiCad with Gerbers and BOM", ["pcb-electronics"]),
    ("Entwickle einen Schaltplan und ein PCB-Layout mit ERC/DRC und SPICE-Filterprüfung", ["pcb-electronics", "engineering-simulation"]),
    ("Write Zephyr or PlatformIO PID firmware with host unit tests for an MCU", ["embedded-firmware"]),
    ("Build a local WebSocket dashboard and serial bridge to monitor device telemetry", ["software-interfaces"]),
    ("Run a 3D FEA structural stress and thermal resistance check on this aluminum bracket", ["engineering-simulation"]),
    ("Size BLDC motors, URDF kinematics, and E-stop safety for a 4-DOF robot arm", ["robotics-mechatronics"]),
    ("Perform a trade study, FMEA, ergonomics and CE/FCC compliance plan for our handheld product", ["systems-industrial-design"]),
]

# v3.1 FDM workflows (DE + EN)
FDM_PROMPTS = [
    ("Verbessere diese STL, damit sie sauber druckt", ["parametric-cad", "additive-manufacturing"]),
    ("Improve this STL so it prints without supports", ["parametric-cad", "additive-manufacturing"]),
    ("Die Halterung ist zu groß für meinen Drucker", ["parametric-cad", "additive-manufacturing"]),
    ("The mount is too big for my printer's build volume", ["parametric-cad", "additive-manufacturing"]),
    ("Monitor im Kofferdeckel befestigen, Halterung soll gedruckt werden", ["parametric-cad", "additive-manufacturing"]),
    ("Mount a monitor inside a suitcase lid with a 3D-printed bracket", ["parametric-cad", "additive-manufacturing"]),
    ("FEM-Vergleich von Varianten der gedruckten Halterung", ["parametric-cad", "additive-manufacturing", "engineering-simulation"]),
    ("FEM comparison of variants of the printed mount", ["parametric-cad", "additive-manufacturing", "engineering-simulation"]),
]
EVAL_PROMPTS += FDM_PROMPTS

# Product renderings (presentation -> studio), DE + EN
RENDER_PROMPTS = [
    ("Mach bessere Renderings von meiner Halterung", ["cgi-3d-assets"]),
    ("Erstelle eine Explosionsansicht der Baugruppe", ["cgi-3d-assets"]),
    ("Ein Produktbild vom Bauteil für die Projektseite", ["cgi-3d-assets"]),
    ("Better product renderings and an exploded view of the assembly", ["cgi-3d-assets"]),
]
EVAL_PROMPTS += RENDER_PROMPTS

# Discovery budget: v3.0 baseline 903 tokens + 10 %
DISCOVERY_TOKEN_BUDGET = 993

# Retained as explicit v3.x keyword baseline for before/after comparison in eval_ecosystem.py
LEGACY_ROUTING_RULES = {
    "cgi-3d-assets": ("after effects", "fighter jet", "pbr", "low-poly", "blender", "unreal", "unity", "glb", "usd", "uvs", "3d model", "game asset",
                      "rendering", "explosionsansicht", "exploded view", "produktbild", "product shot", "product image"),
    "parametric-cad": ("parametric", "bracket", "enclosure", "gehäuse", "flange", "o-ring", "step", "cad", "reconstruct", "konstruiere",
                       "stl", "halterung", "mount", "verbesser", "improve", "variante", "variant"),
    "additive-manufacturing": ("3d-printable", "petg", "fdm", "sla", "resin", "msla", "slicer", "gcode", "3d-druck", "tpu",
                               "druckt", "drucker", "printer", "prints", "printed", "build volume", "bauraum"),
    "subtractive-manufacturing": ("cnc", "dxf", "laser", "waterjet", "sheet metal", "milled", "6061", "carbon", "blech", "fräs"),
    "pcb-electronics": ("pcb", "kicad", "gerber", "schaltplan", "schematic", "erc", "drc", "usb-c", "bom", "footprint"),
    "embedded-firmware": ("firmware", "zephyr", "platformio", "esp-idf", "mcu", "pid", "stm32", "esp32", "rtos", "microcontroller"),
    "software-interfaces": ("websocket", "dashboard", "serial bridge", "telemetry", "web-interface", "rest api", "mqtt", "ble"),
    "engineering-simulation": ("fea", "spice", "cfd", "thermal", "stress", "deflection", "simulation", "prüfung", "filterprüfung", "gmsh",
                               "fem"),
    "robotics-mechatronics": ("robot", "urdf", "bldc", "e-stop", "kinematics", "drohne", "fpv", "propeller", "actuator", "ros"),
    "systems-industrial-design": ("trade study", "fmea", "ergonomics", "ce/fcc", "compliance", "cmf", "handheld product", "icd"),
}


def legacy_route_prompt(prompt):
    low = prompt.lower()
    return [skill for skill, keywords in LEGACY_ROUTING_RULES.items() if any(k in low for k in keywords)]


def route_prompt(prompt):
    return cap_rt.route_request(prompt, probe_env=False)["active_skills"]


def score_routing(prompts, router_fn):
    results = []
    tp = fp = fn = exact = recall_hits = 0
    for prompt, expected in prompts:
        predicted = router_fn(prompt)
        exp_set, pred_set = set(expected), set(predicted)
        tp += len(exp_set & pred_set)
        fp += len(pred_set - exp_set)
        fn += len(exp_set - pred_set)
        hit = exp_set.issubset(pred_set)
        is_exact = (exp_set == pred_set)
        if hit:
            recall_hits += 1
        if is_exact:
            exact += 1
        results.append({
            "prompt": prompt,
            "expected": expected,
            "predicted": predicted,
            "false_positives": sorted(pred_set - exp_set),
            "false_negatives": sorted(exp_set - pred_set),
            "exact_match": is_exact,
            "pass": hit,
        })
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = (2 * precision * recall) / max(precision + recall, 1e-9)
    return {
        "prompt_count": len(prompts),
        "recall_pass_count": recall_hits,
        "exact_match_count": exact,
        "exact_match_rate": round(exact / max(len(prompts), 1), 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_positive_total": fp,
        "false_negative_total": fn,
        "results": results,
    }


def run_eval():
    budgets = []
    total_frontmatter_words = 0
    budget_ok = True
    for name in SKILLS:
        md = REPO_ROOT / name / "SKILL.md"
        text = md.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
        if not m:
            raise ValueError(f"{name}/SKILL.md missing frontmatter")
        fm_words = len(m.group(1).split())
        body_words = len(m.group(2).split())
        body_lines = len(m.group(2).splitlines())
        total_frontmatter_words += fm_words
        ok = fm_words <= 120 and body_lines < 120
        if not ok:
            budget_ok = False
        budgets.append({"skill": name, "frontmatter_words": fm_words, "body_words": body_words, "body_lines": body_lines, "pass": ok})

    v4_metrics = score_routing(EVAL_PROMPTS, route_prompt)
    v3_baseline = score_routing(EVAL_PROMPTS, legacy_route_prompt)

    prompt_recall = v4_metrics["recall_pass_count"] / len(EVAL_PROMPTS)
    tokens = int(round(total_frontmatter_words * 1.35))
    passed = (budget_ok and prompt_recall == 1.0 and v4_metrics["precision"] >= 0.95
              and tokens <= DISCOVERY_TOKEN_BUDGET)
    return {
        "skill_count": len(SKILLS),
        "total_discovery_frontmatter_words": total_frontmatter_words,
        "estimated_discovery_tokens": tokens,
        "discovery_token_budget": DISCOVERY_TOKEN_BUDGET,
        "budget_pass": budget_ok,
        "prompt_eval_count": len(EVAL_PROMPTS),
        "prompt_eval_passed": v4_metrics["recall_pass_count"],
        "prompt_recall": round(prompt_recall, 4),
        "prompt_precision": v4_metrics["precision"],
        "prompt_f1": v4_metrics["f1"],
        "prompt_exact_match_rate": v4_metrics["exact_match_rate"],
        "baseline_v3_comparison": {
            "v3_precision": v3_baseline["precision"],
            "v3_f1": v3_baseline["f1"],
            "v3_exact_match_rate": v3_baseline["exact_match_rate"],
            "v3_false_positives": v3_baseline["false_positive_total"],
            "v4_false_positives": v4_metrics["false_positive_total"],
        },
        "skill_budgets": budgets,
        "prompt_results": v4_metrics["results"],
        "pass": passed,
    }


def main():
    res = run_eval()
    print(json.dumps(res, indent=2))
    if not res["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

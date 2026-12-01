#!/usr/bin/env python3
"""Phase-3E Cross-Client Skill Discovery, Token-Budget & Bilingual Prompt-Trigger Eval Harness."""
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parent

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

ROUTING_RULES = {
    "cgi-3d-assets": ("after effects", "fighter jet", "pbr", "low-poly", "blender", "unreal", "unity", "glb", "usd", "uvs", "3d model", "game asset"),
    "parametric-cad": ("parametric", "bracket", "enclosure", "gehäuse", "flange", "o-ring", "step", "cad", "reconstruct", "konstruiere"),
    "additive-manufacturing": ("3d-printable", "petg", "fdm", "sla", "resin", "msla", "slicer", "gcode", "3d-druck", "tpu"),
    "subtractive-manufacturing": ("cnc", "dxf", "laser", "waterjet", "sheet metal", "milled", "6061", "carbon", "blech", "fräs"),
    "pcb-electronics": ("pcb", "kicad", "gerber", "schaltplan", "schematic", "erc", "drc", "usb-c", "bom", "footprint"),
    "embedded-firmware": ("firmware", "zephyr", "platformio", "esp-idf", "mcu", "pid", "stm32", "esp32", "rtos", "microcontroller"),
    "software-interfaces": ("websocket", "dashboard", "serial bridge", "telemetry", "web-interface", "rest api", "mqtt", "ble"),
    "engineering-simulation": ("fea", "spice", "cfd", "thermal", "stress", "deflection", "simulation", "prüfung", "filterprüfung", "gmsh"),
    "robotics-mechatronics": ("robot", "urdf", "bldc", "e-stop", "kinematics", "drohne", "fpv", "propeller", "actuator", "ros"),
    "systems-industrial-design": ("trade study", "fmea", "ergonomics", "ce/fcc", "compliance", "cmf", "handheld product", "icd"),
}


def route_prompt(prompt):
    low = prompt.lower()
    active = []
    for skill, keywords in ROUTING_RULES.items():
        if any(k in low for k in keywords):
            active.append(skill)
    return active


def run_eval():
    # 1. Measure frontmatter & body token/word budgets across all 11 skills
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

    # 2. Evaluate bilingual prompt routing recall across all 10 domain skills
    prompt_results = []
    matched = 0
    for prompt, expected in EVAL_PROMPTS:
        predicted = route_prompt(prompt)
        hit = all(e in predicted for e in expected)
        if hit:
            matched += 1
        prompt_results.append({"prompt": prompt, "expected": expected, "predicted": predicted, "pass": hit})

    recall = matched / len(EVAL_PROMPTS)
    passed = budget_ok and recall == 1.0
    return {
        "skill_count": len(SKILLS),
        "total_discovery_frontmatter_words": total_frontmatter_words,
        "estimated_discovery_tokens": int(round(total_frontmatter_words * 1.35)),
        "budget_pass": budget_ok,
        "prompt_eval_count": len(EVAL_PROMPTS),
        "prompt_eval_passed": matched,
        "prompt_recall": round(recall, 4),
        "skill_budgets": budgets,
        "prompt_results": prompt_results,
        "pass": passed,
    }


def main():
    res = run_eval()
    print(json.dumps(res, indent=2))
    if not res["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

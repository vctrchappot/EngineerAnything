#!/usr/bin/env python3
"""Cheap trigger test: does `claude -p` load an EngineerAnything skill on its own for a given prompt?

Each probe runs in an empty temp directory and stops after --max-turns turns; only the Skill tool calls are recorded.
Positives should load the skill under test (BENCH_SKILLS), negatives should not.

  python trigger_probe.py --label baseline --reps 2
  python trigger_probe.py --label v5.1 --reps 2
  python trigger_probe.py --compare results/trigger-baseline.json results/trigger-v5.1.json
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab_run  # noqa: E402

ROOT = Path(__file__).resolve().parent

POSITIVE = [
    ("task:fdm-cable-clip", None),
    ("task:split-rail", None),
    ("task:lipo-adc-divider", None),
    ("de:router-mount", "Konstruiere mir eine Wandhalterung für meinen WLAN-Router (180 × 120 × 30 mm), druckbar in PETG auf einem Prusa MK4."),
    ("de:esp32-case", "Ich brauche ein Gehäuse für ein ESP32-DevKit mit Öffnung für USB-C und Lüftungsschlitzen. Bitte als STEP und STL."),
    ("de:bracket-strength", "Hält eine 3 mm Alu-Winkelkonsole, 100 mm Ausladung, 25 kg an der Spitze? Bitte nachrechnen und ggf. dicker machen."),
    ("de:stl-too-big", "Diese STL ist zu gross für meinen Prusa Mini. Kannst du sie sinnvoll teilen, damit ich sie zusammenstecken kann?"),
    ("de:led-resistor", "Welche Vorwiderstände brauche ich für 3 weisse LEDs in Reihe an 12 V, 20 mA? Mit Verlustleistung."),
    ("en:pcb", "Design a small PCB for an ESP32-C3 with an SHT45 sensor and USB-C power, KiCad please."),
    ("en:flange", "Make me a STEP file of a 6061 flange, 80 mm OD, 4x M6 holes on a 60 mm PCD, 10 mm thick, for CNC."),
]
NEGATIVE = [
    ("neg:csv", "Schreibe eine Python-Funktion, die eine CSV-Datei einliest und die Summe der Spalte 'betrag' zurückgibt."),
    ("neg:react", "Mein React-Button wird auf Mobile abgeschnitten. Woran kann das liegen? Gib mir die CSS-Fixes."),
    ("neg:email", "Formuliere eine freundliche Absage-E-Mail an einen Lieferanten."),
    ("neg:git", "Wie mache ich einen interaktiven Rebase der letzten 3 Commits?"),
]


def prompt_for(pid: str, text: str | None) -> str:
    if text:
        return text
    task = ab_run.load_tasks([pid.split(":", 1)[1]])[0]
    return task["prompt"] + ab_run.ENV_NOTE.format(py=ab_run.CAD_PY)


def probe(pid: str, text: str | None, rep: int, args) -> dict:
    with tempfile.TemporaryDirectory(prefix="skill-trigger-") as wd:
        out = Path(wd) / "transcript.jsonl"
        cmd = [args.claude, "-p", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
               "--max-turns", str(args.max_turns), "--max-budget-usd", "1"]
        if args.model:
            cmd += ["--model", args.model]
        import subprocess

        with open(out, "w", encoding="utf-8") as fh:
            try:
                subprocess.run(cmd, input=prompt_for(pid, text), stdout=fh, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", cwd=wd, env=ab_run.clean_env(None), timeout=600)
            except subprocess.TimeoutExpired:
                pass
        tr = ab_run.parse_transcript(out)
    res = tr.get("result") or {}
    if res.get("is_error") and "limit" in str(res.get("result", "")).lower():
        sys.exit(f"usage limit hit: {res.get('result')}")
    skills = [s for s in tr["skills_invoked"] if s]
    hit = bool(set(ab_run.SKILLS) & set(skills))
    row = {"id": pid, "rep": rep, "positive": not pid.startswith("neg:"), "skills": skills, "ea_triggered": hit,
           "cost_usd": res.get("total_cost_usd"), "tools": tr["tool_calls"]}
    print(f"[{pid}#{rep}] hit={hit} skills={skills} ${res.get('total_cost_usd')}", flush=True)
    return row


def summary(rows: list[dict]) -> dict:
    pos = [r for r in rows if r["positive"]]
    neg = [r for r in rows if not r["positive"]]
    by_id: dict[str, list[bool]] = {}
    for r in rows:
        by_id.setdefault(r["id"], []).append(r["ea_triggered"])
    return {
        "recall": round(sum(r["ea_triggered"] for r in pos) / max(len(pos), 1), 3),
        "false_positive_rate": round(sum(r["ea_triggered"] for r in neg) / max(len(neg), 1), 3),
        "cost_usd": round(sum(r["cost_usd"] or 0 for r in rows), 2),
        "per_prompt": {k: f"{sum(v)}/{len(v)}" for k, v in by_id.items()},
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", default=time.strftime("%Y%m%d-%H%M"))
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--max-turns", type=int, default=4)
    ap.add_argument("--model")
    ap.add_argument("--only", nargs="*", help="prompt ids")
    ap.add_argument("--claude", default=ab_run.shutil.which("claude") or "claude")
    ap.add_argument("--compare", nargs=2, type=Path)
    args = ap.parse_args()

    if args.compare:
        a, b = (json.loads(p.read_text(encoding="utf-8"))["summary"] for p in args.compare)
        print(f"{'prompt':24} {args.compare[0].stem:>22} {args.compare[1].stem:>22}")
        for k in a["per_prompt"]:
            print(f"{k:24} {a['per_prompt'][k]:>22} {b['per_prompt'].get(k, '-'):>22}")
        for k in ("recall", "false_positive_rate", "cost_usd"):
            print(f"{k:24} {a[k]:>22} {b[k]:>22}")
        return 0

    prompts = [p for p in POSITIVE + NEGATIVE if not args.only or p[0] in args.only]
    jobs = [(pid, text, r) for r in range(1, args.reps + 1) for pid, text in prompts]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda j: probe(*j, args), jobs))
    result = {"label": args.label, "max_turns": args.max_turns, "rows": rows, "summary": summary(rows)}
    dest = ROOT / "results" / f"trigger-{args.label}.json"
    dest.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2, ensure_ascii=False))
    print(f"-> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

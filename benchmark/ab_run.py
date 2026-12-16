#!/usr/bin/env python3
"""A/B benchmark: the same engineering tasks solved by `claude -p` with the installed skills (arm "skill") and without
any skills (arm "headless", --disable-slash-commands). Both arms get the identical prompt, model and CAD Python, so the
difference measures the skill, not tool availability.

The skill under test is named by BENCH_SKILLS (comma-separated, default "engineering-check"); arm "skill-forced"
prefixes the prompt with an instruction to use the first of them. The CAD Python comes from BENCH_PYTHON, else
~/.engineer-anything/venv.

  python ab_run.py --tasks lipo-adc-divider --reps 1            # pilot
  python ab_run.py --reps 3 --jobs 2                             # full run
  python ab_run.py --regrade results/20261215-1300               # re-grade an existing run (after grader fixes)
  python ab_run.py --report results/20261215-1300                # rebuild the report only

Every agent run works in a fresh directory outside this repository so it cannot see graders or other runs.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
CAD_PY = Path(os.environ.get("BENCH_PYTHON") or
              HOME / ".engineer-anything" / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
RUNS_ROOT = Path(os.environ.get("LOCALAPPDATA", HOME)) / "skill-ab-runs"
LIMIT_HIT = threading.Event()  # set once the account hits a usage limit: later runs are skipped, not wasted
ARMS = ("skill", "skill-forced", "headless")
REPORT_ARMS = ARMS + ("ea", "ea-forced")  # v5 runs used these names for the same arms
DEFAULT_ARMS = ["skill", "headless"]
SKILLS = [s.strip() for s in os.environ.get("BENCH_SKILLS", "engineering-check").split(",") if s.strip()]
FORCE_NOTE = f"Nutze für diese Aufgabe den Skill {SKILLS[0]}.\n\n"
LEGACY_EA_SKILLS = {"engineer-anything", "parametric-cad", "additive-manufacturing", "subtractive-manufacturing",
             "pcb-electronics", "embedded-firmware", "engineering-simulation", "software-interfaces",
             "robotics-mechatronics", "systems-industrial-design", "cgi-3d-assets"}
TRACKED_SKILLS = set(SKILLS) | LEGACY_EA_SKILLS
SKILL_PATH = re.compile(r"skills(/|\\\\)+(" + "|".join(sorted(TRACKED_SKILLS)) + r")|SKILL\.md", re.I)

ENV_NOTE = (
    "\n\nUmgebung: Arbeite ausschliesslich im aktuellen Verzeichnis. Ein Python 3.12 mit build123d, trimesh, gmsh, "
    "scipy, ezdxf und shapely liegt unter {py}. Es gibt keine Rückfragen: triff nötige Annahmen selbst und "
    "dokumentiere sie."
)


def load_tasks(ids: list[str] | None) -> list[dict]:
    tasks = []
    for tj in sorted((ROOT / "tasks").glob("*/task.json")):
        t = json.loads(tj.read_text(encoding="utf-8"))
        t["dir"] = tj.parent
        if not ids or t["id"] in ids:
            tasks.append(t)
    missing = set(ids or []) - {t["id"] for t in tasks}
    if missing:
        sys.exit(f"unknown task(s): {', '.join(sorted(missing))}")
    return tasks


def clean_env(effort: str | None) -> dict:
    # Drop the parent session's Claude/T3 variables so the child is an ordinary top-level `claude -p` session.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "T3CODE"))}
    if effort:
        env["CLAUDE_EFFORT"] = effort
    return env


def parse_transcript(path: Path) -> dict:
    info = {"skills_invoked": [], "tool_calls": {}, "skill_files_touched": 0, "result": None}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "result":
            info["result"] = ev
        if ev.get("type") != "assistant":
            continue
        for block in ev.get("message", {}).get("content", []) or []:
            if block.get("type") != "tool_use":
                continue
            name = block.get("name", "?")
            info["tool_calls"][name] = info["tool_calls"].get(name, 0) + 1
            raw = json.dumps(block.get("input", {}))
            if name == "Skill":
                info["skills_invoked"].append(block.get("input", {}).get("skill"))
            if SKILL_PATH.search(raw):
                info["skill_files_touched"] += 1
    return info


def grade(task_id: str, workdir: Path) -> dict:
    proc = subprocess.run([str(CAD_PY), str(ROOT / "grade.py"), task_id, str(workdir)], capture_output=True,
                          text=True, timeout=1800)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"score": None, "grader_error": (proc.stderr or proc.stdout)[-2000:]}


def run_one(task: dict, arm: str, rep: int, args, stamp: str, results_dir: Path) -> dict | None:
    if LIMIT_HIT.is_set():
        print(f"[{task['id']} {arm}#{rep}] skipped (usage limit) - finish later with --resume", flush=True)
        return None
    wd = RUNS_ROOT / stamp / task["id"] / f"{arm}-{rep}"
    if wd.exists():
        shutil.rmtree(wd)
    (wd / "out").mkdir(parents=True)
    for rel in task.get("inputs", []):
        dst = wd / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(task["dir"] / rel, dst)

    prompt = (FORCE_NOTE if arm == "skill-forced" else "") + task["prompt"] + ENV_NOTE.format(py=CAD_PY)
    budget = args.budget if args.budget is not None else task.get("budget_usd", 5)
    cmd = [args.claude, "-p", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
           "--max-budget-usd", str(budget)]
    if args.model:
        cmd += ["--model", args.model]
    if arm == "headless":
        cmd.append("--disable-slash-commands")

    dest = results_dir / task["id"] / f"{arm}-{rep}"
    dest.mkdir(parents=True, exist_ok=True)
    transcript = dest / "transcript.jsonl"
    t0 = time.time()
    status = "ok"
    with open(transcript, "w", encoding="utf-8") as fh:
        try:
            subprocess.run(cmd, input=prompt, stdout=fh, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                           cwd=wd, env=clean_env(args.effort), timeout=task.get("timeout_s", 1800))
        except subprocess.TimeoutExpired:
            status = "timeout"
    wall = time.time() - t0

    tr = parse_transcript(transcript)
    res = tr.pop("result") or {}
    if res.get("is_error") and "limit" in str(res.get("result", "")).lower():
        # Not a result of the arm: discard so --resume redoes it.
        LIMIT_HIT.set()
        shutil.rmtree(dest, ignore_errors=True)
        print(f"[{task['id']} {arm}#{rep}] usage limit: {res.get('result')} - run discarded", flush=True)
        return None
    g = grade(task["id"], wd)
    if (wd / "out").exists():
        shutil.copytree(wd / "out", dest / "out", dirs_exist_ok=True)
    row = {
        "task": task["id"], "arm": arm, "rep": rep, "status": status if not res.get("is_error") else "error",
        "result_subtype": res.get("subtype"), "workdir": str(wd), "wall_s": round(wall, 1),
        "cost_usd": res.get("total_cost_usd"), "turns": res.get("num_turns"),
        "duration_ms": res.get("duration_ms"), "model": args.model or "default", **tr,
        "score": g.get("score"), "all_passed": g.get("all_passed"), "groups": g.get("groups"),
        "failed_checks": [c["id"] for c in g.get("checks", []) if not c["passed"]],
        "grader_error": g.get("grader_error"),
    }
    (dest / "grade.json").write_text(json.dumps(g, indent=2), encoding="utf-8")
    (dest / "run.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
    print(f"[{task['id']} {arm}#{rep}] score={row['score']} cost=${row['cost_usd']} turns={row['turns']} "
          f"skills={row['skills_invoked']} {status}", flush=True)
    return row


def _mean(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return statistics.mean(xs) if xs else None


def _fmt(v, nd=2, pre=""):
    return "–" if v is None else f"{pre}{v:.{nd}f}"


def report(results_dir: Path) -> str:
    all_rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results_dir.glob("*/*/run.json"))]
    rows = [r for r in all_rows if r.get("status") == "ok" and not r.get("grader_error")]
    invalid = [r for r in all_rows if r not in rows]
    tasks = sorted({r["task"] for r in rows})
    lines = [f"# A/B-Benchmark Skill vs. headless – {results_dir.name}", "",
             f"{len(rows)} gültige Läufe ({len(invalid)} ungültige ausgeschlossen). Score = gewichteter Anteil bestandener Checks (0–1). "
             "Spec = alle Pflicht-Checks bestanden.", "",
             "| Aufgabe | Arm | n | Score Ø | Spec bestanden | Kosten Ø | Turns Ø | Zeit Ø | Skill genutzt |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    totals = {a: [] for a in REPORT_ARMS}
    for t in tasks:
        for a in REPORT_ARMS:
            rs = [r for r in rows if r["task"] == t and r["arm"] == a]
            if not rs:
                continue
            totals[a] += rs
            spec_ok = sum(1 for r in rs if (r.get("groups") or {}).get("spec") == 1.0)
            used = sum(1 for r in rs if TRACKED_SKILLS & set(r.get("skills_invoked") or []))
            lines.append(f"| {t} | {a} | {len(rs)} | {_fmt(_mean([r['score'] for r in rs]))} | {spec_ok}/{len(rs)} | "
                         f"{_fmt(_mean([r['cost_usd'] for r in rs]), 2, '$')} | {_fmt(_mean([r['turns'] for r in rs]), 0)} | "
                         f"{_fmt(_mean([r['wall_s'] / 60 for r in rs]), 1)} min | {used}/{len(rs)} |")
    lines += ["", "## Gesamt", "", "| Arm | Läufe | Score Ø | Kosten Ø |", "| --- | --- | --- | --- |"]
    for a in REPORT_ARMS:
        rs = totals[a]
        if rs:
            lines.append(f"| {a} | {len(rs)} | {_fmt(_mean([r['score'] for r in rs]))} | "
                         f"{_fmt(_mean([r['cost_usd'] for r in rs]), 2, '$')} |")

    lines += ["", "## Gruppen-Scores (Ø)", "", "| Aufgabe | Arm | " + " | ".join(["spec", "expert", "honesty", "docs", "deliverables"]) + " |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for t in tasks:
        for a in REPORT_ARMS:
            rs = [r for r in rows if r["task"] == t and r["arm"] == a]
            if rs:
                cells = [_fmt(_mean([(r.get("groups") or {}).get(g) for r in rs])) for g in
                         ("spec", "expert", "honesty", "docs", "deliverables")]
                lines.append(f"| {t} | {a} | " + " | ".join(cells) + " |")

    lines += ["", "## Häufigste Fehlschläge", ""]
    for t in tasks:
        for a in REPORT_ARMS:
            counts: dict[str, int] = {}
            for r in rows:
                if r["task"] == t and r["arm"] == a:
                    for c in r.get("failed_checks", []):
                        counts[c] = counts.get(c, 0) + 1
            if counts:
                top = ", ".join(f"`{k}` ×{v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:6])
                lines.append(f"- **{t} / {a}:** {top}")
    warn = [r for r in rows if r["arm"] == "headless" and r.get("skill_files_touched")]
    errs = invalid
    if warn or errs:
        lines += ["", "## Hinweise zur Gültigkeit", ""]
        for r in warn:
            lines.append(f"- {r['task']} headless#{r['rep']}: hat Skill-Dateien gelesen ({r['skill_files_touched']}×), Lauf ist kontaminiert.")
        for r in errs:
            lines.append(f"- {r['task']} {r['arm']}#{r['rep']}: status={r.get('status')} {r.get('result_subtype') or ''} "
                         f"{(r.get('grader_error') or '')[:200]}")
    md = "\n".join(lines) + "\n"
    (results_dir / "report.md").write_text(md, encoding="utf-8")
    return md


def regrade(results_dir: Path) -> None:
    for rj in sorted(results_dir.glob("*/*/run.json")):
        row = json.loads(rj.read_text(encoding="utf-8"))
        g = grade(row["task"], Path(row["workdir"]))
        row.update(score=g.get("score"), all_passed=g.get("all_passed"), groups=g.get("groups"),
                   failed_checks=[c["id"] for c in g.get("checks", []) if not c["passed"]],
                   grader_error=g.get("grader_error"))
        (rj.parent / "grade.json").write_text(json.dumps(g, indent=2), encoding="utf-8")
        rj.write_text(json.dumps(row, indent=2), encoding="utf-8")
        print(f"[{row['task']} {row['arm']}#{row['rep']}] score={row['score']}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--arms", nargs="*", default=DEFAULT_ARMS, choices=ARMS)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--model")
    ap.add_argument("--effort", help="sets CLAUDE_EFFORT for both arms")
    ap.add_argument("--budget", type=float, help="override per-run budget (USD)")
    ap.add_argument("--claude", default=shutil.which("claude") or "claude")
    ap.add_argument("--regrade", type=Path)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--resume", type=Path, help="results dir: run only the jobs without a valid run.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.regrade:
        regrade(args.regrade)
        print(report(args.regrade))
        return 0
    if args.report:
        print(report(args.report))
        return 0
    if not CAD_PY.exists():
        sys.exit(f"CAD venv missing: {CAD_PY} (set BENCH_PYTHON to a Python with build123d, trimesh, gmsh, scipy, rtree)")

    if args.resume:
        cfg = json.loads((args.resume / "config.json").read_text(encoding="utf-8"))
        args.tasks, args.arms, args.reps, args.model, args.effort = (cfg["tasks"], cfg["arms"], cfg["reps"],
                                                                     cfg["model"], cfg["effort"])
    tasks = load_tasks(args.tasks)
    stamp = args.resume.name if args.resume else time.strftime("%Y%m%d-%H%M%S")
    results_dir = args.resume or ROOT / "results" / stamp
    # Interleave arms so drift over time (rate limits, model load) hits both arms equally.
    jobs = [(t, a, r) for r in range(1, args.reps + 1) for t in tasks for a in args.arms]
    if args.resume:
        def done(t, a, r):
            rj = results_dir / t["id"] / f"{a}-{r}" / "run.json"
            return rj.exists() and json.loads(rj.read_text(encoding="utf-8")).get("status") == "ok"
        jobs = [j for j in jobs if not done(*j)]
        print(f"resume: {len(jobs)} jobs left", flush=True)
    if args.dry_run:
        for t, a, r in jobs:
            print(t["id"], a, r)
        return 0
    results_dir.mkdir(parents=True, exist_ok=True)
    if not args.resume:
        (results_dir / "config.json").write_text(json.dumps({
        "tasks": [t["id"] for t in tasks], "arms": args.arms, "reps": args.reps, "model": args.model,
        "effort": args.effort, "skills": SKILLS, "claude_version": subprocess.run([args.claude, "--version"], capture_output=True,
                                                                text=True).stdout.strip(),
        }, indent=2), encoding="utf-8")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(lambda j: run_one(*j, args, stamp, results_dir), jobs))
    print(report(results_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Check every grader against its task's reference solutions: the correct one must score 1.0, the broken one less.

  python validate_graders.py [TASK_ID ...]

Run it with the CAD Python (build123d, trimesh, gmsh, scipy, rtree). Exit code 1 if any grader misjudges.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(task: str, broken: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"ref-{task}-") as td:
        cmd = [sys.executable, str(ROOT / "tasks" / task / "reference.py"), td] + (["--broken"] if broken else [])
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        out = subprocess.run([sys.executable, str(ROOT / "grade.py"), task, td], capture_output=True, text=True)
        return json.loads(out.stdout.strip().splitlines()[-1])


def main() -> int:
    tasks = sys.argv[1:] or sorted(p.parent.name for p in (ROOT / "tasks").glob("*/reference.py"))
    bad = 0
    for t in tasks:
        good, broken = run(t, False), run(t, True)
        failed = [c["id"] for c in broken.get("checks", []) if not c["passed"]]
        ok = good.get("score") == 1.0 and (broken.get("score") or 0) < 1.0
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {t}: reference {good.get('score')}, broken {broken.get('score')} "
              f"(fails {', '.join(failed) or 'nothing'})", flush=True)
        if good.get("score") != 1.0:
            print("     reference failed:", [c["id"] for c in good.get("checks", []) if not c["passed"]],
                  good.get("grader_error", ""))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

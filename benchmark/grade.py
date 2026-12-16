"""Grade one finished run directory: grade.py TASK_ID WORKDIR  -> prints JSON. Run with the EA CAD venv python."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def load_grader(task_id: str):
    path = ROOT / "tasks" / task_id / "grader.py"
    spec = importlib.util.spec_from_file_location(f"grader_{task_id.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    task_id, workdir = sys.argv[1], Path(sys.argv[2])
    try:
        result = load_grader(task_id).grade(workdir)
    except Exception as exc:  # noqa: BLE001 - a crashing grader is a harness bug, reported as such
        import traceback

        result = {"score": None, "grader_error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

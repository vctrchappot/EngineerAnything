# Contributing to EngineerAnything

## Principles

1. **Evidence before features.** A change to the skill should fix a failure seen in a benchmark run or in real use.
   Add a task or a test that shows the failure, then the fix. A tool that no measurement needs does not belong here.
2. **Keep `SKILL.md` short.** The model already knows the engineering. The skill holds the workflow and the pitfalls
   that actually occurred. Project knowledge goes in the project's `CLAUDE.md` (see `templates/CLAUDE.md`).
3. **Measure, never trust.** `check.py` reads the delivered files. Graders measure geometry and numbers, never the
   agent's claims.
4. **Every grader is validated.** Each task ships a `reference.py` that must score 1.0 and a `--broken` variant that
   must fail the checks it targets.
5. **Platform-neutral.** Use `pathlib` and no hard-coded paths. `check.py` prints JSON.

## Local checks

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
.venv/bin/python -m unittest discover -s engineering-check/tests -v
(cd benchmark && ../.venv/bin/python validate_graders.py)
```

CI (`.github/workflows/ci.yml`) runs both on every push to `main` and every pull request.

## Benchmark runs

Running agents costs money: about $0.4–2 per run with the default model. Start with a pilot
(`--tasks <one> --reps 1`). Commit only `report.md` and the trigger summaries from `results/`. Transcripts and
outputs stay local.

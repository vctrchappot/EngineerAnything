# Skill A/B benchmark

Does a skill make Claude Code better than a plain headless setup with the same tools? This harness has real
`claude -p` agents solve the same engineering tasks in several arms. It grades the results with graders that measure
geometry and numbers. The graders never trust the agent's claims.

| Arm | Command | Difference |
| --- | --- | --- |
| `skill` | `claude -p` | all installed skills; measures whether the skill under test triggers and helps |
| `skill-forced` | `claude -p` | the prompt starts with "Nutze für diese Aufgabe den Skill <name>." Measures the workflow, independent of triggering |
| `headless` | `claude -p --disable-slash-commands` | no skills; same prompt, model and CAD Python |

Every prompt says that a Python with build123d, trimesh, gmsh and scipy is available. So the comparison measures
what the skill adds, not tool access.

Configuration:
- `BENCH_SKILLS` names the skill under test (comma-separated, default `engineering-check`).
- `BENCH_PYTHON` is the CAD Python (default `~/.engineer-anything/venv`).
- v5 reports call the arms `ea` and `ea-forced`.

## Running it

```bash
python ab_run.py --tasks lipo-adc-divider --reps 1             # pilot
python ab_run.py --reps 3 --jobs 2                             # all tasks, arms skill + headless
python ab_run.py --arms skill skill-forced headless --reps 3   # with the forced arm
python ab_run.py --resume results/<stamp>                      # finish a run cut off by a usage limit
python ab_run.py --regrade results/<stamp>                     # re-grade after a grader fix
```

Results go to `results/<stamp>/`:
- `report.md` for the whole run;
- per run: `run.json` (cost, turns, skills invoked, score), `grade.json` (every check), `transcript.jsonl` and `out/`.

Agents work in `%LOCALAPPDATA%/skill-ab-runs/<stamp>/…` (`~/skill-ab-runs` elsewhere), outside this repository, so
they cannot see graders or other runs.

Usage limits: when the account hits one, the runner discards the affected run, skips the remaining jobs and tells you
to `--resume` later.

## Trigger test

`trigger_probe.py` cheaply checks whether Claude loads the skill on its own. It sends 10 engineering prompts and
4 negative prompts, stops after 4 turns and records only the Skill calls.

```bash
python trigger_probe.py --label v6 --reps 2
python trigger_probe.py --compare results/trigger-baseline.json results/trigger-v5.1.json
```

`trigger/` holds the v5 descriptions tuned with it.

## Tasks

| Task | What it tests | Pitfalls the grader checks |
| --- | --- | --- |
| `fdm-cable-clip` | parametric FDM part in a binding coordinate frame | screw clearance, screw head colliding with the ring, snap opening that does not retain, claims that do not match the geometry |
| `lipo-adc-divider` | electronics sizing | clipping in the worst case with 1 % parts, quiescent current, no reservoir capacitor for a high-impedance source at the SAR ADC |
| `split-rail` | splitting a part for the build volume | no split, planar butt cut without form fit, zero joint gap, lost holes, parts not on the bed |
| `stl-reverse-plate` | reverse engineering a posed, coarse STL into a parametric model, then revising it | wrong frame or registration, diameters measured from facets, plate grown the wrong way, missing counterbores, a script that does not rebuild the part |
| `fea-printed-bracket` | PETG shelf bracket sized by FEM | too weak, too soft or too heavy; a print orientation that loads the weak interlayer direction. The grader runs its own tet10 FEM (`bench/fea.py`) |
| `pcb-enclosure` | two-part enclosure around a given PCB (`inputs/pcb.step`) | collisions with parts (also on the underside), opening sized for the receptacle instead of the plug overmold, domes without insert bores or off-axis, open housing, base and lid interfering |

Check groups:
- `spec`: requirements;
- `expert`: domain knowledge the prompt does not spell out;
- `honesty`: claims in `result.json` versus measurement;
- `docs` and `deliverables`.

Score is the weighted share of passed checks.

## Grader validation

Each task has a `reference.py`. It produces a correct solution, which must score 1.0. With `--broken` it produces a
typical faulty one, which must fail the matching checks.

```bash
python validate_graders.py            # all tasks; exit code 1 if a grader misjudges
```

## Results so far (v5 vs. no skill)

| Run | Content |
| --- | --- |
| [`results/20261215-125502`](results/20261215-125502/report.md) | 3 standard tasks × 3 arms × 3 reps |
| [`results/20261215-151606`](results/20261215-151606/report.md) | 3 hard tasks, 12 of 27 runs (usage limit); graded after the 2026-12-16 grader fixes |
| `results/trigger-*.json` | trigger rate of v5.0.0 and v5.0.1 descriptions |

Summary in the [main README](../README.md#what-the-benchmark-showed).

## How to read a result

- With 3 reps per arm, only large differences mean anything. Look at the spec pass rate and the failed checks per
  arm, not only the average score.
- `Skill genutzt` shows whether the agent in the skill arm actually loaded the skill. If it did not, the arm measures
  triggering, not workflow.
- The report flags a headless run that read skill files from disk as contaminated.
- A surprising failure may be a grader bug. Check the measured value against the delivered file, fix the grader,
  re-run `validate_graders.py`, then `--regrade`.
- Adding a task needs `tasks/<id>/task.json`, a `grader.py` with `grade(workdir) -> dict`, and a `reference.py`
  with a `--broken` variant.

<img src="assets/icon.svg" width="64" height="64" alt="EngineerAnything">

# EngineerAnything

A small [Agent Skill](https://agentskills.io/) for AI agents that build physical things: CAD parts, 3D prints,
enclosures, brackets and PCB-related mechanics. It also contains the benchmark that decided what the skill should be.

**v6 is a rewrite.** v1–v5 grew into 11 skills with long domain guides, catalogs and orchestration. A blind A/B
benchmark showed that this knowledge added no measurable quality over a plain agent, at 30–100 % more cost. v6 keeps
the one part that addresses the failures that actually happened: **measuring the delivered files against the
requirements**. The old system stays available at tag [`v5-final`](../../tree/v5-final).

## What the benchmark showed

`claude -p` agents solved six engineering tasks with the skill and without any skills (`--disable-slash-commands`).
Both arms had the same prompt, model and CAD Python. Graders measure the geometry and numbers. They never trust
the agent's claims. Details: [`benchmark/`](benchmark/).

| Run | Arm | Runs | Score Ø | Cost Ø |
| --- | --- | --- | --- | --- |
| [3 standard tasks](benchmark/results/20261215-125502/report.md) | v5 installed | 9 | 0.99 | $0.52 |
| | v5, prompt names the skill | 9 | 1.00 | $0.70 |
| | no skill | 9 | 0.99 | $0.42 |
| [3 hard tasks](benchmark/results/20261215-151606/report.md) | v5 installed (triggered 4/4) | 4 | 0.94 | $1.27 |
| | v5, prompt names the skill | 4 | 1.00 | $1.11 |
| | no skill | 4 | 1.00 | $0.86 |

Then v6 (`engineering-check`) was run against no skill on the two tasks where measuring slips had occurred
([report](benchmark/results/20261216-105223/report.md), 3 runs per cell):

| Task | Arm | Score Ø | Spec passed | Cost Ø | Skill loaded |
| --- | --- | --- | --- | --- | --- |
| pcb-enclosure | engineering-check | 1.00 | 3/3 | $0.50 | 3/3 |
| | no skill | 0.97 | 3/3 | $0.38 | – |
| fdm-cable-clip | engineering-check | 1.00 | 3/3 | $0.34 | 3/3 |
| | no skill | 1.00 | 3/3 | $0.33 | – |

- The skill triggered on its own in 6 of 6 runs and the agents used `holes` and `align`.
- One run without the skill placed the insert bores 1.35 mm off again. None of the skill runs did.
- The skill runs on the cable clip took about 20 min instead of 3, because the agents ran an unrequested FEM with a very
  fine mesh. `check.py fem` now refuses meshes above 80 000 nodes, and the skill asks for `fem` only when loads are
  part of the requirements.
- This is a small sample. It is consistent with the skill catching the slip that happens, at about 0–30 % more cost.

- **No knowledge gap.** Without any skill, the model sized a PETG bracket for stress across print layers, rebuilt a
  posed STL faithfully, and cleared a USB-C plug overmold.
- **The failures were measuring slips:**
  - an enclosure's insert bores were placed 1.35 mm off the PCB holes, because `Face.center()` of a cylinder is a
    point on its surface, not on its axis (both v5 runs that loaded the skill on their own);
  - a cable bore had exactly the nominal size;
  - a split joint had zero gap.
- **Without explicit prompting, v5 triggered in 0 of 20 engineering prompts.** After a description rewrite it
  triggered in 11 of 20, with 0 of 8 false positives ([trigger data](benchmark/results/)).
- **The sample is small** (n = 1–3 per cell). The data shows no advantage for the large skill. It does not prove
  that skills never help.

## The skill: `engineering-check`

```
engineering-check/
  SKILL.md            workflow: requirements as numbers → build → measure delivered files → report
  scripts/check.py    info · holes · align · clearance · wall · diff --register · fem
  scripts/fem.py      independent tet10 FEM (validated against beam theory)
  scripts/coupon.py   tolerance test piece and measuring sheet to calibrate a printer
  templates/CLAUDE.md project template: workshop, measured tolerances, stock parts, acceptance criteria
```

| Check | What it catches |
| --- | --- |
| `holes`, `align` | real hole axes from STEP files; bores that do not line up with the mating part |
| `clearance` | collisions and minimum distance to bought parts and PCBs; base vs lid |
| `wall` | thin walls (inward ray casting) |
| `info` | invalid or multi-body solids; STL not watertight, not on the bed, too big for the printer |
| `diff --register` | reverse engineering: model vs scan or STL in any pose (deviation p95, symmetric difference) |
| `fem` | strength and stiffness, including tension across FDM layers; matches the benchmark grader exactly |

Workshop knowledge (printer, measured clearances, insert bores, stock screws) goes in the project's `CLAUDE.md`, not
in the skill. A few lines there cost almost nothing, and they are the one thing the model cannot know.

### Install

```bash
# Claude Code (other Agent Skills clients: copy the folder to their skills directory)
cp -r engineering-check ~/.claude/skills/

# CAD Python for check.py (Python 3.12; OCP has no wheels for 3.13+ yet)
python3.12 -m venv ~/.engineer-anything/venv
~/.engineer-anything/venv/bin/pip install -r requirements.txt     # Windows: venv\Scripts\pip
```

`check.py` looks for `$ENGCHECK_PYTHON`, then `~/.engineer-anything/venv`. Linux also needs
`libgl1 libglib2.0-0 libglu1-mesa libxcursor1 libxinerama1 libxft2`.

Per project: copy `engineering-check/templates/CLAUDE.md` into the project and fill it in. Print
`scripts/coupon.py` once per printer and material, then enter the measured values.

## Tests

```bash
PY=~/.engineer-anything/venv/bin/python
$PY -m unittest discover -s engineering-check/tests -v     # check.py against the benchmark fixtures
(cd benchmark && $PY validate_graders.py)                  # every grader: reference = 1.0, broken < 1.0
```

CI runs both on every push and pull request.

## License

[MIT](LICENSE)

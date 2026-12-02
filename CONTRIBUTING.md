# Contributing to EngineerAnything

Thank you for contributing to the **EngineerAnything** universal engineering skill system.

## Principles

1. **One canonical implementation.** Avoid provider-specific forks. Client differences belong only in workspace installation paths (`scripts/engineer.py`) or optional MCP config templates (`assets/mcp/`).
2. **Concise `SKILL.md`, rich references & deterministic scripts.** Keep every `SKILL.md` under 120 lines. Move detailed domain guidance into `engineer-anything/references/`, deterministic math & auditors into `engineer-anything/scripts/`, and starter files into `engineer-anything/assets/`.
3. **Never fabricate verification status.** Only mark a tool `"source_status": "verified"` in `engineer-anything/assets/tools.json` after executing its verification command against a real fixture and recording exact version, environment, date, command, and checks.
4. **Zero-dependency core scripts.** Keep `engineer-anything/scripts/engineer.py`, `cad_env.py` and `checks.py` strictly on the Python 3.10+ standard library.
5. **Platform-neutral paths.** Never hard-code `/tmp/...` or `bin/python`; find the CAD interpreter with `cad_env.resolve_cad_python()` and build paths with `pathlib`.

## Local verification before committing

```bash
python3 -m unittest discover -s engineer-anything/tests -v

# Optional: the pinned CAD stack used in CI (drawing/DXF/enclosure tests + no-Docker benchmarks).
# Creates ~/.engineer-anything/venv with Python 3.12 (uv, fallback venv+pip); works on Windows/macOS/Linux.
# Linux needs: apt-get install libgl1 libglib2.0-0 libglu1-mesa libxcursor1 libxinerama1 libxft2
python3 engineer-anything/scripts/engineer.py setup --apply
# Run the suite with that interpreter so the CAD tests do not skip
~/.engineer-anything/venv/bin/python -m unittest discover -s engineer-anything/tests -v
```

### Continuous integration

| Workflow | Trigger | Runs |
| --- | --- | --- |
| `ci.yml` / `test` | every push to `main`, every PR | pure-Python tests, skill evals, `engineer.py doctor` |
| `ci.yml` / `cad` | every push to `main`, every PR | pinned `requirements-cad.txt` + full unittest suite incl. drawing/DXF tests and the 10 no-Docker benchmarks; evidence uploaded as `benchmarks-no-docker` |
| `containers.yml` | manual, weekly, and changes to Dockerfiles / `scripts/eda` / `benchmarks/mcu_node` | builds the Studio and Firmware/EDA images on x86_64 and runs all 15 benchmarks with clean-rebuild checks; evidence uploaded as `benchmarks-full` |

This verifies:
- Agent Skills YAML frontmatter compliance across all 11 skills
- Zero broken relative Markdown links across the entire repository
- `assets/tools.json` schema, fallback references, and verified-vs-untested invariants
- Secret-free, syntactically valid MCP JSON & TOML templates
- `engineer.py` CLI behavior (multi-discipline `init`/`validate`, security, MOQ cost accounting, SHA-256 tamper detection, multi-client sync)
- All 9 `checks.py` deterministic engineering auditors
- End-to-end benchmark integration: 10 benchmarks with the CAD venv only, 14 with the Studio image, 15 with the Firmware image too

## Adding a new discipline skill or tool

- **Discipline skill:** Create `<skill-name>/SKILL.md` following the Agent Skills spec, register it in `EXPECTED_SKILLS` in [`engineer-anything/tests/test_skill_spec.py`](engineer-anything/tests/test_skill_spec.py), and link it from [`engineer-anything/SKILL.md`](engineer-anything/SKILL.md), [`README.md`](README.md), and [`docs/architecture.md`](docs/architecture.md).
- **Tool registry entry:** Follow [`docs/toolchain-guide.md`](docs/toolchain-guide.md) and ensure every `fallback` ID exists in `assets/tools.json`.

# Contributing to EngineerAnything

Thank you for contributing to the **EngineerAnything** universal engineering skill system.

## Principles

1. **One canonical implementation.** Avoid provider-specific forks. Client differences belong only in workspace installation paths (`scripts/engineer.py`) or optional MCP config templates (`assets/mcp/`).
2. **Concise `SKILL.md`, rich references & deterministic scripts.** Keep every `SKILL.md` under 120 lines. Move detailed domain guidance into `engineer-anything/references/`, deterministic math & auditors into `engineer-anything/scripts/`, and starter files into `engineer-anything/assets/`.
3. **Never fabricate verification status.** Only mark a tool `"source_status": "verified"` in `engineer-anything/assets/tools.json` after executing its verification command against a real fixture and recording exact version, environment, date, command, and checks.
4. **Zero-dependency core scripts.** Keep `engineer-anything/scripts/engineer.py` and `engineer-anything/scripts/checks.py` strictly on the Python 3.10+ standard library.

## Local verification before committing

```bash
python3 -m unittest discover -s engineer-anything/tests -v
```

This verifies:
- Agent Skills YAML frontmatter compliance across all 11 skills
- Zero broken relative Markdown links across the entire repository
- `assets/tools.json` schema, fallback references, and verified-vs-untested invariants
- Secret-free, syntactically valid MCP JSON & TOML templates
- `engineer.py` CLI behavior (multi-discipline `init`/`validate`, security, MOQ cost accounting, SHA-256 tamper detection, multi-client sync)
- All 9 `checks.py` deterministic engineering auditors
- End-to-end 8-benchmark integration (when the local CAD/CGI venv and Docker image are present)

## Adding a new discipline skill or tool

- **Discipline skill:** Create `<skill-name>/SKILL.md` following the Agent Skills spec, register it in `EXPECTED_SKILLS` in [`engineer-anything/tests/test_skill_spec.py`](engineer-anything/tests/test_skill_spec.py), and link it from [`engineer-anything/SKILL.md`](engineer-anything/SKILL.md), [`README.md`](README.md), and [`docs/architecture.md`](docs/architecture.md).
- **Tool registry entry:** Follow [`docs/toolchain-guide.md`](docs/toolchain-guide.md) and ensure every `fallback` ID exists in `assets/tools.json`.

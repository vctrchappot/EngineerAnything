# Contributing to EngineeringSkills

Thank you for contributing to the `hardware-engineering` universal skill system.

## Principles

1. **One canonical implementation.** Avoid provider-specific forks. Client differences belong only in installation paths (`scripts/engineering.py`) or optional MCP config templates (`assets/mcp/`).
2. **Concise `SKILL.md`, rich references and scripts.** Keep every `SKILL.md` operational and under ~120 lines. Move detailed domain guidance into `references/`, deterministic checks into `scripts/`, and starter files into `assets/`.
3. **Never fabricate verification status.** Only mark a tool `"source_status": "verified"` in `hardware-engineering/assets/tools.json` after executing its verification command against a real fixture and recording the exact version, environment, date, command, and checks.
4. **Zero-dependency core scripts.** Keep `hardware-engineering/scripts/engineering.py` and `hardware-engineering/scripts/checks.py` strictly on the Python 3.10+ standard library.

## Local verification before committing

Run the full automated test suite:

```bash
python3 -m unittest discover -s hardware-engineering/tests -v
```

This verifies:
- Agent Skills YAML frontmatter compliance for every skill (`SKILL.md`)
- Zero broken relative Markdown links across the entire repository
- `assets/tools.json` schema, fallback references, and verified-vs-untested invariants
- Secret-free, syntactically valid MCP JSON & TOML templates
- `engineering.py` CLI behavior (discovery, diagnostics, scaffolding, release-gate validation, path-traversal/symlink security, MOQ cost accounting, SHA-256 tamper detection, multi-client sync)
- `checks.py` deterministic engineering checks (tolerance stack-up, circuit derating, KiCad audit, G-code audit, SLA `.sl1` island/cavity detection)
- End-to-end 5-benchmark integration (when the CAD venv and Docker image are present locally)

## Adding a new supporting skill or tool

- **Supporting skill:** Create `<skill-name>/SKILL.md` with valid frontmatter (`name`, `description`, `compatibility`, `metadata.version`), add it to `EXPECTED_SKILLS` in [`hardware-engineering/tests/test_skill_spec.py`](hardware-engineering/tests/test_skill_spec.py), and document it in [`README.md`](README.md) and [`docs/architecture.md`](docs/architecture.md).
- **Tool registry entry:** Follow the schema in [`docs/toolchain-guide.md`](docs/toolchain-guide.md) and ensure all `fallback` IDs exist in `assets/tools.json`.

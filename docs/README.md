# Documentation

Welcome to the documentation for **EngineeringSkills** (`hardware-engineering` and its companion domain skills).

## Guides

| Guide | What it covers |
| --- | --- |
| [Installation & Client Sync](installation.md) | Installing and syncing skills into Claude Code, Codex, Antigravity, Cursor, Gemini CLI, and T3 Code; setting up the CAD Python venv, Docker benchmark image, and optional MCP templates |
| [System Architecture](architecture.md) | Master + supporting skills design, progressive disclosure, Agent Skills spec compliance, 17 quality gates, release states, and authorization boundaries |
| [Engineering Workflows](workflows.md) | Step-by-step guides for Mechanical (FDM/SLA), Reverse Engineering, Electronics/PCB, Embedded Firmware, Hybrid Assemblies, Costing, and Revisions |
| [CLI & Utilities Reference](cli-reference.md) | Full reference for `engineering.py`, `checks.py`, and `benchmarks/run.py` commands, flags, schemas, and exit codes |
| [Toolchain & Registry Guide](toolchain-guide.md) | Capability-based tool registry schema (`tools.json`), promoting tools from documented to verified, and adding new CLI/MCP integrations |

## Package references

- Master skill instructions: [`hardware-engineering/SKILL.md`](../hardware-engineering/SKILL.md)
- Supporting skills: [`parametric-cad`](../parametric-cad/SKILL.md), [`additive-manufacturing`](../additive-manufacturing/SKILL.md), [`pcb-electronics`](../pcb-electronics/SKILL.md), [`embedded-firmware`](../embedded-firmware/SKILL.md)
- Domain references: [`mechanical`](../hardware-engineering/references/mechanical.md), [`additive`](../hardware-engineering/references/additive.md), [`electronics`](../hardware-engineering/references/electronics.md), [`costing`](../hardware-engineering/references/costing.md), [`release`](../hardware-engineering/references/release.md), [`toolchain`](../hardware-engineering/references/toolchain.md)
- Benchmarks: [`hardware-engineering/benchmarks/README.md`](../hardware-engineering/benchmarks/README.md)
- MCP templates: [`hardware-engineering/assets/mcp/README.md`](../hardware-engineering/assets/mcp/README.md)
- Contributing & tests: [`CONTRIBUTING.md`](../CONTRIBUTING.md)

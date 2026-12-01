# CLI and Utilities Reference

All bundled scripts rely strictly on the **Python 3.10+ standard library** (zero external pip dependencies). Run them from the repository root or relative to `hardware-engineering/`.

---

## `scripts/engineering.py`

Project scaffolding, capability discovery, environment diagnostics, multi-client skill synchronization, landed cost accounting, release-gate validation, and SHA-256 release manifests.

### `doctor`

Run read-only environment diagnostics and domain readiness checks.

```bash
python3 hardware-engineering/scripts/engineering.py doctor [--probe]
```

- `--probe`: Execute registered safe `--version`/`--help` probes on locally detected executables inside isolated temp directories.
- **Output:** JSON containing `os`, `arch`, `python`, `runtimes`, `benchmark_docker_image_ready`, `detected_tools`, `verified_in_registry`, `domain_readiness`, and `recommendations`.

### `discover`

Query [`assets/tools.json`](../hardware-engineering/assets/tools.json) by capability and sort detected tools ahead of unobserved tools.

```bash
python3 hardware-engineering/scripts/engineering.py discover [--capability CAP] [--probe]
```

- Example capabilities: `cad`, `step`, `mesh`, `mesh-check`, `image-cad`, `fdm`, `resin`, `resin-check`, `slice`, `pcb`, `schematic`, `erc`, `drc`, `gerber`, `spice`, `firmware`, `mcp`, `quote`.
- Exits `1` if an unknown capability name is supplied.

### `install` / `sync`

Install or synchronize skills into agent workspaces (dry-run by default).

```bash
python3 hardware-engineering/scripts/engineering.py sync WORKSPACE \
  [--client codex|claude|cursor|gemini|antigravity|t3-code|compatible|all] \
  [--mode symlink|copy] \
  [--all-skills] \
  [--check] \
  [--apply]
```

- Without `--apply` or `--check`: prints planned actions without touching the filesystem.
- `--check`: reports `linked`, `copied`, `drifted`, or `missing` per destination.
- `--mode symlink`: refuses to overwrite an existing non-symlink directory (use `--mode copy` explicitly if desired).

### `init`

Scaffold a new hardware project from [`assets/project/`](../hardware-engineering/assets/project/README.md).

```bash
python3 hardware-engineering/scripts/engineering.py init PROJECT_DIR --domain mechanical|electronic|hybrid
```

- Fails safely if `PROJECT_DIR` already exists.

### `validate`

Enforce structural completeness, revision consistency, stage promotion rules, and artifact existence across all requirements and 17 quality gates.

```bash
python3 hardware-engineering/scripts/engineering.py validate PROJECT_DIR
```

- Verifies matching `revision` between `requirements/product.json` and `validation.json`.
- Verifies every requirement ID and all 17 gates are present.
- Verifies all `pass` entries include `method`, `result`, `date`, and non-empty project-relative files (rejects `..`, absolute paths, and symlinks).
- Exits `0` with `{"structural_check": "pass"}` or `1` with the blocking defect.

### `cost`

Compute landed total procurement spend with MOQ enforcement, pack-size rounding, and quantity price-tier lookup using exact `Decimal` arithmetic.

```bash
python3 hardware-engineering/scripts/engineering.py cost PROJECT_DIR/cost.json
```

- For each line: `purchase_quantity = ceil(max(needed, minimum) / pack) * pack`.
- Selects the highest applicable price tier where `tier.minimum <= purchase_quantity`.
- Never fabricates zero for missing price tiers: if any line lacks a valid tier, `landed_total` and `budget_met` are returned as `null`.

### `manifest` and `verify`

Seal a curated release tree with deterministic SHA-256 hashes and verify tamper-resistance.

```bash
python3 hardware-engineering/scripts/engineering.py manifest PROJECT_DIR --output PROJECT_DIR/manifest.json
python3 hardware-engineering/scripts/engineering.py verify PROJECT_DIR PROJECT_DIR/manifest.json
```

- Rejects symlinks anywhere in the release tree and excludes `.git/` and the manifest file itself.

---

## `scripts/checks.py`

Deterministic engineering calculators and manufacturing artifact auditors.

- **Exit codes:** `0` = check passed, `2` = check executed cleanly and failed engineering criterion, `1` = invalid input / I/O error.

### `tolerance`

1D linear tolerance stack-up (both Worst-Case and Root-Sum-Square).

```bash
python3 hardware-engineering/scripts/checks.py tolerance tolerance-spec.json
```

Input schema:
```json
{
  "name": "PCB-to-enclosure X clearance",
  "units": "mm",
  "min_clearance": 0.4,
  "max_clearance": 3.0,
  "contributors": [
    {"name": "Cavity width", "sign": 1, "nominal": 34.0, "plus": 0.25, "minus": 0.25},
    {"name": "PCB width", "sign": -1, "nominal": 32.0, "plus": 0.15, "minus": 0.15}
  ]
}
```

### `circuit`

Worst-case DC voltage divider transfer function, Thevenin source impedance, resistor power derating, and IPC-2221 copper trace ampacity.

```bash
python3 hardware-engineering/scripts/checks.py circuit circuit-spec.json
```

### `kicad-audit`

Parse KiCad JSON ERC/DRC reports and XML netlists; assert zero violations, zero unconnected items, zero schematic parity issues, and exact expected pin-to-net mapping.

```bash
python3 hardware-engineering/scripts/checks.py kicad-audit \
  --erc divider-erc.json \
  --drc divider-drc.json \
  --netlist divider.xml \
  --expected-nets expected-nets.json
```

### `gcode-audit`

Audit FDM G-code for layer count, `z_max_mm`, positive extrusion moves, and slicer metadata (generator, filament used, estimated print time, nozzle/layer height).

```bash
python3 hardware-engineering/scripts/checks.py gcode-audit part.gcode --min-layers 20
```

### `sla-audit`

Decode a PrusaSlicer `.sl1` archive (pure stdlib ZIP + 8-bit PNG decoder) and verify layer count, resolution, non-empty slices, zero unsupported islands, and zero enclosed suction-cup cavities.

```bash
python3 hardware-engineering/scripts/checks.py sla-audit part.sl1
```

---

## `benchmarks/run.py`

Execute the five end-to-end reference benchmarks with optional clean-rebuild reproducibility checks.

```bash
# Full 5-benchmark suite (requires CAD Python venv + Docker image)
python3 hardware-engineering/benchmarks/run.py --output /tmp/hw-benchmarks

# CAD-only benchmarks without Docker
python3 hardware-engineering/benchmarks/run.py --cad-only --output /tmp/hw-cad

# Targeted single benchmark
python3 hardware-engineering/benchmarks/run.py --bench pcb-divider --output /tmp/hw-pcb

# Skip double-run reproducibility check for faster local iteration
python3 hardware-engineering/benchmarks/run.py --output /tmp/hw-fast --skip-repro
```

# Engineering Workflows

This guide walks through how agents execute end-to-end projects across all supported hardware domains.

## 1. Mechanical & FDM additive manufacturing

1. **Scaffold:** `python3 hardware-engineering/scripts/engineering.py init ./bracket --domain mechanical`
2. **Specify:** Populate `requirements/product.json` with envelope bounds, fastener sizes, load directions, material (e.g. PETG/ABS/PLA+), and `processes: ["fdm"]`.
3. **Model parametrically:** Author editable B-rep geometry in `build123d` or `FreeCAD` with named parameters in `mm`. Export neutral `STEP` + watertight `STL`, verify STEP round-trip bounds/volume and `trimesh` watertightness, and run 3D boolean clearance checks against fasteners and mating hardware.
4. **Slice with a pinned profile:** Store the exact `.ini`/`.3mf` profile under `src/` and slice via `prusa-slicer --load profile.ini --export-gcode`.
5. **Audit deterministically:**
   ```bash
   python3 hardware-engineering/scripts/checks.py gcode-audit exports/part.gcode --min-layers 20
   python3 hardware-engineering/scripts/checks.py tolerance reports/tolerance-spec.json
   ```
6. **Cost, validate, and seal:** Account for full filament spool/hardware pack MOQs in `cost.json`, run `validate`, verify clean-rebuild reproducibility, and generate `manifest.json`.

## 2. SLA / MSLA resin printing

1. **Design for resin:** Prefer solid geometry for small parts (< 1–2 mL) to avoid peel/suction failures; for hollow parts, include independent drain and air-vent holes.
2. **Slice with explicit resin profile:** Run `prusa-slicer --load profile.ini --export-sla -o exports/part.sl1 exports/part.stl`.
3. **Audit every raster layer:**
   ```bash
   python3 hardware-engineering/scripts/checks.py sla-audit exports/part.sl1
   ```
   `sla-audit` decodes every PNG layer in the `.sl1` archive and verifies:
   - Exact layer count matches `config.ini`
   - Zero empty layers
   - Zero unsupported floating islands (connected components with no exposed pixel directly underneath on the prior layer)
   - Zero enclosed dark suction-cup cavities
4. **Document post-processing & PPE:** Include nitrile gloves, ventilation, IPA wash bath, 405 nm post-cure schedule, and UV-cured waste disposal in `assembly.md`.

## 3. Image-guided parametric reconstruction

1. **Capture datums explicitly:** Record the camera perspective (orthographic vs. perspective), scale reference (`datum_pixels` / `datum_mm`), distortion/occlusion notes, and external measurements (such as part thickness not visible in a top-down photo).
2. **Build parametric B-rep from calibrated coordinates:** Never trace blind meshes when clean parametric holes, slots, and outlines can be recovered.
3. **Verify via back-projection overlay:** Project CAD edges back onto the source image, save `exports/image-overlay.png`, and verify maximum pixel and millimeter residuals against the acceptance criterion (e.g., `<= 0.5 px`).
4. **Segregate inferred features:** Explicitly record unobservable features (material alloy, back-face chamfers, hidden threads) under `unknowns` in `requirements/product.json`.

## 4. Electronics & PCB engineering

1. **Scaffold:** `python3 hardware-engineering/scripts/engineering.py init ./sensor-board --domain electronic`
2. **Verify calculations before routing:** Check resistor/regulator power dissipation (derated `<= 50%`), worst-case tolerance transfer functions, capacitor voltage derating, and copper trace current capacity (`checks.py circuit` / IPC-2221). Run `ngspice` for analog filtering, stability, or transient dynamics.
3. **Author native editable files:** Generate or edit KiCad schematics and layouts via native APIs/CLI (or code-EDA tools like `atopile`/`tscircuit` compiled to KiCad). Keep custom symbol/footprint libraries and library tables version-controlled.
4. **Run native KiCad verification and exports:**
   ```bash
   kicad-cli sch erc --format json --exit-code-violations -o erc.json board.kicad_sch
   kicad-cli pcb drc --format json --exit-code-violations -o drc.json board.kicad_pcb
   kicad-cli sch export netlist --format kicadxml -o netlist.xml board.kicad_sch
   python3 hardware-engineering/scripts/checks.py kicad-audit \
     --erc erc.json --drc drc.json --netlist netlist.xml --expected-nets expected-nets.json
   ```
5. **Generate manufacturing pack:** Export Gerbers (`pcb export gerbers`), Excellon drills (`pcb export drill`), pick-and-place CPL (`pcb export pos`), BOM with real MPNs and approved alternates, SVG/PDF documentation renders, and 3D board `STEP` (`pcb export step`).
6. **Bench bring-up plan:** Always include unpowered rail-to-GND continuity checks, current-limited initial power-up thresholds, and abort conditions in `assembly.md` and `test-plan.md`.

## 5. Embedded firmware

1. **Lock hardware contract:** Cross-verify MCU pins, boot-strap resistors, pull-ups, bus addresses, and actuator fail-safe states against the schematic XML netlist.
2. **Pin toolchain:** Lock SDK/framework/compiler versions in `platformio.ini`, `west.yml`, `idf_component.yml`, or CMake presets.
3. **Test off-target first:** Separate pure logic/state machines from HAL drivers so host unit tests (`pio test -e native`, `west build -b native_sim`) run deterministically on every change. Simulate peripherals in `Renode` or `Wokwi` where supported and document simulator limits.
4. **Record binary hashes:** Hash compiled `.elf`/`.bin`/`.hex` outputs into the release manifest. Require explicit user authorization before flashing hardware.

## 6. Hybrid electromechanical integration

1. **Single authoritative `interfaces.json`:** Define one explicit coordinate transform between PCB coordinates (e.g., KiCad Y-down) and mechanical CAD coordinates (right-handed Y-up, Z-up), including board thickness, standoff heights, mounting hole locations, and connector mating volumes.
2. **Import actual board `STEP`:** Build the parametric enclosure around the real `kicad-cli pcb export step` solid rather than hand-typed box approximations.
3. **Run 3D collision & tolerance audits:**
   - Assert `0.0 mm³` boolean overlap across `board/base`, `components/lid`, `connector mating path/lid`, and `base/lid`.
   - Run `checks.py tolerance` across the worst-case PCB routing tolerance + enclosure print tolerance.
4. **Maintain synchronized revisions:** Whenever a connector, mounting hole, or board outline changes, regenerate `divider.step` and `interfaces.json`, rebuild the enclosure, re-run all affected gates, log the ECO in `changelog.md`, and issue a new revision with a fresh `manifest.json`.

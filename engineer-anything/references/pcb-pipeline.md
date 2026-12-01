# Generated board pipeline (JSON design -> routed, rule-clean KiCad board)

Verified end to end by benchmark `#15 mcu-env-node` in `benchmarks/Dockerfile.firmware`
(KiCad 9.0.2, Freerouting 2.5.0 JAR on Java 25). Run each step headless and offline; the
verdicts come from `kicad-cli` reports, never from a generator's or router's own summary.

| Step | Tool | Gate |
| --- | --- | --- |
| 1 | `scripts/eda/sch_gen.py design.json OUT/` | `kicad-cli sch erc --severity-all --exit-code-violations` = 0 |
| 2 | `kicad-cli sch export netlist --format kicadsexpr` (+ `kicadxml` for `checks.py kicad-audit`) | every pin on the intended net |
| 3 | `scripts/eda/pcb_gen.py board.net layout.json board.kicad_pcb` | pin/pad mismatch aborts; edge-connector check |
| 4 | `scripts/eda/route.py board.kicad_pcb --attempts 5 --passes 80` | attempt history in the JSON summary |
| 5 | `kicad-cli pcb drc --schematic-parity --severity-all --exit-code-violations` | 0 violations, 0 unconnected, 0 parity |
| 6 | `kicad-cli pcb export gerbers/drill/pos/step/pdf`, `sch export bom` | `pcb_review.py` DFM vs fab limits |

The reference driver is `benchmarks/mcu_node/build_board.py`.

## Design inputs

- `design.json`: components (`lib_id`, `value`, optional `footprint`, BOM `fields` with MPN/manufacturer),
  `pins` by number or unique name, explicit `nc`, `power_symbols` for global supply nets and
  `power_flags` for nets driven only by passive pins (connector VBUS, fuse output). Do not invent
  distributor codes; they come from a dated live quote.
- `layout.json`: outline, cutouts (slots), `rules`, `netclasses`, `placements` for every part,
  `edge_parts`, `keepouts` (`no_pour` for thermal islands), `edge_keepout_mm`, `escapes`,
  `height_envelopes_mm` (enclosure clearance; mark as assumed unless taken from a datasheet/3D model).

## Lessons that change outcomes

- **Determinism.** pcbnew assigns random KIIDs and KiCad saves in KIID order, so the same design gives a
  different file, a different Specctra item order and a different route every run.
  `pcb_text.canonicalize()` (footprints by reference, tracks/zones by content, UUIDs renumbered) makes
  identical inputs give a byte-identical board. With one thread Freerouting is deterministic per DSN, so
  retries must change the input: `permute_dsn()` reorders components/nets with a seed.
- **Rule areas.** KiCad's DSN exporter writes every rule area as a routing keepout, including pour-only
  areas; remove those from the router's copy. Add explicit track keepout bands along the outline and
  slots, because the router does not know KiCad's copper-to-edge rule.
- **Pad-hugging footprint keepouts** (e.g. Sensirion SHT4x) leave notches narrower than track + clearance,
  so Freerouting cannot leave the pad. Add locked `escapes` stubs leading out of the keepout. Do not strip
  the keepout, because the router then routes under the sensor and DRC flags it.
- **Neck-downs.** Freerouting can narrow tracks below the board minimum at pads; `route.py` widens them
  to the minimum and DRC re-checks clearance.
- **Pours.** SMD pads connect solid and THT pads keep thermal reliefs. That avoids 1-spoke "starved thermal"
  warnings on 0402/0603 and keeps headers hand-solderable. Debris (dangling vias/stubs) is removed by DRC UUID.
- **pcbnew SWIG (9.0.2).** After `ImportSpecctraSES`, `Delete()` or `m_Uuid` access, `BOARD.Tracks()` /
  `FOOTPRINT.Zones()` may stop being iterable or segfault. Run each pcbnew stage in a fresh process
  and do track edits at text level (`pcb_text.py`).
- **Placement fixes routing more than passes do.** An unroutable sensor was fixed by rotating it so that
  its bus pads face the neck the bus arrives through, and by moving its decoupling cap next to VDD/GND.
- **Offline Java.** Under `docker --network none` pass `--hostname localhost`, or log4j stalls on hostname lookup.

## Hybrid hand-off

`build_board.py` writes `interface.json` measured from the routed board: outline, slot, sensor island,
NPTH mounting holes, every footprint's bbox, side, rotation and assumed height envelope.
`benchmarks/mcu_node/enclosure.py` consumes it together with the board-only STEP. Without component 3D
models, the collision suite checks envelopes, not real bodies; state that in the release notes.

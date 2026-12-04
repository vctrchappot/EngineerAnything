# Product renderings (presentation)

Use `scripts/preview.py` for **diagnosis** (fast, orthographic, no Blender: does the part look right?).
Use the studio, `scripts/blender_studio.py --scene`, for **presentation** (Cycles product shots for a README,
a client or a shop page). This page covers the studio: look, binding workflow, and what renderings do and
do not prove.

## Setup and one-command run

```bash
python engineer-anything/scripts/engineer.py setup --profile render --apply   # Python 3.11 + bpy==4.5.*, own venv
python engineer-anything/scripts/engineer.py doctor                            # -> render_python.bpy
python engineer-anything/scripts/blender_studio.py --scene scene.json --output-dir renders            # draft
python engineer-anything/scripts/blender_studio.py --scene scene.json --output-dir renders --quality final
```

Any Python starts it: without `bpy` the script re-launches itself in the render venv (or `EA_RENDER_PYTHON`).
No system Blender is needed; `blender --background --python blender_studio.py -- --scene ...` also works.
Worked example: [`assets/examples/render-demo/`](../assets/examples/render-demo/scene.json) (3 parts, 8 fasteners).

## Scene file

`scene.json` (schema in [`scripts/render_scene.py`](../scripts/render_scene.py); units mm, Z up, assembly frame):

| Key | Content |
| --- | --- |
| `parts[]` | `file` (STL/OBJ/PLY/glTF), `material` preset, `color`, `group`, `position`, `rotation`, `explode` offset, `cover` (hidden in `open`), `estimated`, `print_rotation`, `label` |
| `fasteners` | `bom`: fastener BOM from `cad_features` (items + placements); `items[]`: explicit `positions` + `axis` |
| `helpers[]` | box / cylinder / file bodies for COTS parts and housings; `estimated` defaults to true, `note` says why |
| `labels[]` | text at a position, facing the camera, in the listed shots |
| `shots[]` | `preset` plus overrides: `azimuth`, `elevation`, `lens`, `margin`, `focus`, `hide`, `show_only`, `exposure`, `aspect` |
| `look` | scene corrections after the draft review: `exposure`, `world_strength`, `sun_scale`, `floor_rgb`, `floor_roughness` |

Shot presets: `hero` (closed product, 3/4 view), `open` (without `cover` parts and their screws),
`exploded` (parts along `explode`, fasteners pulled out of their holes, no floor), `detail` (close-up of one
fastener or part, its joint pulled apart), `print-beds` (each printable part on its own bed tile, labelled).

### Fasteners: placed by the CAD, never by hand

Screws, nuts and inserts are generated from [`assets/fasteners.json`](../assets/fasteners.json) (head, socket,
nut width and height, pitch) at the positions recorded by the same `cad_features` call that cut the hole:

```python
with cf.BOM.part("lid"):                      # tag placements; offset=(...) moves them into the assembly frame
    lid -= cf.countersink("M3", x, y, z_top, 4, clamp_mm=11.6)    # BOM entry + placement (top of head, axis -z)
with cf.BOM.part("base"):
    base -= cf.nut_trap("M3", x, y, 20, slot_dir="+x", record=False)  # already counted; still placed
    base -= cf.counterbore("M4", x2, y2, 0, 8, axis="+z", clamp_mm=12.5)  # screw from below
cf.BOM.write_json("exports/bom-fasteners.json")  # items + placements -> scene "fasteners": {"bom": ...}
```

A screw recorded without a position (`record_screw` without `at=`) stays in the BOM but is not drawn; the
count check then reports the mismatch. Explicit scene `items` need `position`/`positions`; nothing is guessed.

## 4. Look (tested start values, mm)

| Setting | Value |
| --- | --- |
| Engine | Cycles, 128 samples, denoiser on, 2200 px wide (draft: 700 px, 12 samples) |
| Colour | View transform `Standard`, exposure −0.4 |
| World | colour (0.82, 0.83, 0.86), strength 0.6 |
| Lights | 3 suns 2.6 / 0.9 / 0.7, angular size 18° / 40° / 25°, turned with the camera azimuth |
| Floor | light matte plane directly under the lowest visible part (contact shadow); exploded view: no floor, light backdrop |
| Camera | focal length 85–110 mm, framing by `camera_fit_coords` on all visible vertices, then `margin` |
| Mesh | STL smooth shading, sharp edges from 32° |
| Materials | plastic roughness 0.42–0.45; steel metallic 0.28; brass metallic 0.32 |
| Colours | one clearly distinguishable colour per group (palette avoids steel grey and brass); nuts brass, screws steel |

Without a style brief, follow the presentation notes in [design language](design-language.md): neutral parts
(`aluminium-blasted`, `powder-coat`, `plastic-matte`) and the accent colour on one group only.

Saturated light colours (signal orange, yellow) can clip in the red channel under the key light with the
`Standard` transform. When the draft reports `overexposed`, lower `look.exposure` (e.g. −0.65) or darken
the colour; do not switch the view transform.

## 5. Workflow (binding)

1. **Draft all shots:** `--quality draft` (700 px, 12 samples). Writes the shots, `contact_sheet.png`
   (shot names stamped) and `draft/render_report.json`.
2. **Look at the contact sheet.** Open the image itself; the report does not replace looking.
3. **Checklist** (automatic results in the report, confirm visually):
   - overexposed? (`clipped_fraction` > 0.5 %) - colour cast? (background only, `colour_cast` > 0.05)
   - cropped? (all visible vertices inside the frame; detail: focus inside and `visible_fraction` ≥ 0.25)
   - parts floating (`floating`, > 0.5 mm from everything) or interpenetrating (`interpenetrations`)?
   - screw and nut count equal to the BOM? (`fastener_counts`)
   - every fastener on its hole axis and seated? (`fastener_hole_checks`: axis free of material, hole wall
     around it, head/nut bearing within 0.5 mm)
4. **Correct the scene** (colours, `look`, `explode`, `focus`, `hide`), re-run the draft, look again.
   Only with a passing draft of the identical scene (hash of scene + all input files) does
   `--quality final` run; then look at every final image again.

`--checks-only` runs all geometric checks in seconds without rendering. Exit code 2 = a check failed
(images are still written for inspection).

## 6. Honesty

- Name every estimated or simplified body (COTS parts, housings, envelopes, estimated screw lengths) in the
  hand-over text. The report lists them under `estimated_bodies`; mark them `"estimated": true` with a `note`.
- Renderings are not proof of function, strength or fit. They show the CAD as modelled; evidence comes
  from dimensional checks, FEA, test prints and measurements.
- Threads are drawn as rings and heads follow the catalogue nominal sizes; do not measure from images.

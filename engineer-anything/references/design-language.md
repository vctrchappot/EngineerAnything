# Design language (default house style)

A light default for the *look* of physical products: calm, precise, industrial, high quality. It applies
**only when the user gives no style direction**. A user's sketch, brand guide or stated taste always wins, and
function, safety, printability and cost always rank above appearance. Treat it as a tie-breaker between
otherwise equal design options, not as a gate.

The idea in one line: **one calm volume, honest engineering details, one accent.**

## 1. Form

- One dominant primary volume per product (slab, box, cylinder, extrusion). Secondary parts read as clearly
  attached modules, not as blended blobs.
- One radius family: a large outer radius, inner radius = outer − wall, and a small edge break everywhere
  else (FDM 0.4–0.6 mm or a 45° chamfer of 2 layers; CNC 0.2–0.5 mm). No accidental sharp edges, no mixed radii.
- Mostly flat or single-curved faces; at most one deliberate sweep or bend that carries the character.
- Align features on a grid and on shared axes (holes, buttons, slots, labels). Use symmetry wherever function allows.

## 2. Seams and joints

- Make every split visible on purpose: a parting line on an edge or a shadow gap of 0.3–0.5 mm
  (FDM: at least one line width), never a random line in the middle of a face.
- Prefer stacked, readable assemblies (shell + frame + cover) whose order you can see from the outside.

## 3. Honest fasteners and functional texture

- Visible screws are allowed and welcome when they are tidy: one head type and size per product
  (e.g. ISO 7380 button or DIN 7991 countersunk, one hex key), on a regular pitch, symmetric, flush or seated in
  a counterbore. Place them with the `cad_features` blocks so they land in the fastener BOM.
- Texture only where it works: perforation grids for vents and speakers (regular pitch, hole Ø ≥ 2 line widths
  on FDM, on top faces or as teardrops), knurl or ribs on knobs and grips, lightening pockets with uniform rib
  width and one inner radius (≥ tool radius on CNC).

## 4. Colour, material, finish (CMF)

- Neutral base: off-white, warm grey, graphite, bead-blasted or anodised aluminium. Matte or satin finishes.
- **At most one accent colour** (signal orange, yellow or blue), used on the element the user touches or must
  find: main button, knob, release, strap, trigger.
- Materials show what they are; no fake metal or fake wood. Prefer mono-material parts that can be recycled.

## 5. Graphics and interface

- Sparse technical labelling: small grotesk or monospace text, model code, part number, revision, short spec
  lines. Engrave 0.4–0.6 mm deep (FDM: ≥ 2 layers, font height ≥ 5 mm on vertical faces) or emboss.
- Few controls, clearly coded by size, position and the accent colour. Finger-sized: caps ≥ 10 mm, knobs ≥ 12 mm Ø.
- Show the inside (transparent cover, open frame) only when the interior is tidy enough to be part of the design.

## 6. Presentation

The studio defaults in [product rendering](product-rendering.md) already fit this language: light grey seamless
background, soft large key light, contact shadow, 85–110 mm lens. Add:

- Neutral parts with materials `aluminium-blasted`, `powder-coat` or `plastic-matte`; the accent colour on one group only.
- Shots: `hero` (3/4), one `detail` macro of a characteristic joint or control, `exploded` for the layer order.

## 7. Quick review (advisory)

Before the hand-over, answer in one line each; fix what is cheap, note the rest:

1. Is there one clear primary volume and one radius family?
2. Are all seams and parting lines intentional?
3. Are visible fasteners uniform and on a pattern?
4. Is there at most one accent colour, on the interaction element?
5. Did any styling choice cost function, strength, printability or money? If yes, revert it.

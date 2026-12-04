---
name: parametric-cad
description: Author, reconstruct, inspect, and verify editable parametric 3D CAD models and assemblies from requirements, measurements, sketches, or reference images. Use for B-rep solid modeling, STEP/STL export, dimensional/clearance checks, tolerance stack-up, CAD-to-image overlay validation, and improving STL parts or printed mounts with nut traps and countersinks.
compatibility: Local shell with Python 3.10+ and an installed parametric CAD engine (build123d, FreeCAD, CadQuery, or OpenSCAD) plus trimesh for mesh verification.
metadata:
  version: "1.0.0"
---

# Parametric CAD

Produce editable, parameterized B-rep sources with deterministic dimensional and geometric evidence. Never rely on opaque mesh-only edits when parametric solid modeling is viable.

## Workflow

1. **Define frame and parameters.** Establish a right-handed coordinate origin, physical units (`mm`), named design variables, mating tolerances, and load/access envelopes before writing geometry.
2. **Capture image datums (if reconstructing from images).** Record camera view, known scale datum (`pixels_per_mm`), perspective/distortion limits, and occluded geometry. Separate directly measured dimensions from inferred thickness or hidden features.
3. **Author editable B-rep source.** Prefer `build123d` (Python OCCT) or `FreeCAD` (Python macro / `FCStd`). Pin geometry kernel versions. Keep feature operations structured so changing a single mating dimension rebuilds downstream holes, clearances, and fillets cleanly.
4. **Verify geometry deterministically.**
   - Check single valid solid (or expected solid count), positive volume, and bounding-box dimensions against specification.
   - Export `STEP` (AP214/AP203) and re-import to verify round-trip validity, volume, and bounds.
   - Export tessellated `STL`/`3MF` with documented linear/angular tolerance and verify watertightness, single shell, volume agreement, and bounding extents (e.g., via `trimesh`).
   - For assemblies, perform 3D B-rep boolean intersections across mating solids and swept keepouts (fasteners, connectors, tool clearance, cable bend) and confirm zero unintended overlap.
   - For image reconstructions, project CAD edges back onto the source image, save an overlay render, and report pixel and millimeter residuals.
5. **Inspect visually.** Render orthogonal or isometric PNG previews and inspect them for inverted cuts, floating geometry, sharp stress risers, and missing chamfers/fillets.
   - Diagnosis: `scripts/preview.py` (fast, no Blender) for inverted cuts and floating geometry.
   - Presentation: `scripts/blender_studio.py --scene` (fasteners from the `cad_features` placements); see `references/product-rendering.md`.
6. **Hand over.** Deliver the editable source script/file, neutral `STEP`, print `STL`, visual renders, tolerance stack-up summary, and recorded tool/kernel versions.

## FDM parts (short rules)

Details and the full evidence chain: `engineer-anything/references/fdm-design-rules.md`.

- Load path first; bending and tension along the layers. Screw axis along Z so preload compresses the layers.
- Use the blocks in `scripts/cad_features.py` (`nut_trap`, `countersink`, `counterbore`, `heat_set_boss`, `rounded_union`); they record the fastener BOM. Screw length from `fdm_rules.screw_length`.
- Walls = n × line width, heights snapped to layers, 45° chamfers instead of flat overhangs, teardrop horizontal holes, bridges ≤ profile limit.
- Starting from a reference STL: `mesh_features.py analyse`, rebuild parametrically, prove required holes with `mesh_features.py preserve`.
- Too big for the printer: `split.py` (no floating half-laps). Ask before guessing a "flush" installation depth.
- No style given: one radius family, intentional seams, uniform visible screws (`engineer-anything/references/design-language.md`). Never at the cost of function.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

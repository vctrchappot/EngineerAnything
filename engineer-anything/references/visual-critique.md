# Visual Self-Critique Loop & Maker-Checker Review

A single one-shot generation rarely achieves studio or industrial fidelity. Use a closed visual and programmatic critique loop on every non-trivial 3D CAD, CGI, PCB, or hybrid assembly task.

## The closed loop (`Build → Render → Inspect → Patch`)

1. **Build editable source** with explicit named parameters (`mm` for CAD/PCB, `m` Y-up for CGI/VFX).
2. **Generate diagnostic views** — never rely on a single angle:
   - **CAD / Mechanical:** 4-view orthographic + isometric + internal cross-section (`scripts/drawing.py` HLR SVG + shaded PNG) and collision-pair highlights.
   - **CGI / Game / VFX:** Clay + wireframe pass (topology/edge-flow check), shaded PBR studio turnaround (front/side/top/3/4 hero via `scripts/blender_studio.py`), and UV checker/texel density preview.
   - **PCB / Hybrid:** Top/bottom copper + silkscreen SVGs (`kicad-cli pcb export svg`) plus populated 3D PCBA-in-enclosure cutaway view.
3. **Inspect against an explicit rubric (before claiming done):**
   - **Proportions & silhouette:** Compare primary dimensions, sweep/draft angles, and recognizable silhouettes against user reference images or blueprints.
   - **Seam, clearance & assembly reality:** Check fastener tool access, heat-set insert boss walls, O-ring groove continuity, connector plug insertion paths, wire/coax bend radii, and zero floating or interpenetrating parts.
   - **Surface & topology quality:** For CGI, check smooth vs. crisp bevel shading, zero pinched N-gons on curved surfaces, consistent pixel/texel density, and clean node hierarchy. For CAD, check fillets at stress risers and absence of sliver faces.
   - **Drawing & annotation clarity:** Confirm labels, dimensions, and view orientations match actual camera projections (no swapped front/side views, no overlapping callouts).
4. **Patch source & iterate (2–4 passes max unless user requests further refinement):** Fix root causes in the parametric source script or Blender scene — never hack exported meshes or raster images. Re-run both deterministic checks (`scripts/checks.py`) and renders until every defect is resolved.

## Maker-Checker separation (for complex projects)

For multi-discipline products, assign an independent review pass (or reviewer subagent) that **only inspects artifacts without editing**:
- **Mechanical/DFM Reviewer:** Audits wall thicknesses, overhang angles, internal CNC radii, tolerance stack-ups, and ISO drawing completeness.
- **PCB/EE Reviewer:** Audits schematic netlist against datasheets, decoupling placement, power derating, antenna keepouts, and Gerber/drill registration.
- **CGI/VFX Technical Artist Reviewer:** Audits triangle/quad budget, non-manifold edges, UV overlap, material slot naming, scale/pivot, and target-host import fidelity (After Effects / Unreal / Unity / Blender).

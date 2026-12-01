# CGI, 3D Assets, Animation & VFX Pipelines

Apply when producing visual 3D models, vehicles, aircraft, product visualizations, motion graphics assets, or real-time scenes (After Effects, Cinema 4D, Blender, Unreal Engine, Unity, WebGL/Three.js).

## Target host interchange matrix

| Target host / pipeline | Preferred formats | Coordinate & scale convention | Material & lighting notes |
| --- | --- | --- | --- |
| **Adobe After Effects (Native Advanced 3D)** | `.glb` (glTF 2.0 binary), `.obj` | Right-handed Y-up, meters (`1 unit = 1 m`), centered pivot | PBR metallic-roughness embedded in `.glb`; IBL environment maps drive metallic/glass reflections |
| **Adobe After Effects (Element 3D)** | `.obj` + `.mtl`, `.c4d` | Y-up, clean material groups per sub-part | Separate meshes/materials for animated groups (canopy, nozzles, landing gear, control surfaces); triangulated or clean quads |
| **Adobe After Effects (Cineware / C4D)** | `.c4d`, `.fbx`, `.usd` | Y-up, cm or m (declare explicitly) | Standard PBR or Redshift/Octane materials; bake procedural nodes before handoff |
| **Blender / VFX (Houdini, Maya)** | `.blend`, `.usdc`/`.usd`, `.abc` | Blender Z-up -> glTF/USD Y-up conversion verified on export | Preserve modifier stack & procedural Python (`bpy`) generator; export linear 16/32-bit OpenEXR passes |
| **Unreal Engine / Unity / Three.js** | `.glb`/`.gltf`, `.fbx`, `.usd` | glTF Y-up (`+Z` forward or `-Z` forward declared in ICD) | Metallic-roughness PBR textures (ORM packed where required), target triangle budget & LOD chain |

## Modeling & topology engineering

- **Silhouette & proportions first:** Verify length, wingspan/width, height, sweep angles, and key ratios against primary references or drawings before refining micro-details.
- **Hierarchical node naming:** Keep articulated or animatable components as discrete named nodes (`fuselage`, `canopy_glass`, `wing_l`, `wing_r`, `vstab_l`, `vstab_r`, `nozzle_l`, `nozzle_r`, `gear_nose`) with sensible local origins for keyframing in After Effects or rigging in Blender.
- **Geometry hygiene:**
  - Zero NaN/Inf vertices, zero degenerate (zero-area) triangles, consistent outward-facing winding order.
  - Hard bevels or split normals on crisp mechanical creases (intakes, panel seams, nozzle petals); smooth shading across doubly curved aerodynamic skins.
  - Non-overlapping `TEXCOORD_0` UVs for textured shaders; avoid extreme UV stretching.
- **Polycount & performance budgets:** Record target triangle count per use case (e.g., `<= 25k` for interactive WebGL / After Effects fast scrub, `<= 150k` for hero Element 3D / Advanced 3D closeup, higher for offline path-traced VFX with subdivision).

## Deterministic asset verification

Run `python3 scripts/checks.py asset-audit <path/to/model.glb|model.obj>` to verify:
- Valid binary glTF 2.0 (`.glb`) or Wavefront `.obj` structure
- Exact mesh/node count, vertex count, and triangle count against budget
- Real-world bounding box extents and pivot offset
- Presence of vertex normals (`NORMAL`), UVs (`TEXCOORD_0`), and named PBR materials
- Zero degenerate or NaN geometry

Always inspect multi-angle rendered views (top, side, front, 3/4 hero isometric) to confirm silhouette readability, symmetry, and absence of interpenetrating surfaces.

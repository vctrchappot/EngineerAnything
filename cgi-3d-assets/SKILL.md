---
name: cgi-3d-assets
description: Create, optimize, shade, rig, render, and validate production-ready 3D models and CGI/VFX assets (vehicles, aircraft, products, environments) for After Effects, Cinema 4D, Blender, Unreal Engine, Unity, and WebGL/Three.js. Use for hard-surface/organic modeling, UV unwrapping, PBR materials, glTF/GLB/USD/OBJ/FBX interchange, and asset quality audits.
compatibility: Local shell with Python 3.10+ and 3D creation/processing tools (Blender/bpy, build123d, trimesh, pygltflib, OpenUSD, or gltf-transform).
metadata:
  version: "1.0.0"
---

# CGI & 3D Asset Engineering

Produce clean, editable, pipeline-ready 3D assets with verified topology, scale, pivot alignment, UVs, PBR materials, and target-host interchange fidelity.

## Workflow

1. **Lock pipeline target & coordinate contract.** Record the destination host in `interfaces.json`:
   - **After Effects (Native Advanced 3D / Cineware / Element 3D):** Prefer binary `glTF 2.0 (.glb)` (Advanced 3D) or triangulated/quad `OBJ` with clean material groups (Element 3D) or `C4D/USD`. Confirm Y-up right-handed axes, real-world meter scale (or documented scale factor), and logical origin/pivot (e.g., center of mass or landing-gear ground plane).
   - **Real-time engines (Unreal / Unity / WebGL):** Enforce triangle budget, single/packed PBR metallic-roughness texture sets, non-overlapping lightmap UVs, and LOD plan.
   - **Offline VFX / animation (Blender / Houdini / Maya):** Keep editable native scene (`.blend`/`.py` generator) + `OpenUSD (.usd/.usdc)` or `Alembic (.abc)` caches and linear EXR passes.
2. **Model from proportions & silhouettes first.** Establish overall dimensions, reference silhouettes (top/side/front orthographic proportions), panel lines, and mechanical sub-assemblies before adding micro-detail. Keep movable parts (control surfaces, canopy, landing gear, rotors, wheels) as separate named mesh nodes with clean local pivots.
3. **Ensure clean topology, normals, and UVs.**
   - Eliminate zero-area/degenerate triangles, inverted winding, non-manifold edges (unless intentional open cards), and NaN vertices.
   - Apply crisp hard/weighted normals on mechanical bevels and smooth normals on aerodynamic skins.
   - Generate non-overlapping `TEXCOORD_0` UVs with consistent texel density before exporting.
4. **Assign physically based (PBR) materials.** Use named, clean metallic-roughness material slots (`airframe_stealth`, `canopy_glass`, `nozzle_titanium`, `emissive_afterburner`) with realistic base color, metallic, roughness, and transmission/emissive factors. Never rely on unportable proprietary shader nodes without baking maps for interchange.
5. **Audit programmatically & visually.**
   - Run `python3 engineer-anything/scripts/checks.py asset-audit <model.glb|model.obj>` to verify scale, bounds, polycount budget, normals, UVs, PBR material slots, and zero degenerate geometry.
   - Render multi-angle inspection views (front/top/side/isometric + wireframe or shaded pass) and inspect for silhouette fidelity, shading artifacts, or floating parts.
   - Diagnosis (does the geometry look right?): `engineer-anything/scripts/preview.py`, no Blender.
   - Presentation (product shots, exploded view, print beds): `blender_studio.py --scene` per `engineer-anything/references/product-rendering.md`.
6. **Hand over.** Deliver editable generator/scene source, target interchange exports (`.glb`, `.obj`, `.usd`/`.fbx`), textures/PBR definitions, multi-angle renders, and host import notes (axis/scale/lighting setup for After Effects or target engine).

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

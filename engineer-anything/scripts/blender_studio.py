#!/usr/bin/env python3
"""Headless Blender (bpy) studio renders: product renderings from a scene file, single-asset audits, interchange.

Product renderings (presentation; see references/product-rendering.md):
    python engineer-anything/scripts/blender_studio.py --scene scene.json --output-dir ./renders
        [--quality draft|final] [--shots hero,open] [--checks-only] [--device auto|cpu|gpu]

    Runs with any Python: when ``bpy`` is not importable it re-launches itself with the render environment
    (``engineer.py setup --profile render --apply``, or ``EA_RENDER_PYTHON``). Draft first (700 px, 12 samples,
    contact sheet + automatic checks); final (2200 px, 128 samples) only after a passing draft of the same scene.

Single asset, topology audit and glTF/USD export (unchanged):
    blender --background --python engineer-anything/scripts/blender_studio.py -- \
        --input model.glb --output-dir ./renders --mode clay-wireframe --export-glb clean.glb

Usage (outside Blender, checks availability and prints exact invocation):
    python3 engineer-anything/scripts/blender_studio.py --check-install
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _parse_args(argv):
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    parser = argparse.ArgumentParser(description="Headless Blender studio renderer & topology auditor")
    parser.add_argument("--check-install", action="store_true", help="Check local Blender executable availability")
    parser.add_argument("--input", type=Path, help="Input 3D asset (.glb, .gltf, .obj, .fbx, .stl)")
    parser.add_argument("--output-dir", type=Path, default=Path("./studio_out"))
    parser.add_argument("--mode", choices=("pbr", "clay", "clay-wireframe"), default="clay-wireframe")
    parser.add_argument("--resolution", type=int, default=1280)
    parser.add_argument("--samples", type=int, default=None,
                        help="Cycles samples (default 32 for --input, the quality preset for --scene)")
    parser.add_argument("--export-glb", type=Path, help="Optional normalized glTF 2.0 (.glb) output")
    parser.add_argument("--export-usd", type=Path, help="Optional OpenUSD (.usdc) output")
    scene = parser.add_argument_group("product renderings (--scene)")
    scene.add_argument("--scene", type=Path, help="Scene file (render_scene.py schema): parts, fasteners, shots")
    scene.add_argument("--quality", choices=("draft", "final"), default="draft",
                       help="draft: 700 px / 12 samples + contact sheet; final: 2200 px / 128 samples")
    scene.add_argument("--width", type=int, help="Override the image width (px)")
    scene.add_argument("--shots", help="Comma-separated shot names to render (default: all in the scene)")
    scene.add_argument("--device", choices=("auto", "cpu", "gpu"), default="auto")
    scene.add_argument("--checks-only", action="store_true", help="Build the scene and run the checks, no rendering")
    scene.add_argument("--skip-draft-check", action="store_true",
                       help="Allow --quality final without a passing draft report of the same scene")
    return parser.parse_args(argv)


def _check_blender_cli():
    candidates = [
        shutil.which("blender"),
        "/Applications/Blender.app/Contents/MacOS/Blender",
    ]
    found = next((c for c in candidates if c and Path(c).exists()), None)
    return {
        "blender_installed": bool(found),
        "executable": found,
        "download_url": "https://www.blender.org/download/",
        "install_hint": "brew install --cask blender  # or download from blender.org",
    }


def _run_in_blender(args):
    import bpy
    import bmesh
    from mathutils import Vector

    if not args.input or not args.input.is_file():
        raise SystemExit(f"Missing input asset: {args.input}")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = args.input.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(args.input))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(args.input))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(args.input))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(args.input))
    else:
        raise SystemExit(f"Unsupported extension {ext}")

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise SystemExit("No mesh objects imported")

    # Topology & UV audit across all imported mesh objects
    audit = {
        "input": str(args.input),
        "mesh_objects": len(meshes),
        "total_verts": 0,
        "total_tris": 0,
        "total_quads": 0,
        "total_ngons": 0,
        "non_manifold_edges": 0,
        "meshes_missing_uv": [],
    }
    bb_min = Vector((math.inf, math.inf, math.inf))
    bb_max = Vector((-math.inf, -math.inf, -math.inf))

    for obj in meshes:
        me = obj.data
        if not me.uv_layers:
            audit["meshes_missing_uv"].append(obj.name)
        bm = bmesh.new()
        bm.from_mesh(me)
        audit["total_verts"] += len(bm.verts)
        for f in bm.faces:
            n = len(f.verts)
            if n == 3:
                audit["total_tris"] += 1
            elif n == 4:
                audit["total_quads"] += 1
            else:
                audit["total_ngons"] += 1
        audit["non_manifold_edges"] += sum(1 for e in bm.edges if not e.is_manifold)
        bm.free()
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            bb_min = Vector((min(bb_min.x, wc.x), min(bb_min.y, wc.y), min(bb_min.z, wc.z)))
            bb_max = Vector((max(bb_max.x, wc.x), max(bb_max.y, wc.y), max(bb_max.z, wc.z)))

    center = 0.5 * (bb_min + bb_max)
    extents = bb_max - bb_min
    radius = max(extents.length * 0.5, 0.1)
    audit["extents"] = [round(v, 5) for v in extents]
    audit["quad_ratio"] = round(
        audit["total_quads"] / max(1, audit["total_tris"] + audit["total_quads"] + audit["total_ngons"]), 4
    )

    # Optional Clay / Clay-Wireframe override for topology critique
    if args.mode in ("clay", "clay-wireframe"):
        clay = bpy.data.materials.new(name="StudioClay")
        clay.use_nodes = True
        bsdf = clay.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.76, 0.78, 0.80, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.55
        for obj in meshes:
            obj.data.materials.clear()
            obj.data.materials.append(clay)
            if args.mode == "clay-wireframe":
                mod = obj.modifiers.new(name="CritiqueWire", type="WIREFRAME")
                mod.use_replace = False
                mod.thickness = max(radius * 0.0025, 0.001)

    # 3-point studio lighting + clean neutral backdrop
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = False
    scene.cycles.samples = args.samples or 32
    scene.render.resolution_x = args.resolution
    scene.render.resolution_y = int(args.resolution * 0.75)
    scene.render.image_settings.file_format = "PNG"

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.09, 0.11, 0.14, 1.0)
        bg.inputs["Strength"].default_value = 0.6

    def add_light(name, offset, energy, size):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy * (radius ** 2)
        ldata.size = size * radius
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        scene.collection.objects.link(lobj)
        lobj.location = center + Vector(offset) * radius
        direction = center - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    add_light("KeyLight", (2.2, -2.0, 2.5), 180.0, 1.4)
    add_light("FillLight", (-2.5, -1.5, 1.2), 70.0, 2.2)
    add_light("RimLight", (0.0, 2.8, 2.0), 110.0, 1.2)

    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    args.output_dir.mkdir(parents=True, exist_ok=True)
    rendered = []
    shots = [
        ("hero_3q", (2.2, -2.4, 1.3)),
        ("front", (0.0, -3.0, 0.15)),
        ("side", (3.0, 0.0, 0.15)),
        ("top", (0.0, -0.01, 3.2)),
    ]
    for shot_name, vec in shots:
        cam_obj.location = center + Vector(vec) * radius
        cam_obj.rotation_euler = (center - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
        out_img = args.output_dir / f"{args.input.stem}_{shot_name}.png"
        scene.render.filepath = str(out_img)
        bpy.ops.render.render(write_still=True)
        rendered.append(str(out_img))

    if args.export_glb:
        bpy.ops.export_scene.gltf(filepath=str(args.export_glb), export_format="GLB", export_yup=True)
    if args.export_usd:
        bpy.ops.wm.usd_export(filepath=str(args.export_usd))

    audit["rendered_views"] = rendered
    report = args.output_dir / "blender_studio_audit.json"
    report.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


def _relaunch_in_render_env():
    """Run this script again with the render interpreter (bpy). Returns the exit code or None."""
    import cad_env

    if os.environ.get("EA_RENDER_CHILD"):
        return None
    found = cad_env.resolve_render_python()
    if not found["python"]:
        return None
    argv = sys.argv[1:]
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    proc = subprocess.run([found["python"], str(Path(__file__).resolve()), *argv],
                          env={**os.environ, "EA_RENDER_CHILD": "1"})
    return proc.returncode


def main():
    args = _parse_args(sys.argv[1:])
    if args.check_install:
        info = _check_blender_cli()
        import cad_env
        info["render_python"] = cad_env.resolve_render_python()
        print(json.dumps(info, indent=2))
        return
    if args.scene:
        try:
            import bpy  # noqa: F401
        except ImportError:
            code = _relaunch_in_render_env()
            if code is None:
                raise SystemExit(
                    "--scene needs bpy. Create the render environment once:\n"
                    "  python engineer-anything/scripts/engineer.py setup --profile render --apply\n"
                    "or run inside Blender: blender --background --python blender_studio.py -- --scene scene.json")
            raise SystemExit(code)
        import product_render
        raise SystemExit(product_render.run(args))
    try:
        import bpy  # noqa: F401
    except ImportError:
        info = _check_blender_cli()
        raise SystemExit(
            "blender_studio.py must be invoked via Blender's Python runtime:\n"
            "  blender --background --python engineer-anything/scripts/blender_studio.py -- --input model.glb --output-dir ./out\n"
            f"Detected local Blender: {json.dumps(info)}"
        )
    _run_in_blender(args)


if __name__ == "__main__":
    main()

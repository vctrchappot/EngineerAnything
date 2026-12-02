#!/usr/bin/env python3
"""Automated DFM/geometry critique & Maker-Checker review-contract validator."""
import argparse
import json
import math
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from checks import asset_audit


def _finding(fid, severity, discipline, artifact, issue, recommendation):
    return {
        "id": fid,
        "severity": severity,
        "discipline": discipline,
        "artifact": str(artifact),
        "issue": issue,
        "recommendation": recommendation,
    }


def critique_mesh(mesh_path, process="fdm", max_overhang_pct=15.0, max_triangles=25000, bed_mm=(220.0, 220.0, 220.0)):
    mesh_path = Path(mesh_path)
    findings = []
    metrics = {}

    if process == "cgi" and mesh_path.suffix.lower() in (".glb", ".obj"):
        audit = asset_audit(mesh_path, max_triangles=max_triangles)
        metrics = audit
        if not audit["triangle_budget_pass"]:
            findings.append(_finding("CGI-001", "block", "cgi-3d-assets", mesh_path.name, f"Triangle count {audit['triangle_count']} exceeds budget {max_triangles}", "Decimate or retopologize mesh to stay within viewport budget"))
        if not audit["has_normals"]:
            findings.append(_finding("CGI-002", "block", "cgi-3d-assets", mesh_path.name, "Missing vertex normals", "Compute weighted/smooth normals before export"))
        if not audit["has_uvs"]:
            findings.append(_finding("CGI-003", "block", "cgi-3d-assets", mesh_path.name, "Missing TEXCOORD_0 UVs", "Unwrap non-overlapping UVs prior to glTF/OBJ export"))
        if audit["center"] and (abs(audit["center"][0]) > 0.25 or abs(audit["center"][2]) > 0.25):
            findings.append(_finding("CGI-004", "warn", "cgi-3d-assets", mesh_path.name, f"Asset X/Z pivot offset {audit['center']}", "Center root pivot on X=0, Z=0 for After Effects / DCC camera orbit"))
    else:
        import numpy as np
        import trimesh

        mesh = trimesh.load_mesh(mesh_path, force="mesh")
        extents = [round(float(v), 4) for v in mesh.extents]
        z_min = float(mesh.bounds[0][2])
        areas = np.asarray(mesh.area_faces, dtype=np.float64)
        total_area = float(areas.sum())
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        centroids = np.asarray(mesh.triangles_center, dtype=np.float64)

        # Downward overhang faces steeper than 45 deg above bed contact (Z > z_min + 0.25 mm)
        overhang_thresh = -math.cos(math.radians(45.0))  # -0.7071
        overhang_mask = (normals[:, 2] < overhang_thresh) & (centroids[:, 2] > z_min + 0.25)
        overhang_area = float(areas[overhang_mask].sum())
        overhang_pct = (overhang_area / max(total_area, 1e-9)) * 100.0

        bed_mask = (normals[:, 2] < -0.95) & (centroids[:, 2] <= z_min + 0.25)
        bed_area = float(areas[bed_mask].sum())

        metrics = {
            "file": str(mesh_path),
            "process": process,
            "extents_mm": extents,
            "watertight": bool(mesh.is_watertight),
            "shell_count": int(len(mesh.split())),
            "triangle_count": int(len(mesh.faces)),
            "surface_area_mm2": round(total_area, 2),
            "bed_contact_area_mm2": round(bed_area, 2),
            "overhang_gt45_area_mm2": round(overhang_area, 2),
            "overhang_gt45_pct": round(overhang_pct, 3),
        }

        if not mesh.is_watertight:
            findings.append(_finding("DFM-001", "block", "mechanical-cad", mesh_path.name, "Mesh is not watertight", "Repair B-rep booleans and re-export watertight STL"))
        if len(mesh.split()) != 1:
            findings.append(_finding("DFM-002", "warn", "mechanical-cad", mesh_path.name, f"Mesh contains {len(mesh.split())} disconnected shells", "Confirm intentional multi-body plate or merge solids"))
        if process == "fdm":
            if any(e > b for e, b in zip(extents, bed_mm)):
                findings.append(_finding("FDM-001", "block", "additive-manufacturing", mesh_path.name, f"Part extents {extents} exceed printer bed {list(bed_mm)} mm", "Re-orient or split part with alignment pins/fasteners"))
            if bed_area < 25.0:
                findings.append(_finding("FDM-002", "warn", "additive-manufacturing", mesh_path.name, f"Small first-layer bed contact ({bed_area:.1f} mm2)", "Add a brim or re-orient onto a larger flat datum face"))
            if overhang_pct > max_overhang_pct:
                findings.append(_finding("FDM-003", "warn", "additive-manufacturing", mesh_path.name, f"Unsupported overhang >45 deg covers {overhang_pct:.1f}% of surface area (limit {max_overhang_pct}%)", "Add chamfers, re-orient part, or enable tree supports in slicer profile"))

    blockers = sum(1 for f in findings if f["severity"] == "block")
    warnings = sum(1 for f in findings if f["severity"] == "warn")
    verdict = "block" if blockers else ("warn" if warnings else "pass")
    return {
        "verdict": verdict,
        "blocking_count": blockers,
        "warning_count": warnings,
        "metrics": metrics,
        "findings": findings,
    }


def validate_review_contract(review_path):
    """Validate an adversarial Maker-Checker review JSON contract."""
    data = json.loads(Path(review_path).read_text(encoding="utf-8"))
    for key in ("reviewer_role", "target_revision", "verdict", "findings"):
        if key not in data:
            raise ValueError(f"Review contract missing required key {key!r}")
    if data["verdict"] not in ("approve", "block"):
        raise ValueError(f"Invalid verdict {data['verdict']!r} (expected 'approve' or 'block')")
    if not isinstance(data["findings"], list):
        raise ValueError("findings must be a list")

    blockers = 0
    for f in data["findings"]:
        for k in ("id", "severity", "discipline", "artifact", "issue", "recommendation"):
            if not str(f.get(k, "")).strip():
                raise ValueError(f"Finding missing required field {k!r}")
        if f["severity"] not in ("block", "warn", "info"):
            raise ValueError(f"Invalid finding severity {f['severity']!r}")
        if f["severity"] == "block" and not f.get("resolved", False):
            blockers += 1

    if blockers > 0 and data["verdict"] == "approve":
        raise ValueError(f"Review cannot approve with {blockers} unresolved blocking finding(s)")
    passed = (data["verdict"] == "approve" and blockers == 0)
    return {
        "reviewer_role": data["reviewer_role"],
        "target_revision": data["target_revision"],
        "verdict": data["verdict"],
        "unresolved_blockers": blockers,
        "total_findings": len(data["findings"]),
        "pass": passed,
    }


def build_contact_sheet(images, output_path, title="EngineerAnything Visual Critique Sheet", subtitle=""):
    """Assemble 2-4 rendered PNG views into a 2x2 high-contrast inspection contact sheet (requires Pillow)."""
    from PIL import Image, ImageDraw

    imgs = [Image.open(Path(im)).convert("RGB") for im in images]
    if not imgs:
        raise ValueError("Provide at least one image for contact sheet")
    tile_w, tile_h = 640, 480
    header_h = 56
    cols = 2 if len(imgs) > 1 else 1
    rows = (len(imgs) + cols - 1) // cols
    pad = 12
    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = header_h + rows * tile_h + (rows + 1) * pad
    canvas = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 12), title, fill=(248, 250, 252))
    if subtitle:
        draw.text((pad, 32), subtitle, fill=(148, 163, 184))

    for idx, (im, src_path) in enumerate(zip(imgs, images)):
        r, c = divmod(idx, cols)
        im_copy = im.copy()
        im_copy.thumbnail((tile_w, tile_h - 22))
        x = pad + c * (tile_w + pad)
        y = header_h + pad + r * (tile_h + pad)
        draw.rectangle([x, y, x + tile_w, y + tile_h], fill=(30, 41, 59), outline=(71, 85, 105))
        ox = x + (tile_w - im_copy.width) // 2
        oy = y + (tile_h - 22 - im_copy.height) // 2
        canvas.paste(im_copy, (ox, oy))
        draw.text((x + 8, y + tile_h - 18), Path(src_path).name, fill=(203, 213, 225))

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return {"contact_sheet": str(out), "images_included": len(imgs), "size_px": [sheet_w, sheet_h], "pass": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    pm = sub.add_parser("mesh", help="Run automated DFM / CGI mesh critique")
    pm.add_argument("file", type=Path)
    pm.add_argument("--process", choices=("fdm", "sla", "cnc", "cgi"), default="fdm")
    pm.add_argument("--max-overhang-pct", type=float, default=15.0)
    pm.add_argument("--max-triangles", type=int, default=25000)

    pp = sub.add_parser("printability", help="FDM printability: islands, bridges, cantilevers, thin walls, build volume")
    pp.add_argument("file", type=Path, help="STL in print orientation (Z up)")
    pp.add_argument("--profile", help="Project dir (interfaces.json fabrication.fdm) or profile JSON")
    pp.add_argument("--bed", type=float, nargs=3, metavar=("X", "Y", "Z"), help="Build volume in mm")
    pp.add_argument("--layer", type=float, help="Layer height (mm)")
    pp.add_argument("--line-width", type=float, help="Extrusion line width (mm)")
    pp.add_argument("--max-bridge", type=float, help="Bridge span warning limit (default 10 mm)")
    pp.add_argument("--max-cantilever", type=float, help="Blocking one-sided overhang depth (default 2 mm)")
    pp.add_argument("--overhang-deg", type=float, help="Overhang limit from vertical (default 45)")
    pp.add_argument("--material", help="Material preset for the mass estimate")
    pp.add_argument("--layer-step", type=float, help="Analysis slice spacing (default: layer height)")
    pp.add_argument("--png", type=Path, help="Write a PNG with problem areas marked")
    pp.add_argument("--output", type=Path, help="Also write the JSON report here")

    pr = sub.add_parser("review-contract", help="Validate Maker-Checker JSON review report")
    pr.add_argument("review", type=Path)

    pc = sub.add_parser("contact-sheet", help="Stitch multi-angle renders into one 2x2 inspection PNG")
    pc.add_argument("output", type=Path)
    pc.add_argument("images", nargs="*", type=Path)
    pc.add_argument("--mesh", action="append", type=Path, default=[],
                    help="Render these meshes with the built-in z-buffer renderer (no Blender needed) instead of images")
    pc.add_argument("--views", default="iso,top,front,right")
    pc.add_argument("--explode", type=float, default=0.0)
    pc.add_argument("--title", default="EngineerAnything Visual Critique Sheet")
    pc.add_argument("--subtitle", default="")

    args = parser.parse_args()
    try:
        if args.command == "mesh":
            res = critique_mesh(args.file, args.process, args.max_overhang_pct, args.max_triangles)
            ok = res["verdict"] != "block"
        elif args.command == "printability":
            import printability
            prof = printability.load_profile(args.profile, {
                "bed_mm": args.bed, "layer_mm": args.layer, "line_width_mm": args.line_width,
                "max_bridge_mm": args.max_bridge, "max_cantilever_mm": args.max_cantilever,
                "overhang_deg": args.overhang_deg, "material": args.material})
            res = printability.analyse(args.file, prof, png=args.png, layer_step=args.layer_step)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
            ok = res["verdict"] != "block"
        elif args.command == "review-contract":
            res = validate_review_contract(args.review)
            ok = res["pass"]
        else:
            if args.mesh:
                import shutil
                import tempfile
                import preview
                tmp = Path(tempfile.mkdtemp(prefix="ea-sheet-"))
                rendered = preview.render_files(tmp / "view.png", args.mesh,
                                                [v.strip() for v in args.views.split(",") if v.strip()],
                                                explode=args.explode, dims=True, separate=True)
                images = [Path(f) for f in rendered["files"]] + list(args.images)
                res = build_contact_sheet(images, args.output, args.title, args.subtitle)
                res["renderer"] = rendered["renderer"] + ("" if shutil.which("blender") else " (Blender not found)")
                shutil.rmtree(tmp, ignore_errors=True)
            elif args.images:
                res = build_contact_sheet(args.images, args.output, args.title, args.subtitle)
            else:
                raise ValueError("contact-sheet needs images or --mesh")
            ok = res["pass"]
        print(json.dumps(res, indent=2))
        if not ok:
            raise SystemExit(2)
    except ImportError as exc:
        parser.exit(1, f"critique: missing dependency ({exc}); run `python engineer-anything/scripts/engineer.py "
                       "setup --apply` and use the CAD interpreter\n")
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"critique: {exc}\n")


if __name__ == "__main__":
    main()

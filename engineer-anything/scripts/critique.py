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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    pm = sub.add_parser("mesh", help="Run automated DFM / CGI mesh critique")
    pm.add_argument("file", type=Path)
    pm.add_argument("--process", choices=("fdm", "sla", "cnc", "cgi"), default="fdm")
    pm.add_argument("--max-overhang-pct", type=float, default=15.0)
    pm.add_argument("--max-triangles", type=int, default=25000)

    pr = sub.add_parser("review-contract", help="Validate Maker-Checker JSON review report")
    pr.add_argument("review", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "mesh":
            res = critique_mesh(args.file, args.process, args.max_overhang_pct, args.max_triangles)
            ok = res["verdict"] != "block"
        else:
            res = validate_review_contract(args.review)
            ok = res["pass"]
        print(json.dumps(res, indent=2))
        if not ok:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"critique: {exc}\n")


if __name__ == "__main__":
    main()

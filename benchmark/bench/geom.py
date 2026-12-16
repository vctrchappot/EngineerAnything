"""Geometry helpers shared by the graders. Runs in the EngineerAnything CAD venv (build123d + trimesh)."""
from __future__ import annotations

import math
from pathlib import Path


def load_step(path: Path):
    from build123d import import_step

    return import_step(str(path))


def solids(shape):
    try:
        return list(shape.solids())
    except Exception:  # noqa: BLE001
        return []


def inside(shape, x: float, y: float, z: float) -> bool:
    from build123d import Vector

    return bool(shape.is_inside(Vector(x, y, z), tolerance=1e-4))


def bbox(shape):
    bb = shape.bounding_box()
    return (bb.min.X, bb.min.Y, bb.min.Z), (bb.max.X, bb.max.Y, bb.max.Z)


def ring(cx: float, cy: float, r: float, n: int = 12):
    for k in range(n):
        a = 2 * math.pi * k / n
        yield cx + r * math.cos(a), cy + r * math.sin(a)


def stl_info(path: Path) -> dict:
    import trimesh

    mesh = trimesh.load_mesh(str(path), force="mesh")
    bodies = mesh.split(only_watertight=False)
    ext = mesh.bounds[1] - mesh.bounds[0]
    return {
        "watertight": bool(mesh.is_watertight),
        "bodies": len(bodies),
        "volume_mm3": float(abs(mesh.volume)) if mesh.is_watertight else None,
        "extent_mm": [float(v) for v in ext],
        "faces": int(len(mesh.faces)),
    }

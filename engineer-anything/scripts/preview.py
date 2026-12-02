#!/usr/bin/env python3
"""Lightweight software renderer (numpy z-buffer, no Blender, no GPU, no OpenGL).

  preview.py OUT.png part.stl [more.stl ...] [--views iso,top,front,right,bottom] [--size 900 700]
             [--explode 0.6] [--dims] [--colors "#4c78a8,#f58518"] [--separate]

Every triangle is rasterised into a per-pixel depth buffer, so occlusion is exact regardless of draw order:
small parts on a large base plate, interpenetrating bodies and long thin parts all render correctly (the
painter's algorithm in matplotlib does not). Views are orthographic. Edges come from depth, normal and part-id
discontinuities in image space; images are rendered at 2x and downsampled. ``--explode`` moves each part away
from the assembly centre (exploded view); ``--dims`` adds the overall bounding-box size per view.

Python API: ``render(meshes, view, size, ...) -> (PIL.Image, info)`` and ``project(points, camera)`` to place
markers (used by printability PNGs and ``critique.py contact-sheet --mesh``).
"""
import argparse
import json
import math
import sys
from pathlib import Path

PALETTE = ["#4c78a8", "#f58518", "#54a24b", "#e45756", "#72b7b2", "#eeca3b", "#b279a2", "#ff9da6", "#9d755d"]
VIEWS = {
    # forward (camera looks along), up hint
    "iso": ((-1.0, 1.0, -1.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    "bottom": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "front": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
}
BACKGROUND = (246, 247, 249)
EDGE = (40, 44, 52)


def _np():
    import numpy as np
    return np


def hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def camera(view):
    np = _np()
    if isinstance(view, str):
        if view not in VIEWS:
            raise ValueError(f"Unknown view {view!r}; choose from {sorted(VIEWS)}")
        fwd, up = VIEWS[view]
    else:
        fwd, up = view
    f = np.asarray(fwd, float)
    f /= np.linalg.norm(f)
    up = np.asarray(up, float)
    r = np.cross(f, up)
    if np.linalg.norm(r) < 1e-9:
        r = np.cross(f, [0.0, 1.0, 0.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return {"name": view if isinstance(view, str) else "custom", "right": r, "up": u, "forward": f}


def project(points, cam, frame=None):
    """World points -> (px, py, depth) for a camera; ``frame`` maps view coordinates to pixels."""
    np = _np()
    p = np.asarray(points, float)
    x, y, d = p @ cam["right"], p @ cam["up"], p @ cam["forward"]
    if frame is None:
        return x, y, d
    s, x0, y0, h = frame["scale"], frame["x0"], frame["y0"], frame["height"]
    return (x - x0) * s + frame["margin"], h - ((y - y0) * s + frame["margin"]), d


def _rasterize(tri_xy, tri_z, width, height, chunk=4_000_000):
    """Nearest triangle per pixel. tri_xy (m,3,2) pixels, tri_z (m,3) depth -> (depth buf, tri index buf)."""
    np = _np()
    depth = np.full(height * width, np.inf)
    owner = np.full(height * width, -1, dtype=np.int64)
    xmin = np.clip(np.floor(tri_xy[:, :, 0].min(1)).astype(np.int64), 0, width - 1)
    xmax = np.clip(np.ceil(tri_xy[:, :, 0].max(1)).astype(np.int64), 0, width - 1)
    ymin = np.clip(np.floor(tri_xy[:, :, 1].min(1)).astype(np.int64), 0, height - 1)
    ymax = np.clip(np.ceil(tri_xy[:, :, 1].max(1)).astype(np.int64), 0, height - 1)
    bw, bh = xmax - xmin + 1, ymax - ymin + 1
    a = tri_xy[:, 0]
    b = tri_xy[:, 1]
    c = tri_xy[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    valid = np.abs(area) > 1e-12
    counts = np.where(valid, bw * bh, 0)
    order = np.arange(len(tri_xy))
    start = 0
    cum = np.cumsum(counts)
    while start < len(order):
        base = cum[start - 1] if start else 0
        stop = int(np.searchsorted(cum, base + chunk, side="right"))
        stop = max(stop, start + 1)
        idx = order[start:stop]
        idx = idx[counts[idx] > 0]
        start = stop
        if len(idx) == 0:
            continue
        n = counts[idx]
        tri = np.repeat(idx, n)
        local = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        px = xmin[tri] + local % bw[tri]
        py = ymin[tri] + local // bw[tri]
        cx, cy = px + 0.5, py + 0.5
        A, B, C = a[tri], b[tri], c[tri]
        w0 = (B[:, 0] - cx) * (C[:, 1] - cy) - (B[:, 1] - cy) * (C[:, 0] - cx)
        w1 = (C[:, 0] - cx) * (A[:, 1] - cy) - (C[:, 1] - cy) * (A[:, 0] - cx)
        w2 = (A[:, 0] - cx) * (B[:, 1] - cy) - (A[:, 1] - cy) * (B[:, 0] - cx)
        ar = area[tri]
        w0, w1, w2 = w0 / ar, w1 / ar, w2 / ar
        inside = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not inside.any():
            continue
        tri, px, py = tri[inside], px[inside], py[inside]
        z = w0[inside] * tri_z[tri, 0] + w1[inside] * tri_z[tri, 1] + w2[inside] * tri_z[tri, 2]
        pix = py * width + px
        srt = np.lexsort((z, pix))
        pix, z, tri = pix[srt], z[srt], tri[srt]
        first = np.ones(len(pix), dtype=bool)
        first[1:] = pix[1:] != pix[:-1]
        pix, z, tri = pix[first], z[first], tri[first]
        better = z < depth[pix]
        depth[pix[better]] = z[better]
        owner[pix[better]] = tri[better]
    return depth.reshape(height, width), owner.reshape(height, width)


def load_meshes(paths):
    import trimesh
    out = []
    for p in paths:
        m = trimesh.load(str(p), force="mesh")
        out.append(m)
    return out


def render(meshes, view="iso", size=(900, 700), colors=None, explode=0.0, dims=False, face_colors=None,
           supersample=2, title=None, frame=None):
    """Render meshes (trimesh) into a PIL image. Returns (image, info with frame for ``project``)."""
    np = _np()
    from PIL import Image, ImageDraw

    cam = camera(view)
    colors = colors or PALETTE
    W, H = size[0] * supersample, size[1] * supersample
    margin = 0.07 * min(W, H)
    verts_all, tris, tri_part, tri_rgb, normals = [], [], [], [], []
    centers = [m.bounds.mean(0) for m in meshes]
    hub = np.mean(centers, axis=0) if centers else np.zeros(3)
    offset = 0
    for k, m in enumerate(meshes):
        v = np.asarray(m.vertices, float)
        if explode:
            v = v + (centers[k] - hub) * explode
        verts_all.append(v)
        f = np.asarray(m.faces, np.int64)
        tris.append(f + offset)
        offset += len(v)
        tri_part.append(np.full(len(f), k))
        base = np.array(hex_rgb(colors[k % len(colors)]) if isinstance(colors[k % len(colors)], str)
                        else colors[k % len(colors)], float)
        rgb = np.tile(base, (len(f), 1))
        if face_colors is not None and face_colors[k] is not None:
            rgb = np.asarray(face_colors[k], float)[:, :3]
        tri_rgb.append(rgb)
        normals.append(np.asarray(m.face_normals, float))
    V = np.vstack(verts_all)
    F = np.vstack(tris)
    part = np.concatenate(tri_part)
    RGB = np.vstack(tri_rgb)
    N = np.vstack(normals)
    x, y, d = project(V, cam)
    if frame is None:
        span = max(x.max() - x.min(), 1e-9), max(y.max() - y.min(), 1e-9)
        scale = min((W - 2 * margin) / span[0], (H - 2 * margin) / span[1])
        x0 = x.min() - ((W - 2 * margin) / scale - span[0]) / 2
        y0 = y.min() - ((H - 2 * margin) / scale - span[1]) / 2
        frame = {"scale": scale, "x0": x0, "y0": y0, "height": H, "margin": margin}
    else:
        frame = {k: (v * supersample if k in ("scale", "height", "margin") else v) for k, v in frame.items()}
    px, py, _ = project(V, cam, frame)
    tri_xy = np.stack([np.stack([px[F[:, i]], py[F[:, i]]], 1) for i in range(3)], 1)
    tri_z = np.stack([d[F[:, i]] for i in range(3)], 1)
    depth, owner = _rasterize(tri_xy, tri_z, W, H)
    hit = owner >= 0
    light = -cam["forward"] * 0.55 + cam["up"] * 0.55 + cam["right"] * 0.35
    light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(N @ light)
    img = np.empty((H, W, 3))
    img[:] = np.array(BACKGROUND) / 255.0
    img[hit] = RGB[owner[hit]] * shade[owner[hit], None]
    # image-space edges: silhouette, part boundaries, creases and depth steps
    edge = np.zeros((H, W), dtype=bool)
    extent = float(np.ptp(d)) or 1.0
    pid = np.where(hit, part[np.clip(owner, 0, None)], -1)
    nrm = np.where(hit[..., None], N[np.clip(owner, 0, None)], 0.0)
    dbuf = np.where(hit, depth, 0.0)  # no inf - inf on background pixels
    for dy, dx in ((0, 1), (1, 0)):
        a = (slice(0, H - dy), slice(0, W - dx))
        b = (slice(dy, H), slice(dx, W))
        e = (hit[a] != hit[b]) | (pid[a] != pid[b])
        both = hit[a] & hit[b]
        e |= both & (np.abs(dbuf[a] - dbuf[b]) > 0.004 * extent * max(1.0, 2.0 / supersample))
        e |= both & ((nrm[a] * nrm[b]).sum(-1) < math.cos(math.radians(28)))
        edge[a] |= e
    img[edge] = np.array(EDGE) / 255.0
    image = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).resize(size, Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    out_frame = {k: (v / supersample if k in ("scale", "height", "margin") else v) for k, v in frame.items()}
    info = {"view": cam["name"], "frame": out_frame, "pixels_covered": int(hit.sum() / supersample ** 2),
            "visible_pixels_per_part": [int((pid == k).sum() / supersample ** 2) for k in range(len(meshes))]}
    if dims:
        lo = np.min([v.min(0) for v in verts_all], axis=0)
        hi = np.max([v.max(0) for v in verts_all], axis=0)
        size_mm = hi - lo
        rx = abs(cam["right"]) @ size_mm if cam["name"] != "iso" else None
        uy = abs(cam["up"]) @ size_mm if cam["name"] != "iso" else None
        label = (f"{size_mm[0]:.1f} x {size_mm[1]:.1f} x {size_mm[2]:.1f} mm" if rx is None
                 else f"{rx:.1f} mm  x  {uy:.1f} mm")
        _dimension_overlay(draw, image.size, px / supersample, py / supersample, label)
        info["dimensions_mm"] = [round(float(v), 3) for v in size_mm]
    draw.text((8, 6), title or cam["name"], fill=EDGE)
    return image, info


def _dimension_overlay(draw, size, px, py, label):
    x0, x1, y1 = float(px.min()), float(px.max()), float(py.max())
    y = min(y1 + 14, size[1] - 16)
    draw.line([(x0, y), (x1, y)], fill=(200, 30, 30), width=1)
    for xx in (x0, x1):
        draw.line([(xx, y - 5), (xx, y + 5)], fill=(200, 30, 30), width=1)
    draw.text(((x0 + x1) / 2 - 3.2 * len(label), y + 2), label, fill=(200, 30, 30))


def sheet(images, columns=2, title=None, pad=10):
    from PIL import Image, ImageDraw
    w = max(i.size[0] for i in images)
    h = max(i.size[1] for i in images)
    rows = (len(images) + columns - 1) // columns
    head = 30 if title else 0
    canvas = Image.new("RGB", (columns * w + (columns + 1) * pad, rows * h + (rows + 1) * pad + head), (255, 255, 255))
    for k, im in enumerate(images):
        r, c = divmod(k, columns)
        canvas.paste(im, (pad + c * (w + pad), head + pad + r * (h + pad)))
    if title:
        ImageDraw.Draw(canvas).text((pad, 8), title, fill=EDGE)
    return canvas


def render_files(out, paths, views=("iso", "top", "front", "right"), size=(900, 700), explode=0.0, dims=False,
                 colors=None, separate=False, title=None):
    meshes = load_meshes(paths)
    images, infos = [], {}
    for view in views:
        img, info = render(meshes, view, size, colors, explode, dims)
        images.append(img)
        infos[view] = info
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    files = []
    if separate or len(images) == 1:
        for view, img in zip(views, images):
            path = out if len(images) == 1 else out.with_name(f"{out.stem}_{view}{out.suffix}")
            img.save(path)
            files.append(str(path))
    else:
        sheet(images, 2, title or ", ".join(Path(p).name for p in paths)).save(out)
        files.append(str(out))
    return {"files": files, "parts": [str(p) for p in paths], "renderer": "numpy z-buffer (preview.py)",
            "views": infos}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("meshes", nargs="+", type=Path)
    ap.add_argument("--views", default="iso,top,front,right")
    ap.add_argument("--size", type=int, nargs=2, default=(900, 700))
    ap.add_argument("--explode", type=float, default=0.0, help="Exploded view factor (0 = assembled)")
    ap.add_argument("--dims", action="store_true", help="Overlay overall dimensions")
    ap.add_argument("--colors", help="Comma-separated hex colours per part")
    ap.add_argument("--separate", action="store_true", help="One PNG per view instead of a sheet")
    ap.add_argument("--title")
    args = ap.parse_args(argv)
    try:
        res = render_files(args.out, args.meshes, [v.strip() for v in args.views.split(",") if v.strip()],
                           tuple(args.size), args.explode, args.dims,
                           args.colors.split(",") if args.colors else None, args.separate, args.title)
    except ImportError as exc:
        print(f"preview: missing dependency ({exc}); run `python engineer-anything/scripts/engineer.py setup --apply`",
              file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"preview: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

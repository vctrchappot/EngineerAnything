#!/usr/bin/env python3
"""General linear-elastic 3D FEM (Tet4) for printed and machined parts: selectors, load cases, variants.

Input is a STEP solid (gmsh OpenCASCADE import) or a closed STL (gmsh ``classifySurfaces``). Supports and
loads are defined in a JSON (or YAML, if PyYAML is installed) load file through geometric **selectors**, so
nothing is tied to one part. All load cases share one LU factorisation.

Units: mm, N, MPa (N/mm^2), N*mm for moments given as ``moment_nm`` (converted from N*m).

Usage:
  fea.py part.step --loads loads.json [--material PETG] [--mesh-size-mm 2.5] [--convergence]
  fea.py --compare a.step b.step c.stl --loads loads.json --material PETG
  fea.py --list-materials

Elements: quadratic Tet10 by default (``--order 2``), linear Tet4 with ``--order 1``.

Exit codes: 0 all criteria pass, 2 a criterion fails (safety factor, deflection, equilibrium),
1 input/meshing error (JSON on stderr is not emitted; the message explains the cause).

Load file (JSON):
{
  "material": "PETG",                 # preset name from assets/materials.json or an inline dict
  "layer_axis": "z",                  # build direction: tension across layers is checked separately
  "mesh_size_mm": 2.5,
  "supports": [{"name": "lid screws", "fix": "xyz",
                "selector": {"type": "annulus", "centers": [[-57, -39], [57, -39]], "r_in": 0, "r_out": 5, "z": "min"}}],
  "load_cases": [{"name": "pull 100 N",
                  "loads": [{"selector": {"type": "cylinder_wall", "centers": [[-47, -37]], "r": 2.075},
                             "force_n": [0, 0, 100]}],
                  "max_displacement_mm": 0.5}],
  "criteria": {"min_safety_factor": 3.0}
}

Selectors (``type``): ``cylinder_wall`` (center|centers, r, tol, axis, range), ``annulus`` (center|centers, r_in,
r_out, z, tol), ``face_z``/``face_x``/``face_y`` (value: number|"min"|"max", tol), ``box`` (min, max),
``nodes_near_point`` (point, radius | count). A list of selectors is their union; ``"exclude"`` subtracts one.
Loads: ``force_n`` (total vector, distributed by tributary surface area unless ``"distribution": "uniform"``) and/or
``moment_nm`` (about ``about`` or the selection centroid, distributed as a rigid-body rotation field).
Supports: ``fix`` is any of "x", "y", "z", "xy", "xyz" ... (only those directions are held).
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
MATERIALS_FILE = SCRIPTS_DIR.parent / "assets" / "materials.json"
AXES = {"x": 0, "y": 1, "z": 2}
DEFAULT_TOL = 0.15
LU_MAX_DOFS = 150_000  # above this, use AMG-preconditioned CG when pyamg is installed


class FeaError(Exception):
    """Input, selector or meshing problem (exit code 1)."""


def _np():
    try:
        import numpy as np
        return np
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise FeaError("numpy/scipy missing: run `python engineer-anything/scripts/engineer.py setup --apply` "
                       "and use the interpreter it reports") from exc


# --------------------------------------------------------------------------- materials

def load_materials(path=MATERIALS_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))["materials"]


def resolve_material(spec, overrides=None):
    """Material dict from a preset name or inline dict, with optional numeric overrides."""
    if spec is None:
        spec = "PETG"
    if isinstance(spec, str):
        presets = load_materials()  # only needed for named presets (scripts may run without assets/)
        key = spec.strip()
        match = next((k for k in presets if k.lower() == key.lower()), None)
        if match is None:
            raise FeaError(f"Unknown material {spec!r}; presets: {sorted(presets)}")
        mat = {"name": match, **presets[match]}
    elif isinstance(spec, dict):
        mat = dict(spec)
        mat.setdefault("name", "custom")
    else:
        raise FeaError("material must be a preset name or an object")
    for key, value in (overrides or {}).items():
        if value is not None:
            mat[key] = value
    for key in ("E_mpa", "nu", "strength_mpa"):
        if not isinstance(mat.get(key), (int, float)):
            raise FeaError(f"Material {mat['name']!r} lacks numeric {key}")
    mat.setdefault("layer_strength_factor", 1.0)
    mat.setdefault("density_g_cm3", None)
    mat["layer_strength_mpa"] = round(mat["strength_mpa"] * mat["layer_strength_factor"], 3)
    return mat


# --------------------------------------------------------------------------- meshing

def parse_msh2(msh_path):
    """Parse a gmsh MSH 2.2 ASCII file -> (nodes (N,3), tets (M,4|10) zero-based)."""
    np = _np()
    lines = Path(msh_path).read_text(encoding="utf-8", errors="replace").splitlines()
    nodes, tets = {}, []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line == "$Nodes":
            n = int(lines[i + 1])
            for k in range(i + 2, i + 2 + n):
                parts = lines[k].split()
                nodes[int(parts[0])] = (float(parts[1]), float(parts[2]), float(parts[3]))
            i += n + 3
        elif line == "$Elements":
            m = int(lines[i + 1])
            for k in range(i + 2, i + 2 + m):
                parts = lines[k].split()
                etype = int(parts[1])
                if etype in (4, 11):  # Tet4 / Tet10
                    ntags = int(parts[2])
                    tets.append([int(x) for x in parts[3 + ntags:3 + ntags + (4 if etype == 4 else 10)]])
            i += m + 3
        else:
            i += 1
    if not nodes or not tets:
        raise FeaError("gmsh produced no tetrahedra")
    ids = sorted(nodes)
    index = {nid: k for k, nid in enumerate(ids)}
    return (np.array([nodes[n] for n in ids], dtype=float),
            np.array([[index[n] for n in t] for t in tets], dtype=np.int64))


def _mesh_with_api(model, h, out_npz, order=2):
    import gmsh
    import numpy as np

    gmsh.initialize(["gmsh", "-noenv"], readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", max(1, min(4, os.cpu_count() or 1)))
        if str(model).lower().endswith(".stl"):
            gmsh.merge(str(model))
            gmsh.model.mesh.classifySurfaces(math.pi / 4, True, True, math.pi)
            gmsh.model.mesh.createGeometry()
            surfaces = [tag for _, tag in gmsh.model.getEntities(2)]
            if not surfaces:
                raise RuntimeError("STL has no classifiable surfaces")
            gmsh.model.geo.addVolume([gmsh.model.geo.addSurfaceLoop(surfaces)])
            gmsh.model.geo.synchronize()
        else:
            gmsh.model.occ.importShapes(str(model))
            gmsh.model.occ.synchronize()
            if not gmsh.model.getEntities(3):
                raise RuntimeError("STEP file contains no solid volume")
        gmsh.option.setNumber("Mesh.MeshSizeMax", h)
        gmsh.option.setNumber("Mesh.MeshSizeMin", h * 0.3)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 12)
        gmsh.option.setNumber("Mesh.Optimize", 1)
        gmsh.model.mesh.generate(3)
        if order == 2:
            gmsh.model.mesh.setOrder(2)
        tags, xyz, _ = gmsh.model.mesh.getNodes()
        etype, width = (11, 10) if order == 2 else (4, 4)
        _, conn = gmsh.model.mesh.getElementsByType(etype)
        if len(conn) == 0:
            raise RuntimeError("no tetrahedra generated")
        lookup = np.zeros(int(tags.max()) + 1, dtype=np.int64)
        lookup[tags.astype(np.int64)] = np.arange(len(tags))
        tets = lookup[conn.astype(np.int64)].reshape(-1, width)
        used = np.unique(tets)
        remap = np.full(len(tags), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        np.savez(out_npz, nodes=xyz.reshape(-1, 3)[used], tets=remap[tets], version=gmsh.__version__)
    finally:
        gmsh.finalize()


def _mesh_with_cli(model, h, workdir, order=2):
    gmsh = shutil.which("gmsh")
    if not gmsh:
        raise FeaError("gmsh not available: install the Python API (`engineer.py setup --apply` or "
                       "`uv pip install gmsh==4.15.2`) or put the gmsh executable on PATH")
    src = Path(model).resolve()
    if src.suffix.lower() == ".stl":
        geo = Path(workdir) / "stl.geo"
        geo.write_text(
            f'Merge "{src.as_posix()}";\nClassifySurfaces{{Pi/4, 1, 1, Pi}};\nCreateGeometry;\n'
            "Surface Loop(1) = Surface{:};\nVolume(1) = {1};\n", encoding="utf-8")
        src = geo
    out = Path(workdir) / "mesh.msh"
    proc = subprocess.run(
        [gmsh, str(src), "-3", "-order", str(order), "-format", "msh2", "-clmax", str(h), "-clmin", str(h * 0.3),
         "-clcurv", "12", "-o", str(out)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    if proc.returncode != 0 or not out.exists():
        raise FeaError(f"gmsh CLI failed: {(proc.stderr or proc.stdout)[-600:]}")
    version = subprocess.run([gmsh, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True).stdout.strip()
    nodes, tets = parse_msh2(out)
    return nodes, tets, f"{version} (CLI)"


def mesh_model(model, h, timeout_s=300.0, order=2):
    """Tet-mesh ``model`` (STEP/STL) with target size ``h`` and element ``order`` (1: Tet4, 2: Tet10).

    Returns (nodes, tets, info).

    The gmsh API runs in a child process so a non-meshable STL cannot hang the caller: after
    ``timeout_s`` it is killed and a clear error is raised.
    """
    np = _np()
    model = Path(model)
    if not model.is_file():
        raise FeaError(f"Model not found: {model}")
    if model.suffix.lower() not in (".step", ".stp", ".stl"):
        raise FeaError(f"Unsupported model format {model.suffix!r} (use STEP or STL)")
    t0 = time.perf_counter()
    try:
        import gmsh  # noqa: F401
        have_api = True
    except ImportError:
        have_api = False
    with tempfile.TemporaryDirectory(prefix="ea-fea-") as tmp:
        if have_api:
            out = Path(tmp) / "mesh.npz"
            cmd = [sys.executable, str(Path(__file__).resolve()), "--_mesh-worker", str(model.resolve()), str(h), str(out),
                   str(order)]
            try:
                proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                      errors="replace", timeout=timeout_s)
            except subprocess.TimeoutExpired:
                raise FeaError(
                    f"Mesh not meshable within {timeout_s:.0f} s ({model.name}): gmsh did not finish. "
                    "A closed volume model is needed (export STEP from the CAD source, or repair the STL).")
            if proc.returncode != 0 or not out.exists():
                detail = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["unknown error"]
                hint = (" Mesh not meshable: a closed volume model is needed (STEP preferred)."
                        if model.suffix.lower() == ".stl" else "")
                raise FeaError(f"gmsh failed on {model.name}: {detail[0]}.{hint}")
            with np.load(out) as data:  # close before the temp dir is removed (Windows file locks)
                nodes, tets = data["nodes"].copy(), data["tets"].copy()
                version = f"{data['version']} (python API)"
        else:
            nodes, tets, version = _mesh_with_cli(model, h, tmp, order)
    return nodes, tets, {"mesher": f"gmsh {version}", "mesh_size_mm": h, "element": "Tet10" if order == 2 else "Tet4",
                         "mesh_seconds": round(time.perf_counter() - t0, 2)}


# --------------------------------------------------------------------------- selectors

def _value(spec, coords, axis):
    if spec in ("min", "max"):
        return float(getattr(coords[:, axis], spec)())
    return float(spec)


def _centers(sel):
    if "centers" in sel:
        return [tuple(c) for c in sel["centers"]]
    if "center" in sel:
        return [tuple(sel["center"])]
    raise FeaError(f"Selector {sel.get('type')!r} needs center or centers")


def select_nodes(coords, sel):
    """Boolean mask of nodes matched by a selector (dict) or a list of selectors (union)."""
    np = _np()
    if isinstance(sel, list):
        mask = np.zeros(len(coords), dtype=bool)
        for item in sel:
            mask |= select_nodes(coords, item)
        return mask
    if not isinstance(sel, dict) or "type" not in sel:
        raise FeaError(f"Invalid selector {sel!r}")
    kind = sel["type"]
    tol = float(sel.get("tol", DEFAULT_TOL))
    if kind == "cylinder_wall":
        ax = AXES[sel.get("axis", "z")]
        u, v = [a for a in range(3) if a != ax]
        r = float(sel["r"])
        mask = np.zeros(len(coords), dtype=bool)
        for c in _centers(sel):
            dist = np.hypot(coords[:, u] - c[0], coords[:, v] - c[1])
            mask |= np.abs(dist - r) <= tol
        if "range" in sel:
            lo, hi = (_value(x, coords, ax) for x in sel["range"])
            mask &= (coords[:, ax] >= lo - tol) & (coords[:, ax] <= hi + tol)
    elif kind == "annulus":
        ax = AXES[sel.get("axis", "z")]
        u, v = [a for a in range(3) if a != ax]
        plane = _value(sel.get("z", sel.get("value", "min")), coords, ax)
        r_in, r_out = float(sel.get("r_in", 0.0)), float(sel["r_out"])
        on_plane = np.abs(coords[:, ax] - plane) <= tol
        mask = np.zeros(len(coords), dtype=bool)
        for c in _centers(sel):
            dist = np.hypot(coords[:, u] - c[0], coords[:, v] - c[1])
            mask |= on_plane & (dist >= r_in - 1e-9) & (dist <= r_out)
    elif kind in ("face_x", "face_y", "face_z"):
        ax = AXES[kind[-1]]
        value = _value(sel.get("value", sel.get(kind[-1], "min")), coords, ax)
        mask = np.abs(coords[:, ax] - value) <= tol
    elif kind == "box":
        lo, hi = np.asarray(sel["min"], float), np.asarray(sel["max"], float)
        mask = np.all((coords >= lo - 1e-9) & (coords <= hi + 1e-9), axis=1)
    elif kind == "nodes_near_point":
        p = np.asarray(sel["point"], float)
        dist = np.linalg.norm(coords - p, axis=1)
        if "count" in sel:
            mask = np.zeros(len(coords), dtype=bool)
            mask[np.argsort(dist)[:int(sel["count"])]] = True
        else:
            mask = dist <= float(sel.get("radius", 1.0))
    else:
        raise FeaError(f"Unknown selector type {kind!r}")
    if "exclude" in sel:
        mask &= ~select_nodes(coords, sel["exclude"])
    return mask


# --------------------------------------------------------------------------- solver

def isotropic_D(E, nu):
    np = _np()
    lam = E * nu / ((1 + nu) * (1 - 2 * nu))
    mu = E / (2 * (1 + nu))
    D = np.zeros((6, 6))
    D[:3, :3] = lam
    D[[0, 1, 2], [0, 1, 2]] = lam + 2 * mu
    D[[3, 4, 5], [3, 4, 5]] = mu
    return D


# gmsh Tet10 edge order: nodes 4..9 sit on edges (0,1) (1,2) (2,0) (3,0) (3,2) (3,1)
TET10_EDGES = ((0, 1), (1, 2), (2, 0), (3, 0), (3, 2), (3, 1))
TET_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


def _gauss(order):
    """Barycentric quadrature points (g,4) and weights (sum = 1/6, the reference volume)."""
    np = _np()
    if order == 1:
        return np.full((1, 4), 0.25), np.array([1.0 / 6.0])
    a, b = 0.5854101966249685, 0.1381966011250105
    pts = np.array([[a, b, b, b], [b, a, b, b], [b, b, a, b], [b, b, b, a]])
    return pts, np.full(4, 1.0 / 24.0)


def _shape_grad(L, n_nodes):
    """dN/d(xi, eta, zeta) at barycentric point L (4,) -> (n_nodes, 3)."""
    np = _np()
    dL = np.array([[-1.0, -1.0, -1.0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])  # dL_a / d(xi,eta,zeta)
    if n_nodes == 4:
        return dL.copy()
    dN = np.zeros((10, 3))
    for a in range(4):
        dN[a] = (4.0 * L[a] - 1.0) * dL[a]
    for k, (i, j) in enumerate(TET10_EDGES):
        dN[4 + k] = 4.0 * (L[i] * dL[j] + L[j] * dL[i])
    return dN


def element_B(coords, tets):
    """Isoparametric strain-displacement operators for Tet4 or Tet10 (vectorised).

    Returns (gauss list of (B (m,6,3n), wdet (m,)), element volumes (m,), keep mask). Elements with
    non-positive Jacobian at any point are dropped (reported as count by the caller).
    """
    np = _np()
    n = tets.shape[1]
    order = 2 if n == 10 else 1
    X = coords[tets]  # (m,n,3)
    pts, wts = _gauss(order)
    gauss, dets = [], []
    for L, w in zip(pts, wts):
        dN = _shape_grad(L, n)                       # (n,3)
        J = np.einsum("mai,aj->mij", X, dN)          # J[m,i,j] = dx_i / dxi_j
        det = np.linalg.det(J)
        dets.append(det)
        gauss.append((dN, J, w))
    dets = np.array(dets)                            # (g,m)
    sign = np.sign(np.median(dets))
    keep = np.all(dets * sign > 1e-12, axis=0)
    out = []
    for (dN, J, w), det in zip(gauss, dets):
        Jinv = np.linalg.inv(J[keep])                # dxi_j / dx_i
        G = np.einsum("aj,mji->mia", dN, Jinv)       # (m,3,n): dN_a/dx_i
        m = G.shape[0]
        B = np.zeros((m, 6, 3 * n))
        B[:, 0, 0::3] = G[:, 0]
        B[:, 1, 1::3] = G[:, 1]
        B[:, 2, 2::3] = G[:, 2]
        B[:, 3, 0::3], B[:, 3, 1::3] = G[:, 1], G[:, 0]
        B[:, 4, 1::3], B[:, 4, 2::3] = G[:, 2], G[:, 1]
        B[:, 5, 0::3], B[:, 5, 2::3] = G[:, 2], G[:, 0]
        out.append((B, w * np.abs(det[keep])))
    vol = sum(wd for _, wd in out)
    return out, vol, keep


def boundary_node_areas(coords, tets):
    """Consistent nodal weights of a uniform unit traction on the boundary.

    Tet4: one third of each adjacent boundary triangle per corner node. Tet10 (6-node faces): the
    exact consistent load puts zero on corners and one third of the face area on each mid-side node.
    """
    np = _np()
    corner = tets[:, :4]
    faces = np.concatenate([corner[:, list(f)] for f in TET_FACES])
    elem = np.tile(np.arange(len(tets)), 4)
    which = np.repeat(np.arange(4), len(tets))
    key = np.sort(faces, axis=1)
    _, inverse, counts = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    on_boundary = counts[inverse.ravel()] == 1
    faces, elem, which = faces[on_boundary], elem[on_boundary], which[on_boundary]
    p = coords[faces]
    area = 0.5 * np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
    out = np.zeros(len(coords))
    if tets.shape[1] == 4:
        for k in range(3):
            np.add.at(out, faces[:, k], area / 3.0)
        return out
    edge_slot = {frozenset(e): 4 + k for k, e in enumerate(TET10_EDGES)}
    for f_id, face in enumerate(TET_FACES):
        sel = which == f_id
        for i, j in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
            mid = tets[elem[sel], edge_slot[frozenset((i, j))]]
            np.add.at(out, mid, area[sel] / 3.0)
    return out


def weighted_percentile(values, weights, q):
    np = _np()
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cdf = np.cumsum(w) / w.sum()
    return float(v[min(np.searchsorted(cdf, q / 100.0), len(v) - 1)])


class Model:
    """Assembled stiffness for one mesh + material; solves any number of load cases with one LU."""

    def __init__(self, coords, tets, material):
        np = _np()
        from scipy.sparse import coo_matrix

        self.coords = coords
        gauss, self.vol, keep = element_B(coords, tets)
        self.dropped_elements = int((~keep).sum())
        self.tets = tets[keep]
        self.material = material
        self.D = isotropic_D(material["E_mpa"], material["nu"])
        nd = 3 * self.tets.shape[1]
        self.dofs = (3 * self.tets[:, :, None] + np.arange(3)).reshape(len(self.tets), nd)
        n = 3 * len(coords)
        Ke = np.zeros((len(self.tets), nd, nd))
        self.Bbar = np.zeros((len(self.tets), 6, nd))  # volume-averaged B for element stress output
        for B, wdet in gauss:
            Ke += wdet[:, None, None] * np.einsum("mji,jk,mkl->mil", B, self.D, B)
            self.Bbar += wdet[:, None, None] * B
        self.Bbar /= self.vol[:, None, None]
        rows = np.repeat(self.dofs, nd, axis=1).ravel()
        cols = np.tile(self.dofs, (1, nd)).ravel()
        self.K = coo_matrix((Ke.ravel(), (rows, cols)), shape=(n, n)).tocsr()
        del Ke
        self.n = n
        self.node_area = boundary_node_areas(coords, self.tets)
        self.lu = None
        self.fixed = None

    def constrain(self, fixed_dofs, solver="auto"):
        """Factorise once for all load cases: sparse LU, or AMG-preconditioned CG for large models."""
        np = _np()
        from scipy.sparse.linalg import splu

        free = np.ones(self.n, dtype=bool)
        free[fixed_dofs] = False
        self.fixed = np.where(~free)[0]
        self.free = np.where(free)[0]
        Kff = self.K[self.free][:, self.free]
        if solver == "auto":
            solver = "lu"
            if len(self.free) > LU_MAX_DOFS:
                try:
                    import pyamg  # noqa: F401
                    solver = "amg-cg"
                except ImportError:
                    pass
        self.solver = solver
        if solver == "amg-cg":
            import pyamg

            self.Kff = Kff.tocsr()
            ml = pyamg.smoothed_aggregation_solver(self.Kff, B=self._rigid_modes(), symmetry="symmetric", max_coarse=500)
            self.precond = ml.aspreconditioner()
            return
        try:
            if self.tets.shape[1] == 10:
                # K is SPD: diagonal pivots keep the symmetric minimum-degree ordering. Measured on a Tet10
                # plate (112k dofs): 15 s vs 34 s with COLAMD; for Tet4 COLAMD is faster.
                self.lu = splu(Kff.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                               options={"SymmetricMode": True})
            else:
                self.lu = splu(Kff.tocsc(), permc_spec="COLAMD")
        except RuntimeError as exc:
            raise FeaError(f"Stiffness matrix is singular ({exc}); supports do not prevent rigid-body motion") from exc
        diag = np.abs(self.lu.U.diagonal())
        if diag.min() < 1e-9 * diag.max():
            raise FeaError("Supports leave a rigid-body mode free (near-singular stiffness); fix more directions")

    def _rigid_modes(self):
        np = _np()
        free = self.free
        X = self.coords[free // 3] - self.coords.mean(0)
        d = free % 3
        B = np.zeros((len(free), 6))
        B[np.arange(len(free)), d] = 1.0
        x, y, z = X[:, 0], X[:, 1], X[:, 2]
        B[d == 0, 3], B[d == 1, 3] = -y[d == 0], x[d == 1]
        B[d == 1, 4], B[d == 2, 4] = -z[d == 1], y[d == 2]
        B[d == 2, 5], B[d == 0, 5] = -x[d == 2], z[d == 0]
        return B

    def solve(self, f):
        np = _np()
        u = np.zeros(self.n)
        if self.solver == "amg-cg":
            from scipy.sparse.linalg import cg

            sol, info = cg(self.Kff, f[self.free], M=self.precond, rtol=1e-11, maxiter=5000)
            if info != 0:
                raise FeaError(f"Iterative solver did not converge (info={info}); supports may allow rigid-body motion")
            u[self.free] = sol
        else:
            u[self.free] = self.lu.solve(f[self.free])
        return u

    def stresses(self, u):
        np = _np()
        return np.einsum("jk,mkl,ml->mj", self.D, self.Bbar, u[self.dofs])


def nodal_forces(model, mask, force=None, moment_nmm=None, about=None, distribution="area"):
    """Distribute a total force and/or moment over the selected nodes."""
    np = _np()
    idx = np.where(mask)[0]
    f = np.zeros(model.n)
    w = model.node_area[idx] if distribution == "area" else np.ones(len(idx))
    if w.sum() <= 0:  # interior nodes only
        w = np.ones(len(idx))
    w = w / w.sum()
    if force is not None:
        for j in range(3):
            f[3 * idx + j] += w * float(force[j])
    if moment_nmm is not None and np.any(np.asarray(moment_nmm) != 0):
        p = model.coords[idx]
        c = np.asarray(about, float) if about is not None else (w[:, None] * p).sum(0)
        r = p - c
        inertia = (w[:, None, None] * ((r ** 2).sum(1)[:, None, None] * np.eye(3) - r[:, :, None] * r[:, None, :])).sum(0)
        omega = np.linalg.lstsq(inertia, np.asarray(moment_nmm, float), rcond=None)[0]
        fm = w[:, None] * np.cross(omega, r)
        for j in range(3):
            f[3 * idx + j] += fm[:, j]
    return f


def _fix_dofs(model, supports):
    np = _np()
    fixed, report = [], []
    for k, sup in enumerate(supports):
        name = sup.get("name", f"support-{k + 1}")
        mask = select_nodes(model.coords, sup["selector"])
        count = int(mask.sum())
        if count == 0:
            raise FeaError(f"Support {name!r} selects no nodes; check its selector against the part geometry")
        dirs = sup.get("fix", "xyz")
        if not dirs or any(ch not in "xyz" for ch in dirs):
            raise FeaError(f"Support {name!r}: fix must use x/y/z, got {dirs!r}")
        nodes = np.where(mask)[0]
        for ch in dirs:
            fixed.append(3 * nodes + AXES[ch])
        report.append({"name": name, "nodes": count, "fix": dirs})
    return np.unique(np.concatenate(fixed)), report


def run_analysis(coords, tets, spec, material, mesh_info=None, keep_fields=False, solver="auto"):
    """Solve every load case of ``spec`` on one mesh. Returns a JSON-ready dict."""
    np = _np()
    t0 = time.perf_counter()
    model = Model(coords, tets, material)
    supports = spec.get("supports") or []
    if not supports:
        raise FeaError("Load file defines no supports")
    fixed, support_report = _fix_dofs(model, supports)
    model.constrain(fixed, solver)
    layer_ax = AXES[spec.get("layer_axis", "z")]
    criteria = spec.get("criteria", {})
    min_sf = float(criteria.get("min_safety_factor", 2.0))
    eq_limit = float(criteria.get("max_equilibrium_error", 1e-6))
    cases = []
    for k, case in enumerate(spec.get("load_cases") or []):
        name = case.get("name", f"LC{k + 1}")
        f = np.zeros(model.n)
        load_mask = np.zeros(len(coords), dtype=bool)
        load_report = []
        for j, load in enumerate(case.get("loads") or []):
            mask = select_nodes(coords, load["selector"])
            if not mask.any():
                raise FeaError(f"Load case {name!r}, load {j + 1}: selector matches no nodes")
            if "force_n" not in load and "moment_nm" not in load:
                raise FeaError(f"Load case {name!r}, load {j + 1}: give force_n and/or moment_nm")
            moment = None if "moment_nm" not in load else np.asarray(load["moment_nm"], float) * 1000.0
            f += nodal_forces(model, mask, load.get("force_n"), moment, load.get("about"),
                              load.get("distribution", "area"))
            load_mask |= mask
            load_report.append({"nodes": int(mask.sum()), "force_n": load.get("force_n"),
                                "moment_nm": load.get("moment_nm")})
        if not load_mask.any():
            raise FeaError(f"Load case {name!r} has no loads")
        if np.any(f[model.fixed] != 0):
            f_lost = float(np.abs(f[model.fixed]).sum())
        else:
            f_lost = 0.0
        u = model.solve(f)
        U = u.reshape(-1, 3)
        s = model.stresses(u)
        vm = np.sqrt(0.5 * ((s[:, 0] - s[:, 1]) ** 2 + (s[:, 1] - s[:, 2]) ** 2 + (s[:, 2] - s[:, 0]) ** 2)
                     + 3.0 * (s[:, 3:] ** 2).sum(1))
        s_layer = np.clip(s[:, layer_ax], 0.0, None)
        applied = f.reshape(-1, 3).sum(0)
        free_applied = f.copy()
        free_applied[model.fixed] = 0.0
        reaction = (model.K @ u - free_applied)
        residual_free = np.abs(reaction[model.free]).max() if len(model.free) else 0.0
        R = reaction.reshape(-1, 3).sum(0)
        scale = max(np.abs(free_applied).sum(), 1e-12)
        equilibrium = float(np.linalg.norm(R + free_applied.reshape(-1, 3).sum(0)) / scale)
        vm995 = weighted_percentile(vm, model.vol, 99.5)
        sl995 = weighted_percentile(s_layer, model.vol, 99.5)
        sf_vm = material["strength_mpa"] / max(vm995, 1e-12)
        sf_layer = material["layer_strength_mpa"] / max(sl995, 1e-12)
        sf = min(sf_vm, sf_layer)
        u_load = np.linalg.norm(U[load_mask], axis=1)
        max_disp = case.get("max_displacement_mm", criteria.get("max_displacement_mm"))
        checks = {
            "safety_factor": sf >= min_sf,
            "equilibrium": equilibrium <= eq_limit,
            "displacement": True if max_disp is None else float(u_load.max()) <= float(max_disp),
        }
        result = {
            "name": name,
            "loads": load_report,
            "applied_force_n": [round(float(x), 6) for x in applied],
            "load_on_fixed_dofs_n": round(f_lost, 6),
            "max_displacement_load_nodes_mm": round(float(u_load.max()), 5),
            "mean_displacement_load_nodes_mm": round(float(u_load.mean()), 5),
            "max_displacement_mm": round(float(np.linalg.norm(U, axis=1).max()), 5),
            "von_mises_p99_5_mpa": round(vm995, 4),
            "von_mises_max_mpa": round(float(vm.max()), 4),
            "layer_tension_p99_5_mpa": round(sl995, 4),
            "layer_tension_max_mpa": round(float(s_layer.max()), 4),
            "safety_factor_von_mises": round(sf_vm, 3),
            "safety_factor_layer": round(sf_layer, 3),
            "safety_factor": round(sf, 3),
            "governing": "layer adhesion" if sf_layer < sf_vm else "material strength",
            "reaction_force_n": [round(float(x), 6) for x in R],
            "equilibrium_rel_error": float(f"{equilibrium:.3e}"),
            "max_free_dof_residual_n": float(f"{residual_free:.3e}"),
            "limits": {"min_safety_factor": min_sf, "max_displacement_mm": max_disp, "max_equilibrium_error": eq_limit},
            "checks": checks,
            "pass": all(checks.values()),
        }
        if keep_fields:
            result["_fields"] = {"u": U, "von_mises": vm, "layer_tension": s_layer, "stress": s}
        cases.append(result)
    if not cases:
        raise FeaError("Load file defines no load_cases")
    volume = float(model.vol.sum())
    density = material.get("density_g_cm3")
    return {
        "mesh": {**(mesh_info or {}), "nodes": int(len(coords)), "tetrahedra": int(len(model.tets)),
                 "dropped_degenerate_elements": model.dropped_elements, "volume_mm3": round(volume, 3)},
        "mass_g": None if not density else round(volume / 1000.0 * density, 2),
        "material": {k: material.get(k) for k in ("name", "E_mpa", "nu", "strength_mpa", "layer_strength_factor",
                                                  "layer_strength_mpa", "density_g_cm3", "glass_transition_c",
                                                  "source")},
        "layer_axis": spec.get("layer_axis", "z"),
        "supports": support_report,
        "load_cases": cases,
        "solver": model.solver,
        "solve_seconds": round(time.perf_counter() - t0, 2),
        "pass": all(c["pass"] for c in cases),
    }


ASSUMPTIONS = [
    "Linear-elastic, small-strain, isotropic tetrahedra (quadratic Tet10 by default; linear Tet4 is stiff in "
    "bending and only for quick trends); printed parts are modelled with in-plane stiffness.",
    "Anisotropy of FDM parts is covered only by checking tension across layers (layer_axis) against "
    "strength_mpa x layer_strength_factor.",
    "Stresses are reported as volume-weighted 99.5th percentiles to suppress singular peaks at point-like "
    "supports and re-entrant corners; max values are listed for reference.",
    "Supports are rigid; clamped regions are stiffer than real screw joints or lids, so deflections are a lower bound.",
    "Forces are spread over selected nodes by tributary surface area (or uniformly when requested).",
    "No contact, preload, creep, fatigue, buckling or temperature effects.",
]


def load_spec(path):
    text = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:
            raise FeaError("YAML load files need PyYAML (uv pip install pyyaml); JSON works without it") from exc
        return yaml.safe_load(text)
    return json.loads(text)


def analyse(model_path, spec, material, mesh_size=None, convergence=False, timeout_s=300.0, refine=0.65, order=None):
    h = float(mesh_size or spec.get("mesh_size_mm") or 3.0)
    order = int(order or spec.get("element_order", 2))
    coords, tets, info = mesh_model(model_path, h, timeout_s, order)
    report = run_analysis(coords, tets, spec, material, info)
    report["model"] = str(model_path)
    if convergence:
        coords2, tets2, info2 = mesh_model(model_path, h * refine, timeout_s, order)
        fine = run_analysis(coords2, tets2, spec, material, info2)
        rows = []
        for a, b in zip(report["load_cases"], fine["load_cases"]):
            da, db = a["max_displacement_load_nodes_mm"], b["max_displacement_load_nodes_mm"]
            rows.append({
                "name": a["name"],
                "displacement_change_pct": round(abs(db - da) / max(abs(db), 1e-12) * 100.0, 3),
                "von_mises_p99_5_change_pct": round(abs(b["von_mises_p99_5_mpa"] - a["von_mises_p99_5_mpa"])
                                                    / max(b["von_mises_p99_5_mpa"], 1e-12) * 100.0, 3),
            })
        report["convergence"] = {"coarse_mesh": report["mesh"], "fine_mesh": fine["mesh"], "load_cases": rows,
                                 "fine_results": fine["load_cases"]}
        report["load_cases"] = fine["load_cases"]
        report["mesh"] = fine["mesh"]
        report["pass"] = fine["pass"]
    return report


def compare(models, spec, material, mesh_size=None, timeout_s=300.0, order=None):
    rows, reports = [], {}
    for path in models:
        rep = analyse(path, spec, material, mesh_size, timeout_s=timeout_s, order=order)
        reports[str(path)] = rep
        row = {"model": Path(path).name, "mass_g": rep["mass_g"], "volume_mm3": rep["mesh"]["volume_mm3"],
               "tetrahedra": rep["mesh"]["tetrahedra"], "pass": rep["pass"]}
        for case in rep["load_cases"]:
            row[f"{case['name']}: u_max_mm"] = case["max_displacement_load_nodes_mm"]
            row[f"{case['name']}: SF"] = case["safety_factor"]
        rows.append(row)
    base = rows[0]
    for row in rows:
        if base["mass_g"]:
            row["mass_vs_first_pct"] = round((row["mass_g"] / base["mass_g"] - 1.0) * 100.0, 2)
    return {"table": rows, "reports": reports, "pass": all(r["pass"] for r in rows)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", type=Path, help="STEP or STL solid (mm)")
    parser.add_argument("--loads", type=Path, help="JSON/YAML load file with supports and load_cases")
    parser.add_argument("--material", help="Preset from assets/materials.json (overrides the load file)")
    parser.add_argument("--profile", type=Path,
                        help="Project dir: material from interfaces.json fabrication.fdm when not given elsewhere")
    parser.add_argument("--modulus-mpa", type=float, help="Override Young's modulus")
    parser.add_argument("--poisson", type=float, help="Override Poisson ratio")
    parser.add_argument("--strength-mpa", type=float, help="Override strength used for the safety factor")
    parser.add_argument("--min-sf", type=float, help="Override criteria.min_safety_factor")
    parser.add_argument("--mesh-size-mm", type=float, help="Target element size (default: load file or 3.0)")
    parser.add_argument("--convergence", action="store_true", help="Also solve a refined mesh (0.65x) and report change")
    parser.add_argument("--compare", nargs="+", type=Path, metavar="MODEL", help="Variant table over several models")
    parser.add_argument("--mesh-timeout-s", type=float, default=300.0, help="Abort meshing after this many seconds")
    parser.add_argument("--output", type=Path, help="Also write the JSON report here")
    parser.add_argument("--list-materials", action="store_true")
    parser.add_argument("--order", type=int, choices=(1, 2), default=None,
                        help="Element order: 2 = quadratic Tet10 (default, accurate in bending), 1 = linear Tet4 (fast)")
    parser.add_argument("--_mesh-worker", nargs=4, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args._mesh_worker:
        src, h, out, order = args._mesh_worker
        try:
            _mesh_with_api(src, float(h), out, int(order))
        except Exception as exc:  # noqa: BLE001 - reported to the parent process
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        return 0
    try:
        if args.list_materials:
            print(json.dumps(load_materials(), indent=2))
            return 0
        if not args.loads:
            parser.error("--loads is required")
        spec = load_spec(args.loads)
        if args.min_sf is not None:
            spec.setdefault("criteria", {})["min_safety_factor"] = args.min_sf
        profile_material = None
        if args.profile:
            iface = args.profile / "interfaces.json" if args.profile.is_dir() else args.profile
            fdm = json.loads(iface.read_text(encoding="utf-8")).get("fabrication", {}).get("fdm", {})
            profile_material = fdm.get("material")
        material = resolve_material(args.material or spec.get("material") or profile_material, {
            "E_mpa": args.modulus_mpa, "nu": args.poisson, "strength_mpa": args.strength_mpa})
        if args.compare:
            report = compare([args.model, *args.compare] if args.model else args.compare, spec, material,
                             args.mesh_size_mm, args.mesh_timeout_s, args.order)
        elif args.model:
            report = analyse(args.model, spec, material, args.mesh_size_mm, args.convergence, args.mesh_timeout_s,
                             order=args.order)
        else:
            parser.error("give a model or --compare MODELS")
        report["assumptions"] = ASSUMPTIONS
        text = json.dumps(report, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0 if report["pass"] else 2
    except (FeaError, OSError, ValueError, KeyError) as exc:
        print(f"fea: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

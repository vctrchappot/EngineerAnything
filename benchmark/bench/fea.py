"""Independent linear-elastic FEM (quadratic tetrahedra) for graders: gmsh meshing + numpy/scipy assembly.

Deliberately separate from EngineerAnything's own fea.py so the grader does not share the skill's assumptions.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

# gmsh tet10 edge nodes 4..9 sit on corner pairs:
EDGES = [(0, 1), (1, 2), (0, 2), (0, 3), (2, 3), (1, 3)]
_GAUSS4_A, _GAUSS4_B = 0.5854101966249685, 0.1381966011250105
GAUSS4 = [(np.array([_GAUSS4_B, _GAUSS4_B, _GAUSS4_B, _GAUSS4_B]) + np.eye(4)[i] * (_GAUSS4_A - _GAUSS4_B), 1 / 24)
          for i in range(4)]


def mesh_step(path: str, size: float):
    import gmsh

    gmsh.initialize(["", "-nt", "1"])
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("part")
        gmsh.model.occ.importShapes(str(path))
        gmsh.model.occ.synchronize()
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeMin", size / 4)
        gmsh.option.setNumber("Mesh.ElementOrder", 2)
        gmsh.option.setNumber("Mesh.SecondOrderLinear", 1)  # straight-sided: midside nodes at edge midpoints
        gmsh.model.mesh.generate(3)
        tags, coords, _ = gmsh.model.mesh.getNodes()
        etypes, _, enodes = gmsh.model.mesh.getElements(3)
        conn = None
        for et, en in zip(etypes, enodes):
            if et == 11:
                conn = np.asarray(en, dtype=np.int64).reshape(-1, 10)
        if conn is None:
            raise RuntimeError("no tet10 elements")
    finally:
        gmsh.finalize()
    index = np.zeros(int(tags.max()) + 1, dtype=np.int64)
    index[np.asarray(tags, dtype=np.int64)] = np.arange(len(tags))
    return np.asarray(coords).reshape(-1, 3), index[conn]


def _dN_dL(L):
    """Derivatives of the 10 quadratic shape functions w.r.t. the 4 volume coordinates."""
    d = np.zeros((10, 4))
    for i in range(4):
        d[i, i] = 4 * L[i] - 1
    for k, (i, j) in enumerate(EDGES):
        d[4 + k, i] = 4 * L[j]
        d[4 + k, j] = 4 * L[i]
    return d


def _gradients(X, L):
    """dN/dx for all elements at volume coordinates L -> (E,10,3), detJ (E,)."""
    dL = _dN_dL(L)
    dxi = dL[:, 1:] - dL[:, [0]]  # xi_k = L_{k+1}
    J = np.einsum("enk,nj->ekj", X, dxi)
    det = np.linalg.det(J)
    invJ = np.linalg.inv(J)
    return np.einsum("nj,ejk->enk", dxi, invJ), det


def _B(G):
    E = G.shape[0]
    B = np.zeros((E, 6, 30))
    B[:, 0, 0::3] = G[:, :, 0]
    B[:, 1, 1::3] = G[:, :, 1]
    B[:, 2, 2::3] = G[:, :, 2]
    B[:, 3, 0::3] = G[:, :, 1]
    B[:, 3, 1::3] = G[:, :, 0]
    B[:, 4, 1::3] = G[:, :, 2]
    B[:, 4, 2::3] = G[:, :, 1]
    B[:, 5, 0::3] = G[:, :, 2]
    B[:, 5, 2::3] = G[:, :, 0]
    return B


def _D(E, nu):
    lam = E * nu / ((1 + nu) * (1 - 2 * nu))
    mu = E / (2 * (1 + nu))
    D = np.zeros((6, 6))
    D[:3, :3] = lam
    D[np.arange(3), np.arange(3)] += 2 * mu
    D[3:, 3:] = np.eye(3) * mu
    return D


def boundary_faces(conn):
    """Boundary triangles as (corner a, b, c, midside ab, bc, ca) node indices."""
    local = [(0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)]
    edge_slot = {frozenset(e): 4 + k for k, e in enumerate(EDGES)}
    faces = {}
    for f in local:
        tri = conn[:, f]
        mids = np.stack([conn[:, edge_slot[frozenset((f[0], f[1]))]], conn[:, edge_slot[frozenset((f[1], f[2]))]],
                         conn[:, edge_slot[frozenset((f[0], f[2]))]]], axis=1)
        for t, m in zip(tri, mids):
            key = tuple(sorted(t))
            faces[key] = None if key in faces else np.concatenate([t, m])
    return np.array([v for v in faces.values() if v is not None])


def solve(nodes, conn, E, nu, fixed_mask, load_faces, total_force):
    """Linear static solve. load_faces: boundary tri6 faces carrying a uniform traction summing to total_force (3,)."""
    n = len(nodes)
    X = nodes[conn]
    D = _D(E, nu)
    Ke = np.zeros((len(conn), 30, 30))
    for L, w in GAUSS4:
        G, det = _gradients(X, L)
        if np.any(det <= 0):
            det = np.abs(det)
        B = _B(G)
        Ke += np.einsum("eki,kl,elj->eij", B, D, B) * (det * w)[:, None, None]
    dofs = (conn[:, :, None] * 3 + np.arange(3)).reshape(len(conn), 30)
    rows = np.repeat(dofs, 30, axis=1).ravel()
    cols = np.tile(dofs, (1, 30)).ravel()
    K = sp.csr_matrix((Ke.ravel(), (rows, cols)), shape=(3 * n, 3 * n))
    del Ke

    f = np.zeros(3 * n)
    p0, p1, p2 = (nodes[load_faces[:, i]] for i in range(3))
    areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    traction = np.asarray(total_force) / areas.sum()
    for k in range(3, 6):  # consistent loads of a uniform traction on a quadratic triangle: midside nodes A/3 each
        for d in range(3):
            np.add.at(f, load_faces[:, k] * 3 + d, areas / 3 * traction[d])

    fixed = np.zeros(3 * n, dtype=bool)
    fixed[np.repeat(np.where(fixed_mask)[0] * 3, 3) + np.tile(np.arange(3), fixed_mask.sum())] = True
    free = ~fixed
    u = np.zeros(3 * n)
    u[free] = spla.spsolve(K[free][:, free].tocsc(), f[free])
    U = u.reshape(-1, 3)

    ue = U[conn].reshape(len(conn), 30)
    stress = []  # (E, 4, 6): stress at the 4 Gauss points, closer to the surface than the centroid
    for L, _ in GAUSS4:
        G, _ = _gradients(X, L)
        stress.append(np.einsum("eij,ej->ei", _B(G), ue) @ D.T)
    _, det = _gradients(X, np.full(4, 0.25))
    return U, np.stack(stress, axis=1), np.abs(det) / 6


def von_mises(s):
    sx, sy, sz, txy, tyz, txz = np.moveaxis(s, -1, 0)
    return np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (txy ** 2 + tyz ** 2 + txz ** 2))


def normal_stress(s, n):
    n = np.asarray(n, dtype=float)
    n = n / np.linalg.norm(n)
    sx, sy, sz, txy, tyz, txz = np.moveaxis(s, -1, 0)
    return (sx * n[0] ** 2 + sy * n[1] ** 2 + sz * n[2] ** 2 + 2 * txy * n[0] * n[1] + 2 * tyz * n[1] * n[2]
            + 2 * txz * n[0] * n[2])

#!/usr/bin/env python3
"""Real 3D Finite Element Analysis (Gmsh 3D STEP meshing + SciPy linear-elasticity FEM solver)."""
import argparse
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve


def parse_msh2(msh_path):
    """Parse Gmsh MSH v2.2 ASCII file -> (nodes (N,3) float64, tets (M,4) int64 zero-indexed)."""
    lines = Path(msh_path).read_text(encoding="utf-8").splitlines()
    nodes = {}
    tets = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line == "$Nodes":
            n = int(lines[i + 1].strip())
            for k in range(i + 2, i + 2 + n):
                parts = lines[k].split()
                nodes[int(parts[0])] = (float(parts[1]), float(parts[2]), float(parts[3]))
            i += n + 3
        elif line == "$Elements":
            m = int(lines[i + 1].strip())
            for k in range(i + 2, i + 2 + m):
                parts = lines[k].split()
                etype = int(parts[1])
                if etype == 4:  # 4-node tetrahedron
                    ntags = int(parts[2])
                    nids = [int(x) for x in parts[3 + ntags:7 + ntags]]
                    tets.append(nids)
            i += m + 3
        else:
            i += 1
    if not nodes or not tets:
        raise ValueError("Gmsh mesh contains no 3D tetrahedral elements")
    sorted_ids = sorted(nodes)
    id_to_idx = {nid: idx for idx, nid in enumerate(sorted_ids)}
    coords = np.array([nodes[nid] for nid in sorted_ids], dtype=np.float64)
    tet_arr = np.array([[id_to_idx[nid] for nid in t] for t in tets], dtype=np.int64)
    return coords, tet_arr


def isotropic_D(E_mpa, nu):
    """6x6 3D isotropic linear elasticity constitutive matrix (MPa = N/mm^2)."""
    lam = E_mpa * nu / ((1.0 + nu) * (1.0 - 2.0 * nu))
    mu = E_mpa / (2.0 * (1.0 + nu))
    D = np.zeros((6, 6), dtype=np.float64)
    D[:3, :3] = lam
    D[0, 0] = D[1, 1] = D[2, 2] = lam + 2.0 * mu
    D[3, 3] = D[4, 4] = D[5, 5] = mu
    return D


def solve_3d_cantilever_tet(coords, tets, E_mpa, nu, load_n, clamp_tol=0.5, load_tol=0.5):
    """Assemble and solve 3D C3D4 linear elasticity on a STEP tet mesh (units: mm, N, MPa).

    Clamps X <= X_min + clamp_tol (all UX=UY=UZ=0) and applies total load_n in -Z on X >= X_max - load_tol.
    """
    n_nodes = len(coords)
    n_dof = 3 * n_nodes
    D = isotropic_D(E_mpa, nu)

    rows = []
    cols = []
    vals = []
    elem_B = []
    elem_vol = []

    for tet in tets:
        p = coords[tet]  # (4, 3)
        M = np.ones((4, 4), dtype=np.float64)
        M[:, 1:] = p
        det = np.linalg.det(M)
        vol = abs(det) / 6.0
        if vol < 1e-12:
            continue
        invM = np.linalg.inv(M)
        # Gradients of linear shape functions: rows 1,2,3 of invM
        dNdx = invM[1, :]
        dNdy = invM[2, :]
        dNdz = invM[3, :]

        B = np.zeros((6, 12), dtype=np.float64)
        for a in range(4):
            c = 3 * a
            B[0, c] = dNdx[a]
            B[1, c + 1] = dNdy[a]
            B[2, c + 2] = dNdz[a]
            B[3, c] = dNdy[a]
            B[3, c + 1] = dNdx[a]
            B[4, c + 1] = dNdz[a]
            B[4, c + 2] = dNdy[a]
            B[5, c] = dNdz[a]
            B[5, c + 2] = dNdx[a]

        Ke = vol * (B.T @ D @ B)
        dofs = np.array([3 * n + j for n in tet for j in range(3)], dtype=np.int64)
        rr, cc = np.meshgrid(dofs, dofs, indexing="ij")
        rows.append(rr.ravel())
        cols.append(cc.ravel())
        vals.append(Ke.ravel())
        elem_B.append((tet, B))
        elem_vol.append(vol)

    K = coo_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(n_dof, n_dof),
    ).tocsc()

    x_min, x_max = float(coords[:, 0].min()), float(coords[:, 0].max())
    fixed_nodes = np.where(coords[:, 0] <= x_min + clamp_tol)[0]
    load_nodes = np.where(coords[:, 0] >= x_max - load_tol)[0]
    if len(fixed_nodes) < 3 or len(load_nodes) < 1:
        raise ValueError(f"Insufficient BC nodes (fixed={len(fixed_nodes)}, load={len(load_nodes)})")

    f = np.zeros(n_dof, dtype=np.float64)
    f[3 * load_nodes + 2] = -load_n / len(load_nodes)

    fixed_dofs = np.array([3 * n + j for n in fixed_nodes for j in range(3)], dtype=np.int64)
    free_mask = np.ones(n_dof, dtype=bool)
    free_mask[fixed_dofs] = False
    free_dofs = np.where(free_mask)[0]

    u = np.zeros(n_dof, dtype=np.float64)
    u[free_dofs] = spsolve(K[free_dofs][:, free_dofs], f[free_dofs])

    # Reaction force equilibrium check along Z
    reactions = K @ u
    rz_sum = float(reactions[3 * fixed_nodes + 2].sum())
    equil_err = abs(rz_sum - load_n) / max(abs(load_n), 1e-9)

    # Elemental von-Mises stress (MPa)
    vm_stresses = []
    for tet, B in elem_B:
        ue = np.array([u[3 * n + j] for n in tet for j in range(3)], dtype=np.float64)
        s = D @ (B @ ue)  # [sx, sy, sz, txy, tyz, tzx]
        vm = math.sqrt(
            0.5 * ((s[0] - s[1]) ** 2 + (s[1] - s[2]) ** 2 + (s[2] - s[0]) ** 2)
            + 3.0 * (s[3] ** 2 + s[4] ** 2 + s[5] ** 2)
        )
        vm_stresses.append(vm)
    vm_arr = np.asarray(vm_stresses, dtype=np.float64)
    u_nodes = u.reshape(-1, 3)
    max_disp_mm = float(np.linalg.norm(u_nodes, axis=1).max())
    tip_z_disp_mm = float(-u_nodes[load_nodes, 2].mean())

    return {
        "nodes": int(n_nodes),
        "tetrahedra": int(len(elem_B)),
        "mesh_volume_mm3": round(float(sum(elem_vol)), 3),
        "max_displacement_mm": round(max_disp_mm, 5),
        "mean_tip_z_deflection_mm": round(tip_z_disp_mm, 5),
        "max_von_mises_mpa": round(float(vm_arr.max()), 3),
        "p99_von_mises_mpa": round(float(np.percentile(vm_arr, 99)), 3),
        "reaction_z_n": round(rz_sum, 4),
        "equilibrium_rel_error": round(equil_err, 8),
    }


def _gmsh_api_step(step_path, mesh_size_mm, out_msh):
    """Mesh through the gmsh Python API (pip ``gmsh``); returns the version string."""
    import gmsh

    gmsh.initialize(["gmsh", "-noenv"], readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.MeshSizeMax", mesh_size_mm)
        gmsh.option.setNumber("Mesh.MeshSizeMin", mesh_size_mm * 0.4)
        gmsh.option.setNumber("Mesh.MshFileVersion", 2.2)
        gmsh.model.occ.importShapes(str(step_path))
        gmsh.model.occ.synchronize()
        gmsh.model.mesh.generate(3)
        gmsh.write(str(out_msh))
        return f"{gmsh.__version__} (python API)"
    finally:
        gmsh.finalize()


def run_gmsh_step(step_path, mesh_size_mm, out_msh):
    """Tet-mesh a STEP file: gmsh Python API first, ``gmsh`` executable on PATH as fallback."""
    try:
        import gmsh  # noqa: F401
    except ImportError:
        gmsh_api = False
    else:
        gmsh_api = True
    if gmsh_api:
        return _gmsh_api_step(step_path, mesh_size_mm, out_msh)
    gmsh = shutil.which("gmsh")
    if not gmsh:
        raise RuntimeError(
            "gmsh not available: install the Python API (uv pip install gmsh==4.15.2, or "
            "`python engineer-anything/scripts/engineer.py setup --apply`) or put the gmsh executable on PATH")
    proc = subprocess.run(
        [gmsh, str(step_path), "-3", "-format", "msh2", "-clmax", str(mesh_size_mm),
         "-clmin", str(mesh_size_mm * 0.4), "-o", str(out_msh)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gmsh failed:
{proc.stderr}
{proc.stdout}")
    ver = subprocess.run([gmsh, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout.strip()
    return f"{ver} (CLI)"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step_file", type=Path, help="Input 3D STEP solid (mm)")
    parser.add_argument("--load-n", type=float, required=True, help="End load in Newtons (-Z)")
    parser.add_argument("--modulus-gpa", type=float, default=68.9, help="Young's modulus (GPa)")
    parser.add_argument("--poisson", type=float, default=0.33, help="Poisson's ratio")
    parser.add_argument("--yield-mpa", type=float, default=276.0, help="Yield strength (MPa)")
    parser.add_argument("--min-sf", type=float, default=2.0, help="Minimum required safety factor on p99 stress")
    parser.add_argument("--max-deflection-mm", type=float, help="Optional maximum deflection limit (mm)")
    parser.add_argument("--mesh-size-mm", type=float, default=6.0, help="Coarse mesh element size (mm)")
    parser.add_argument("--convergence", action="store_true", help="Also run refined mesh (0.65x element size) for convergence check")
    args = parser.parse_args()

    E_mpa = args.modulus_gpa * 1000.0
    with tempfile.TemporaryDirectory(prefix="fea-gmsh-") as tmp:
        tmp_path = Path(tmp)
        msh1 = tmp_path / "coarse.msh"
        gmsh_ver = run_gmsh_step(args.step_file, args.mesh_size_mm, msh1)
        coords1, tets1 = parse_msh2(msh1)
        coarse = solve_3d_cantilever_tet(coords1, tets1, E_mpa, args.poisson, args.load_n)

        active = coarse
        conv_info = None
        if args.convergence:
            msh2 = tmp_path / "fine.msh"
            run_gmsh_step(args.step_file, args.mesh_size_mm * 0.65, msh2)
            coords2, tets2 = parse_msh2(msh2)
            fine = solve_3d_cantilever_tet(coords2, tets2, E_mpa, args.poisson, args.load_n)
            disp_delta_pct = abs(fine["mean_tip_z_deflection_mm"] - coarse["mean_tip_z_deflection_mm"]) / max(fine["mean_tip_z_deflection_mm"], 1e-9) * 100.0
            conv_info = {
                "coarse": coarse,
                "fine": fine,
                "deflection_change_pct": round(disp_delta_pct, 3),
            }
            active = fine

    sf_p99 = args.yield_mpa / max(active["p99_von_mises_mpa"], 1e-9)
    sf_max = args.yield_mpa / max(active["max_von_mises_mpa"], 1e-9)
    sf_pass = sf_p99 >= args.min_sf
    defl_pass = True if args.max_deflection_mm is None else (active["max_displacement_mm"] <= args.max_deflection_mm)
    eq_pass = active["equilibrium_rel_error"] < 1e-4
    passed = sf_pass and defl_pass and eq_pass

    report = {
        "step_file": str(args.step_file),
        "gmsh_version": gmsh_ver,
        "material": {"modulus_gpa": args.modulus_gpa, "poisson": args.poisson, "yield_mpa": args.yield_mpa},
        "load_n": args.load_n,
        "result": active,
        "safety_factor_p99": round(sf_p99, 4),
        "safety_factor_peak": round(sf_max, 4),
        "convergence": conv_info,
        "equilibrium_pass": eq_pass,
        "safety_factor_pass": sf_pass,
        "deflection_pass": defl_pass,
        "pass": passed,
    }
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

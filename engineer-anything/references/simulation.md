# Technical Simulation & Verification

Apply whenever structural integrity, thermal dissipation, fluid flow, circuit transients, electromagnetics, kinematics, or closed-loop control stability must be predicted quantitatively.

## Verification & Validation (V&V) hierarchy

1. **Analytical sanity check (mandatory first step):** Compute closed-form bounds before trusting any solver output:
   - Structural bending/deflection/buckling -> `python3 scripts/checks.py structural spec.json`
   - Thermal junction/enclosure rise -> `python3 scripts/checks.py thermal spec.json`
   - Circuit DC/derating/trace ampacity -> `python3 scripts/checks.py circuit spec.json`
   - Closed-loop PID step response & stability -> `python3 scripts/checks.py control-sim spec.json`
2. **Numerical solver setup:** Pin solver version (`CalculiX`, `Gmsh`, `Elmer FEM`, `OpenFOAM`, `ngspice`, `openEMS`, `MuJoCo`, `SciPy`), document SI units, material datasheet references, boundary conditions, and contact/interface assumptions.
3. **Convergence & conservation verification:**
   - **Mesh/time-step convergence:** Run at least two resolutions (coarse vs. >= 2x refined) and verify the primary metric changes by `< 5%` (or document justified convergence tolerance).
   - **Equilibrium:** Verify sum of reaction forces equals applied loads (FEA), energy/heat balance closes (thermal/CFD), and no artificial constraint singularities dominate peak stress.
   - **Corner & sensitivity sweeps:** Evaluate worst-case tolerance, ambient temperature, load, and component variation corners — never a single best-case nominal point.
4. **Honest limitations:** Explicitly state unmodeled phenomena (3D-printed Z-layer anisotropy, cyclic fatigue, creep, PCB copper spreading, contact friction, turbulent transition, parasitic inductance) and define the physical bench test needed to validate the model.

## Minimum safety factor guidelines (verify against applicable standard)

| Domain | Typical design margin baseline | Notes |
| --- | --- | --- |
| Static ductile metal structure | `SF >= 2.0` on yield | Higher (`>= 3.0–5.0`) for shock, cyclic fatigue, or human-load safety |
| FDM / SLA polymer part | `SF >= 3.0` on anisotropic Z-strength | Printed polymers exhibit lower inter-layer strength and creep under sustained load |
| Electronics thermal ($T_j$) | `>= 20 °C` below $T_{j,max}$ | Evaluate at maximum expected ambient temperature (`40–60 °C` inside sealed enclosures) |
| Passive electrical derating | Resistors `<= 50%` rated power; caps `>= 2x` voltage | Ceramic MLCC DC-bias derating requires datasheet curve verification |
| Actuator / motor torque | `>= 1.5x–2.0x` worst-case dynamic + static load | Account for gearbox efficiency, friction, and battery voltage sag |

## Structural FEM with `scripts/fea.py`

Use `fea.py` for any linear-static check of a printed or machined part. Model supports and loads like the
real joint, not like the easiest boundary condition:

1. **Load file first.** Copy [`assets/fea/bracket-two-patterns.loads.json`](../assets/fea/bracket-two-patterns.loads.json),
   replace coordinates with measured ones (`mesh_features.py` for reference STLs, the CAD parameters otherwise).
   Selectors: `cylinder_wall` (bolt hole walls), `annulus` (clamp face under a head or nut), `face_x|y|z`,
   `box`, `nodes_near_point`; lists are unions, `exclude` subtracts.
2. **Supports = where force leaves the part.** Clamp the annulus under the screw head/nut, not the whole face;
   restrain only the directions the joint really holds (`"fix": "z"` for a resting contact plus one fully
   fixed point). Rigid supports make deflection a lower bound; say so.
3. **Load cases as a list** (shock, tilting `moment_nm`, pull-off). One LU factorisation solves all of them.
4. **Material preset** from [`assets/materials.json`](../assets/materials.json). Printed parts are checked twice:
   von Mises against `strength_mpa` and tension across layers (`layer_axis`) against
   `strength_mpa × layer_strength_factor`. The lower safety factor governs and is named in `governing`.
5. **Elements:** Tet10 (default) is accurate in bending with 2-3 elements through the thickness; Tet4
   (`--order 1`) under-predicts bending deflection by 10-20 % unless very fine; use it for quick trends only.
6. **Evidence:** keep `--output reports/fea-<variant>.json`; check `equilibrium_rel_error < 1e-6`; add
   `--convergence` for the final variant; compare variants with `--compare a.step b.step` (mass and per-case
   stiffness in one table).

```bash
$CAD_PY engineer-anything/scripts/fea.py frame.step --loads loads.json --material PETG --convergence --output reports/fea.json
$CAD_PY engineer-anything/scripts/fea.py --compare frame_v1.step frame_v2.step --loads loads.json
```

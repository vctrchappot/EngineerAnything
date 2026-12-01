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

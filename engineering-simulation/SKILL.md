---
name: engineering-simulation
description: Plan, execute, and verify technical simulations and feasibility analyses across structural FEA, modal/buckling, thermal networks, CFD, analog/SPICE circuits, electromagnetics, multibody kinematics, closed-loop control systems, and FEM comparison of printed-part variants.
compatibility: Local shell with Python 3.10+ and applicable numerical solvers (SciPy, CalculiX, Gmsh, Elmer FEM, OpenFOAM, ngspice, openEMS, MuJoCo, or OpenModelica).
metadata:
  version: "1.0.0"
---

# Engineering Simulation & Feasibility Analysis

Use analytical hand calculations and numerical solvers to predict behavior, uncover failure modes early, and quantify margins of safety. Never present an unverified colorful plot as engineering truth.

## Workflow

1. **Define the engineering question and acceptance criteria.** State the exact physical quantity being evaluated (peak von Mises stress, tip deflection, steady-state junction temperature, cutoff frequency, overshoot/settling time, aerodynamic drag), operating/worst-case load cases, and required safety factor or margin.
2. **Establish an analytical baseline first.** Before trusting any finite-element, CFD, or transient solver, compute a closed-form sanity bound (e.g., Euler-Bernoulli beam formula via `checks.py structural`, lumped thermal resistance network via `checks.py thermal`, DC/Thevenin circuit check via `checks.py circuit`, or linearized step response via `checks.py control-sim`). Flag any discrepancy `> 20%` between numerical output and analytical expectation until physically explained.
3. **Document geometry, material models, and boundary conditions.** Record exact material constants (Young's modulus, yield strength, Poisson's ratio, thermal conductivity, emissivity, fluid viscosity) with primary sources, unit consistency (`SI` recommended), constraints, contacts, and load application regions. Avoid artificial point-load stress singularities.
4. **Verify numerical integrity.**
   - **Mesh/step convergence:** Refine mesh density or time step at least once (`>= 2x`) and confirm the primary engineering metric converges within acceptable tolerance.
   - **Conservation & energy checks:** Check force/reaction equilibrium (FEA), heat-flux balance (thermal), mass/momentum residuals (CFD), and energy/stability bounds (dynamics/control).
   - **Sensitivity / corner sweeps:** Sweep worst-case material, tolerance, ambient temperature, and load corners rather than a single optimistic nominal point.
5. **Report margins honestly.** Distinguish verified solver runs from analytical estimates and unmodeled physics (fatigue, creep, anisotropy of FDM prints, PCB copper spreading, contact friction). Record solver version, input deck, convergence evidence, and safety margins in `reports/`.

Structural FEM of parts and variants: `engineer-anything/scripts/fea.py` (STEP/STL, load cases from JSON, material presets, layer-tension check for FDM, `--compare A.step B.step`, `--convergence`); see `engineer-anything/references/simulation.md`.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).

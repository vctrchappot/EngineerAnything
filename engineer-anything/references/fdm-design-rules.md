# FDM design rules and the evidence chain

Rules for parts that are printed in FDM and loaded mechanically. Every rule has a tool that checks it; a part is
done when the JSON evidence says so, not when it looks right.

## 1. Load path first

- Sketch the load path before the geometry: where the force enters, which section carries it, where it leaves.
  Size the section on that path; material off the path is weight and print time.
- Layers are the weak direction (`layer_strength_factor` in `assets/materials.json`, typically 0.5–0.7). Orient
  so that bending and tension run **along** the layers. `fea.py` reports `layer_tension` (σ along the build axis)
  separately from von Mises (`safety_factor_layer`, `governing`); the lower safety factor counts.
- Avoid stress risers where the load path turns: fillet inside corners (`rounded_union`, r ≥ 1–2 × wall).

## 2. Screws and nuts

- Put the screw axis along Z wherever possible: preload then **compresses** the layers instead of peeling them.
  Head or washer on a top face, nut in a nut trap (`cad_features.nut_trap`) on the opposite face.
- A nut trap opening from below needs a bridged ceiling. Keep the bridge ≤ `max_bridge_mm` and sacrifice one layer
  if the hole must be printed through (`nut_trap(..., max_bridge_mm=)` checks this).
- Horizontal screws (axis in XY) pull layers apart under preload. Use them only for alignment or shear joints, in
  teardrop holes, with the nut pocket flat-top (as `split.py` does).
- Screw length comes from the clamp stack, not from a guess: `fdm_rules.screw_length(size, clamp_mm, nut=...)`.
  Countersinks (`countersink`) and counterbores (`counterbore`) record screw and nut in the fastener BOM
  automatically; `engineer.py package` turns that BOM into the screw list.
- For repeated assembly, prefer heat-set inserts (`heat_set_boss`) over threads cut into plastic.

## 3. Walls, overhangs, bridges

- Wall thickness = n × line width (`fdm_rules.wall_thickness(n)`, `snap_wall`); never between two bead counts.
  Minimum `min_wall_lines` (default 2), 3–4 lines for loaded walls. Heights snap to layer height (`snap_layers`).
- Overhangs steeper than the profile limit (default 45° from vertical) get a 45° chamfer
  (`overhang_chamfer`, `chamfer_for_overhang`) instead of a horizontal edge. Bottom edges get chamfers, not fillets.
- Horizontal round holes become teardrops (45° roof). Bridges stay ≤ `max_bridge_mm` (`fdm_rules.bridge_ok`).
- Never leave a floating region (island) or a one-sided cantilever. `critique.py printability` blocks both.

## 4. Too big for the printer

- Split with `split.py PART.step --bed X Y Z`. It cuts away from holes, prefers a splice zone where another part
  bridges the joint, and uses only printable joints: vertical tab + cross screw, in-plane dovetail, dowel pins.
- **Never a half-lap whose upper layer floats above the bed.** Both pieces must pass printability on their own.
- The split hardware goes into `bom-fasteners.json` and from there into the package README.

## 5. When to ask the user

Ask when a reversible guess would make the part wrong, not cosmetically different. Typical cases:

- "flush" / "bündig": with which surface, and how deep is the installation space behind it?
- Printer, build volume, nozzle and material if `fabrication.fdm.confirmed` is false.
- Load magnitude and direction when the part carries anything heavier than itself.
- Which holes or faces of a reference part are interfaces that must stay (mounting pattern, connector cutout).

Decide everything else yourself and record it as an assumption.

## 6. Required features are proven, not eyeballed

- Read the interfaces of a reference STL with `mesh_features.py analyse REF.stl` (holes, patterns, steps).
- After every redesign, run `mesh_features.py preserve --reference REF.stl --candidate NEW.stl --features holes,patterns`.
  It exits 2 if a required hole moved or changed diameter beyond `--tol` / `--tol-d` (default ±0.05 mm).

## 7. Evidence chain (one JSON per step)

| Step | Command | Evidence |
| --- | --- | --- |
| environment | `engineer.py setup --apply`, `engineer.py doctor` | `cad_python`, versions |
| profile | `engineer.py init PROJECT --bed X Y Z --material PETG` | `interfaces.json → fabrication.fdm` |
| features | `mesh_features.py analyse` / `preserve` | hole list, `pass` |
| model | build123d + `cad_features` blocks | STEP/STL, `bom-fasteners.json` |
| strength | `fea.py --compare A.step B.step --loads loads.json` | SF per load case, `safety_factor_layer` |
| size | `split.py` (if needed) | `split-report.json` |
| printability | `critique.py printability PART.stl --profile PROJECT` | findings, `verdict` |
| look | `preview.py` / `critique.py contact-sheet --mesh` | PNG + visible pixels |
| package | `engineer.py package PROJECT --lang de` | `package.json`, README with screw list |
| gates | `engineer.py validate PROJECT`, `manifest` | `gate_failures` empty |

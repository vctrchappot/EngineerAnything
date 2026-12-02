# Benchmark `fdm-lid-display-mount`

Synthetic FDM benchmark for the v3.1 evidence chain. Every dimension is invented (`params.json`); no user data.

**Story:** a display (1.2 kg) is to be mounted inside a case lid. The user brings a plain reference plate
(`reference.py`, 230 × 150 × 5 mm) with two hole patterns:
- lid pattern: 4 × M3, 212 × 132 mm;
- display pattern: 4 × M4, 75 × 75 mm.

The printer is 180 × 180 × 180 mm, the material PETG.

| Step | Tool | Requirement |
| --- | --- | --- |
| features of the reference | `mesh_features.py analyse` | – |
| parametric redesign | `redesign.py` (frame, nut traps, counterbores, BOM) | one valid solid |
| hole patterns kept | `mesh_features.py preserve` | all 8 holes and 2 patterns within ±0.05 mm |
| strength | `fea.py` with `loads.json` (10 g shock X/Y/Z, 2 N·m tilt) | SF ≥ 3, equilibrium < 1e-6 |
| build volume | `split.py --joint dovetail` | 2 pieces, each fits 180³, overlap 0, gap 0.2 mm |
| printability | WP4 per piece (inside `split.py`) | 0 blocking findings |
| release | `engineer.py package` | package built, README lists screws and nuts |
| gates | `engineer.py validate`, `manifest`, `verify` | fdm gate pass, manifest pass |

Design notes:
- The display face is the bed face. The lid face is on top.
- The M3 lid screws clamp through nut traps that open at the bed, so their preload compresses the layers.
- The 18 × 8 mm rails are too flat for a tab with a cross screw, so the halves lock with in-plane dovetails. The
  display and lid screws on both halves splice the joint.

Run: `python engineer-anything/benchmarks/run.py --bench fdm-lid-display-mount --output OUT`
(~40 s; needs the CAD interpreter from `engineer.py setup`, no Docker).

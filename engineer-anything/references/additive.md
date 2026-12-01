# Additive manufacturing

Confirm machine, build volume, material, nozzle or pixel size, layer height and calibrated process profile. Keep a neutral mesh plus a slicer project/profile, and identify the slicer version. Record file units, plate coordinate frame, placement, material quantity, build time and post-processing. Use native slicer output to examine actual layers and printer compatibility.

## FDM

Orient for load, warp, bridging, support access and finish. Check bead count at minimum walls, tiny islands, the first layer and holes after slicing. Check layer transitions, seam location and clearance coupons. Include expected shrinkage, insert installation, venting, fastener access and whether printed threads suit the use case. Verify process-dependent clearances on coupons before claiming fit.

## SLA and MSLA

Confirm resin, exposure, lift settings, post-cure, PPE and disposal using supplier guidance. Prefer solid small parts where resin usage and peel loads permit. For hollow parts, review each slice for sealed cavities, suction cups and trapped resin. Provide independent drain and vent paths, consider build orientation, inspect unsupported islands, and document reachable support removal, washing and cure. Inspect actual slices in a compatible viewer or UVtools and review every flagged island or cavity. Printer file formats, exposure profiles and resin safety instructions are machine-specific.

Treat slicer exports as prototype inputs until the selected profile and physical checks are confirmed. File export is a digital operation. Machine connection and jobs follow the authorization boundary in the master skill.

## Printer hosts (OctoPrint, Moonraker/Klipper, PrusaLink)

Use `scripts/adapters/printer_link.py`. It needs only the standard library and is safe by construction:

- `status`, `files` and `preflight` are read-only. `preflight` runs `checks.py gcode-audit` plus an absolute-mode XYZ extents check against `--bed-mm X Y Z`, and rejects relative-mode (G91) XYZ moves it cannot bound.
- `upload [--start]` and `cancel` send nothing unless all of these hold:
  - `--authorize "<who approved what>"` is given;
  - the preflight passes;
  - for `--start`, the host reports an idle/ready printer;
  - the host's write path is verified (PrusaLink needs `--allow-unverified-host`).
- Every write is appended to a JSONL audit log with the file sha256 and the authorization text. API keys come from environment variables (`OCTOPRINT_API_KEY`, `MOONRAKER_API_KEY`, `PRUSALINK_API_KEY`) and are never logged.
- Verified end to end by `benchmarks/printers/verify_printers.py` against real OctoPrint 2.0.2 (bundled Virtual Printer) and Moonraker v0.9.3 (no Klipper attached) in `benchmarks/Dockerfile.printers`.
- Not verified: real firmware motion/heating, a print start on a live Klipper, and PrusaLink writes. Say so when reporting.


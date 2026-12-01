#!/usr/bin/env python3
"""Read-only EDA part/footprint fetcher (easyeda2kicad wrapper) & KiCad footprint sanity auditor."""
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path


def audit_kicad_footprint(mod_path):
    """Parse a .kicad_mod S-expression file and verify pads, courtyard, and silkscreen hygiene."""
    text = Path(mod_path).read_text(encoding="utf-8", errors="replace")
    if "(footprint " not in text and "(module " not in text:
        raise ValueError(f"{mod_path} is not a valid KiCad footprint (.kicad_mod)")

    name_m = re.search(r'\((?:footprint|module)\s+"?([^"\s)]+)"?', text)
    fp_name = name_m.group(1) if name_m else Path(mod_path).stem

    pads = re.findall(r'\(pad\s+"?([^"\s)]*)"?\s+(smd|thru_hole|np_thru_hole|connect)\s+(\w+)', text)
    pad_numbers = [p[0] for p in pads if p[0]]
    unique_pins = sorted(set(pad_numbers))
    smd_count = sum(1 for p in pads if p[1] == "smd")
    tht_count = sum(1 for p in pads if p[1] == "thru_hole")
    has_courtyard = ("F.CrtYd" in text) or ("B.CrtYd" in text)
    has_fab = ("F.Fab" in text) or ("B.Fab" in text)
    has_3d_model = "(model " in text
    has_ref = ("Reference" in text) or ('"F.SilkS"' in text)

    warnings = []
    if not has_courtyard:
        warnings.append("Missing F.CrtYd/B.CrtYd courtyard layer")
    if not has_3d_model:
        warnings.append("No 3D STEP/WRL model linked in footprint")
    if not has_fab:
        warnings.append("Missing F.Fab fabrication outline layer")

    passed = len(pads) > 0 and has_ref
    return {
        "file": str(mod_path),
        "footprint_name": fp_name,
        "total_pads": len(pads),
        "unique_pin_names": unique_pins,
        "smd_pads": smd_count,
        "tht_pads": tht_count,
        "has_courtyard": has_courtyard,
        "has_fab_layer": has_fab,
        "has_3d_model": has_3d_model,
        "warnings": warnings,
        "pass": passed,
    }


def fetch_lcsc(lcsc_id, output_dir):
    """Fetch symbol/footprint/3D model via installed easyeda2kicad CLI."""
    if not re.fullmatch(r"C\d+", lcsc_id):
        raise ValueError(f"Invalid LCSC part number {lcsc_id!r} (expected format e.g. C2040)")
    exe = shutil.which("easyeda2kicad")
    if not exe:
        return {
            "installed": False,
            "lcsc_id": lcsc_id,
            "install_hint": "uv pip install easyeda2kicad",
            "docs_url": "https://github.com/uPesy/easyeda2kicad.py",
            "pass": False,
        }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [exe, "--full", f"--lcsc_id={lcsc_id}", f"--output={out / lcsc_id}"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"easyeda2kicad failed:\n{proc.stderr}\n{proc.stdout}")
    mods = sorted(out.rglob("*.kicad_mod"))
    audits = [audit_kicad_footprint(m) for m in mods]
    return {
        "installed": True,
        "lcsc_id": lcsc_id,
        "output_dir": str(out),
        "footprint_audits": audits,
        "pass": bool(audits) and all(a["pass"] for a in audits),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    pa = sub.add_parser("audit-footprint", help="Audit a .kicad_mod footprint file offline")
    pa.add_argument("footprint", type=Path)

    pf = sub.add_parser("fetch-lcsc", help="Fetch LCSC symbol/footprint/3D via easyeda2kicad and audit")
    pf.add_argument("lcsc_id", help="LCSC part number (e.g. C2040)")
    pf.add_argument("output_dir", type=Path)

    args = parser.parse_args()
    try:
        res = audit_kicad_footprint(args.footprint) if args.command == "audit-footprint" else fetch_lcsc(args.lcsc_id, args.output_dir)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"fetch_eda_part: {exc}\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Real ngspice batch circuit simulator and quantitative assertion verifier."""
import argparse
import json
import math
import re
import shutil
import subprocess
from pathlib import Path


def parse_measurements(log_text):
    """Extract ngspice .meas scalar results (`name = value`) from batch stdout/log."""
    meas = {}
    pat = re.compile(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", re.MULTILINE)
    for m in pat.finditer(log_text):
        key = m.group(1).lower()
        val = float(m.group(2))
        if math.isfinite(val):
            meas[key] = val
    return meas


def run_spice(circuit_path, spec_path=None):
    ngspice = shutil.which("ngspice")
    if not ngspice:
        raise RuntimeError("ngspice executable not found on PATH")
    ver_out = subprocess.run([ngspice, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout
    version_line = next((l.strip() for l in ver_out.splitlines() if "ngspice" in l.lower()), "ngspice")

    proc = subprocess.run(
        [ngspice, "-b", str(circuit_path)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ngspice exited with {proc.returncode}:\n{proc.stdout[-2000:]}")

    meas = parse_measurements(proc.stdout)
    checks = []
    all_pass = bool(meas)

    if spec_path:
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        for item in spec.get("assertions", []):
            name = item["metric"].lower()
            expected = float(item["expected"])
            tol_pct = item.get("tolerance_pct")
            tol_abs = item.get("tolerance_abs")
            actual = meas.get(name)
            if actual is None:
                ok = False
                err = None
            else:
                err = abs(actual - expected)
                ok = True
                if tol_abs is not None:
                    ok = ok and (err <= float(tol_abs))
                if tol_pct is not None:
                    ok = ok and (err <= abs(expected) * float(tol_pct) / 100.0 + 1e-12)
            checks.append({
                "metric": name,
                "expected": expected,
                "actual": actual,
                "abs_error": round(err, 8) if err is not None else None,
                "pass": ok,
            })
            if not ok:
                all_pass = False

    return {
        "circuit": str(circuit_path),
        "ngspice_version": version_line,
        "measurements": meas,
        "assertions": checks,
        "pass": all_pass,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", type=Path, help="SPICE .cir netlist with .meas statements")
    parser.add_argument("--spec", type=Path, help="Optional JSON assertions file")
    args = parser.parse_args()
    try:
        res = run_spice(args.circuit, args.spec)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"spice_check: {exc}\n")


if __name__ == "__main__":
    main()

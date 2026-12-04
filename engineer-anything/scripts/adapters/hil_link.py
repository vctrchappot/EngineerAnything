#!/usr/bin/env python3
"""Policy-gated Embedded HIL, Simulator & Logic-Capture Verification Adapter (stdlib only).

Read-only verification actions (discover, preflight, verify-log, verify-capture) never touch physical hardware.
Hardware-mutating actions (flash, reset, erase) require ALL of:
  1. Explicit human authorization string via --authorize (recorded verbatim in JSONL audit log)
  2. Passing binary & target preflight (exists, non-empty, SHA-256, optional max flash size)
  3. Installed verified probe driver (probe-rs, pyocd, or openocd) — unless --dry-run is requested

Exit codes: 0 ok, 1 error, 2 verification/preflight failed, 3 refused by safety/authorization gate.
"""
import argparse
import csv
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402

HIL_TOOLS = {
    "renode": {"cmd": ["renode", "--version"], "kind": "simulator"},
    "wokwi-cli": {"cmd": ["wokwi-cli", "--version"], "kind": "simulator"},
    "probe-rs": {"cmd": ["probe-rs", "--version"], "kind": "debugger"},
    "pyocd": {"cmd": ["pyocd", "--version"], "kind": "debugger"},
    "openocd": {"cmd": ["openocd", "--version"], "kind": "debugger"},
    "sigrok-cli": {"cmd": ["sigrok-cli", "--version"], "kind": "logic-analyzer"},
}

ALLOWED_FW_EXTS = {".elf", ".bin", ".hex", ".uf2"}


def discover_hil_tools(probe=False):
    """Read-only inventory of installed embedded simulators, debuggers, and logic-analyzer CLIs."""
    found = {}
    for name, meta in HIL_TOOLS.items():
        exe = shutil.which(meta["cmd"][0])
        entry = {"kind": meta["kind"], "installed": bool(exe), "executable": exe}
        if probe and exe:
            try:
                p = subprocess.run(meta["cmd"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=5)
                entry["version_output"] = (p.stdout or "").strip().splitlines()[0][:120] if p.stdout else ""
            except (OSError, subprocess.TimeoutExpired) as exc:
                entry["probe_error"] = str(exc)
        found[name] = entry
    return cap_rt.make_adapter_result(
        capability_id="fw.hil.link",
        passed=True,
        metrics={"tools": found, "installed_count": sum(1 for v in found.values() if v["installed"])},
        findings=[],
        authorization_required=False,
    )


def preflight_firmware(firmware_path, target_chip, max_bytes=None):
    """Deterministic preflight of a firmware binary before simulation or authorized flashing."""
    fw = Path(firmware_path)
    findings = []
    if not fw.is_file():
        findings.append({"id": "HIL-PRE-001", "severity": "block", "issue": f"Firmware file not found: {fw}", "recommendation": "Build firmware cleanly before preflight."})
        return cap_rt.make_adapter_result("fw.hil.link", False, {"file": str(fw), "target": target_chip}, findings)

    raw = fw.read_bytes()
    size_bytes = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    if fw.suffix.lower() not in ALLOWED_FW_EXTS:
        findings.append({"id": "HIL-PRE-002", "severity": "block", "issue": f"Unsupported firmware extension {fw.suffix!r} (expected {sorted(ALLOWED_FW_EXTS)})", "recommendation": "Export a standard ELF, BIN, HEX, or UF2 image."})
    if size_bytes == 0:
        findings.append({"id": "HIL-PRE-003", "severity": "block", "issue": "Firmware binary is empty (0 bytes)", "recommendation": "Check linker script and build artifacts."})
    if not str(target_chip or "").strip():
        findings.append({"id": "HIL-PRE-004", "severity": "block", "issue": "Missing explicit --target MCU identifier", "recommendation": "Specify exact MCU target (e.g. STM32F411CEUx, ESP32-S3, RP2040)."})
    if max_bytes is not None and size_bytes > max_bytes:
        findings.append({"id": "HIL-PRE-005", "severity": "block", "issue": f"Firmware size {size_bytes} bytes exceeds flash budget {max_bytes} bytes", "recommendation": "Enable size optimization (-Os) or reduce static buffers."})

    return cap_rt.make_adapter_result(
        capability_id="fw.hil.link",
        passed=(len(findings) == 0),
        metrics={"file": str(fw), "target": target_chip, "size_bytes": size_bytes, "sha256": sha256, "max_bytes": max_bytes},
        findings=findings,
        evidence_artifacts=[str(fw)],
    )


def verify_log_assertions(log_path, spec_path):
    """Deterministically verify UART/RTT/Renode/Wokwi log output against a JSON assertion contract."""
    log_text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    findings = []
    checks = []

    for needle in spec.get("must_contain", []):
        ok = needle in log_text
        checks.append({"type": "must_contain", "needle": needle, "pass": ok})
        if not ok:
            findings.append({"id": "HIL-LOG-001", "severity": "block", "issue": f"Expected log pattern not found: {needle!r}", "recommendation": "Inspect firmware boot/telemetry output and peripheral initialization."})

    for forbidden in spec.get("must_not_contain", []):
        hit = forbidden in log_text
        checks.append({"type": "must_not_contain", "needle": forbidden, "pass": not hit})
        if hit:
            findings.append({"id": "HIL-LOG-002", "severity": "block", "issue": f"Forbidden error/fault pattern observed in log: {forbidden!r}", "recommendation": "Resolve firmware fault, assertion failure, or watchdog reset."})

    extracted_metrics = {}
    for metric in spec.get("numeric_bounds", []):
        name = metric["name"]
        pattern = metric["regex"]
        m = re.search(pattern, log_text)
        if not m:
            checks.append({"type": "numeric_bound", "name": name, "pass": False})
            findings.append({"id": "HIL-LOG-003", "severity": "block", "issue": f"Metric {name!r} regex {pattern!r} not found in log", "recommendation": "Verify telemetry formatting matches ICD schema."})
            continue
        val = float(m.group(1))
        extracted_metrics[name] = val
        lo, hi = metric.get("min"), metric.get("max")
        ok = (lo is None or val >= float(lo)) and (hi is None or val <= float(hi))
        checks.append({"type": "numeric_bound", "name": name, "value": val, "min": lo, "max": hi, "pass": ok})
        if not ok:
            findings.append({"id": "HIL-LOG-004", "severity": "block", "issue": f"Metric {name!r}={val} outside expected bounds [{lo}, {hi}]", "recommendation": "Inspect sensor calibration, scaling, or control loop tuning."})

    return cap_rt.make_adapter_result(
        capability_id="fw.hil.link",
        passed=(len(findings) == 0),
        metrics={"log_file": str(log_path), "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["pass"]), "extracted": extracted_metrics, "checks": checks},
        findings=findings,
        evidence_artifacts=[str(log_path), str(spec_path)],
    )


def verify_bus_capture(capture_path, protocol="i2c", expected_addresses=None, max_nacks=0):
    """Verify decoded logic-analyzer bus capture CSV (columns: time_s,address,rw,data,ack) offline."""
    capture_path = Path(capture_path)
    findings = []
    rows = []
    with capture_path.open("r", encoding="utf-8", errors="replace") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rows.append({k.strip().lower(): (v or "").strip() for k, v in row.items() if k})

    if not rows:
        findings.append({"id": "HIL-CAP-001", "severity": "block", "issue": "Bus capture file contains zero transactions", "recommendation": "Verify logic analyzer trigger, sample rate, and bus pull-ups."})
        return cap_rt.make_adapter_result("fw.hil.link", False, {"file": str(capture_path), "protocol": protocol, "transactions": 0}, findings)

    seen_addrs = set()
    nack_count = 0
    for r in rows:
        addr = r.get("address", "")
        if addr:
            seen_addrs.add(addr.lower())
        ack = r.get("ack", "1").lower()
        if ack in ("0", "false", "nack", "no"):
            nack_count += 1

    if nack_count > max_nacks:
        findings.append({"id": "HIL-CAP-002", "severity": "block", "issue": f"Observed {nack_count} NACK/error transaction(s) on {protocol.upper()} bus (limit {max_nacks})", "recommendation": "Check slave address, pull-up resistance, power rail, and bus speed."})

    missing_addrs = []
    for exp in (expected_addresses or []):
        if exp.lower() not in seen_addrs:
            missing_addrs.append(exp)
    if missing_addrs:
        findings.append({"id": "HIL-CAP-003", "severity": "block", "issue": f"Expected {protocol.upper()} target address(es) never observed: {missing_addrs}", "recommendation": "Confirm target device power-up, address straps, and firmware polling sequence."})

    return cap_rt.make_adapter_result(
        capability_id="fw.hil.link",
        passed=(len(findings) == 0),
        metrics={"file": str(capture_path), "protocol": protocol, "transactions": len(rows), "observed_addresses": sorted(seen_addrs), "nack_count": nack_count},
        findings=findings,
        evidence_artifacts=[str(capture_path)],
    )


def _append_audit_log(log_path, entry):
    record = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **entry}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def gated_hardware_action(action, driver, target_chip, firmware_path=None, max_bytes=None, authorize="", dry_run=False, log_path=Path("hil-actions.jsonl")):
    """Policy-gated physical hardware action (flash, reset, erase). Refuses without --authorize."""
    plan = {"action": action, "driver": driver, "target": target_chip, "dry_run": dry_run}
    preflight_res = None
    if action == "flash":
        if not firmware_path:
            return 2, cap_rt.make_adapter_result("fw.hil.link", False, plan, [{"id": "HIL-ACT-001", "severity": "block", "issue": "flash requires a firmware file", "recommendation": "Pass the compiled .elf/.bin/.hex/.uf2 path."}], authorization_required=True)
        preflight_res = preflight_firmware(firmware_path, target_chip, max_bytes=max_bytes)
        plan["firmware"] = preflight_res["metrics"]
        if not preflight_res["pass"]:
            return 2, preflight_res

    if not str(authorize or "").strip():
        findings = [{
            "id": "HIL-AUTH-001",
            "severity": "block",
            "issue": f"Refused physical {action!r} on target {target_chip!r}: missing --authorize (explicit human authorization required)",
            "recommendation": "Obtain explicit human approval specifying target, binary SHA-256, and safe current limit, then re-run with --authorize.",
        }]
        return 3, cap_rt.make_adapter_result("fw.hil.link", False, {"dry_run_plan": plan}, findings, authorization_required=True, status="refused")

    # Build deterministic command for probe-rs or pyocd
    if driver == "probe-rs":
        cmd = ["probe-rs", "download", "--chip", target_chip, str(firmware_path)] if action == "flash" else ["probe-rs", action, "--chip", target_chip]
    elif driver == "pyocd":
        cmd = ["pyocd", "flash", "-t", target_chip, str(firmware_path)] if action == "flash" else ["pyocd", action, "-t", target_chip]
    else:
        return 1, cap_rt.make_adapter_result("fw.hil.link", False, plan, [{"id": "HIL-DRV-001", "severity": "block", "issue": f"Unsupported hardware driver {driver!r}", "recommendation": "Use probe-rs or pyocd."}], authorization_required=True)

    plan["command"] = cmd
    if dry_run:
        _append_audit_log(log_path, {**plan, "authorization": authorize, "result": "authorized-dry-run"})
        return 0, cap_rt.make_adapter_result("fw.hil.link", True, {"plan": plan, "logged_to": str(log_path)}, [], authorization_required=True)

    exe = shutil.which(cmd[0])
    if not exe:
        _append_audit_log(log_path, {**plan, "authorization": authorize, "result": "refused: driver not installed"})
        findings = [{"id": "HIL-DRV-002", "severity": "block", "issue": f"Driver executable {cmd[0]!r} not installed on host", "recommendation": f"Install {cmd[0]} or verify firmware offline in Renode/Wokwi."}]
        return 3, cap_rt.make_adapter_result("fw.hil.link", False, {"plan": plan}, findings, authorization_required=True, status="unavailable")

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    ok = proc.returncode == 0
    _append_audit_log(log_path, {**plan, "authorization": authorize, "returncode": proc.returncode, "result": "ok" if ok else "failed"})
    findings = [] if ok else [{"id": "HIL-RUN-001", "severity": "block", "issue": f"{cmd[0]} exited {proc.returncode}: {proc.stderr[:300]}", "recommendation": "Verify probe connection, target power, and SWD/JTAG wiring."}]
    return (0 if ok else 1), cap_rt.make_adapter_result("fw.hil.link", ok, {"plan": plan, "returncode": proc.returncode, "stdout": proc.stdout[:1000], "logged_to": str(log_path)}, findings, authorization_required=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", type=Path, default=Path("hil-actions.jsonl"), help="Audit log JSONL path for authorized hardware actions")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_disc = sub.add_parser("discover", help="Read-only inventory of local HIL debuggers, simulators, and logic analyzers")
    p_disc.add_argument("--probe", action="store_true")

    p_pre = sub.add_parser("preflight", help="Validate firmware binary, SHA-256, and flash budget")
    p_pre.add_argument("firmware", type=Path)
    p_pre.add_argument("--target", required=True)
    p_pre.add_argument("--max-bytes", type=int)

    p_log = sub.add_parser("verify-log", help="Assert UART/RTT/simulator log against JSON contract")
    p_log.add_argument("log_file", type=Path)
    p_log.add_argument("spec_file", type=Path)

    p_cap = sub.add_parser("verify-capture", help="Audit decoded I2C/SPI/UART bus capture CSV offline")
    p_cap.add_argument("capture_csv", type=Path)
    p_cap.add_argument("--protocol", choices=("i2c", "spi", "uart"), default="i2c")
    p_cap.add_argument("--expect-addr", action="append", default=[])
    p_cap.add_argument("--max-nacks", type=int, default=0)

    for act in ("flash", "reset", "erase"):
        p_act = sub.add_parser(act, help=f"Policy-gated physical {act} (requires --authorize)")
        p_act.add_argument("--driver", choices=("probe-rs", "pyocd"), default="probe-rs")
        p_act.add_argument("--target", required=True)
        if act == "flash":
            p_act.add_argument("firmware", type=Path)
            p_act.add_argument("--max-bytes", type=int)
        p_act.add_argument("--authorize", default="")
        p_act.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "discover":
            res = discover_hil_tools(probe=args.probe)
            code = 0
        elif args.cmd == "preflight":
            res = preflight_firmware(args.firmware, args.target, args.max_bytes)
            code = 0 if res["pass"] else 2
        elif args.cmd == "verify-log":
            res = verify_log_assertions(args.log_file, args.spec_file)
            code = 0 if res["pass"] else 2
        elif args.cmd == "verify-capture":
            res = verify_bus_capture(args.capture_csv, args.protocol, args.expect_addr, args.max_nacks)
            code = 0 if res["pass"] else 2
        else:
            code, res = gated_hardware_action(
                action=args.cmd,
                driver=args.driver,
                target_chip=args.target,
                firmware_path=getattr(args, "firmware", None),
                max_bytes=getattr(args, "max_bytes", None),
                authorize=args.authorize,
                dry_run=args.dry_run,
                log_path=args.log,
            )
        print(json.dumps(res, indent=2))
        return code
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"hil_link: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())

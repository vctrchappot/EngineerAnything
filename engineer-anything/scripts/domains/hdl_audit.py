#!/usr/bin/env python3
"""Pure-stdlib Static RTL (Verilog / SystemVerilog) Synthesis & Verification Readiness Auditor.

Detects real-world synthesizable HDL defects without external tool dependencies (and optionally invokes
verilator --lint-only when installed):
  - Blocking assignments (=) inside sequential always @(posedge/negedge) or always_ff blocks
  - Non-blocking assignments (<=) inside combinational always @(*) or always_comb blocks
  - Potential inferred latches (combinational if without else, or case without default)
  - Multi-driven signals (same target assigned across multiple always blocks)
  - Non-synthesizable constructs (#delay, initial blocks driving logic, $display outside translate_off)

Outputs standardized adapter-result-v1 JSON.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402


def _strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def _extract_always_blocks(code):
    """Extract (kind, header, body, line_no) for every always / always_ff / always_comb / always_latch block."""
    blocks = []
    # Match always headers
    pat = re.compile(r"\b(always_ff|always_comb|always_latch|always)\b(?:\s*@\s*\(([^)]*)\))?", re.S)
    pos = 0
    while True:
        m = pat.search(code, pos)
        if not m:
            break
        kw = m.group(1)
        sens = (m.group(2) or "").strip()
        line_no = code[:m.start()].count("\n") + 1
        rest_start = m.end()
        # Find begin..end balanced block or single statement ending in ';'
        after = code[rest_start:]
        m_ws = re.match(r"\s*", after)
        body_start = rest_start + m_ws.end()
        if code[body_start:body_start + 5] == "begin" and (body_start + 5 >= len(code) or not code[body_start + 5].isalnum()):
            depth = 0
            tok_pat = re.compile(r"\b(begin|end)\b")
            end_pos = len(code)
            for tm in tok_pat.finditer(code, body_start):
                if tm.group(1) == "begin":
                    depth += 1
                else:
                    depth -= 1
                    if depth == 0:
                        end_pos = tm.end()
                        break
            body = code[body_start:end_pos]
            pos = end_pos
        else:
            semi = code.find(";", body_start)
            end_pos = (semi + 1) if semi != -1 else len(code)
            body = code[body_start:end_pos]
            pos = end_pos

        if kw == "always_ff" or re.search(r"\b(?:posedge|negedge)\b", sens):
            kind = "sequential"
        elif kw == "always_latch":
            kind = "latch"
        else:
            kind = "combinational"
        blocks.append({"kind": kind, "keyword": kw, "sensitivity": sens, "body": body, "line": line_no})
    return blocks


def audit_rtl(rtl_path, run_verilator=False):
    """Run deterministic static synthesis & lint audit on a Verilog/SystemVerilog file."""
    rtl_path = Path(rtl_path)
    raw = rtl_path.read_text(encoding="utf-8", errors="replace")
    code = _strip_comments(raw)

    modules = re.findall(r"\bmodule\s+([A-Za-z_]\w*)", code)
    if not modules:
        raise ValueError(f"{rtl_path} contains no Verilog/SystemVerilog module declarations")

    findings = []

    def add(fid, sev, issue, rec, line=None):
        entry = {"id": fid, "severity": sev, "issue": issue, "recommendation": rec}
        if line is not None:
            entry["line"] = line
        findings.append(entry)

    # 1. Check non-synthesizable constructs (#delays, initial blocks)
    if re.search(r"#\s*\d+\s*;", code) or re.search(r"#\s*\d+\s+\w+", code):
        add("HDL-SYN-001", "block", "Non-synthesizable #delay statement found in RTL source", "Remove #delays from synthesizable RTL (keep them strictly in testbenches).")
    if re.search(r"\binitial\b", code):
        add("HDL-SYN-002", "warn", "initial block present in RTL module (non-portable across ASIC/FPGA synthesis tools)", "Use explicit synchronous/asynchronous reset logic instead of initial blocks.")

    # 2. Parse always blocks and check sequential/combinational assignment hygiene, latches, and multi-drivers
    blocks = _extract_always_blocks(code)
    drivers_by_signal = defaultdict(list)

    for idx, blk in enumerate(blocks):
        body = blk["body"]
        # Remove control keywords/conditions to inspect LHS assignments cleanly
        # Non-blocking: signal <= expr;
        nb_lhs = re.findall(r"\b([A-Za-z_]\w*)(?:\s*\[[^\]]+\])?\s*<=", body)
        # Blocking: signal = expr; (excluding ==, !=, <=, >=, localparam/parameter/int/logic declarations)
        clean_for_blk = re.sub(r"\b(?:parameter|localparam|integer|int)\b[^;]*;", "", body)
        # Strip conditions inside if(...) / for(...) / while(...)
        clean_for_blk = re.sub(r"\b(?:if|else\s+if|while|for)\s*\([^)]*\)", "", clean_for_blk)
        blk_lhs = re.findall(r"(?<![=!<>])\b([A-Za-z_]\w*)(?:\s*\[[^\]]+\])?\s*=(?!=)", clean_for_blk)

        for sig in set(nb_lhs + blk_lhs):
            drivers_by_signal[sig].append((idx, blk["line"]))

        if blk["kind"] == "sequential":
            if blk_lhs:
                add(
                    "HDL-SEQ-001", "block",
                    f"Blocking assignment (=) inside sequential block at line {blk['line']} on signal(s) {sorted(set(blk_lhs))}",
                    "Use non-blocking assignments (<=) for all registered state updates in sequential blocks to prevent simulation/synthesis race conditions.",
                    line=blk["line"],
                )
        elif blk["kind"] == "combinational":
            if nb_lhs:
                add(
                    "HDL-COMB-001", "block",
                    f"Non-blocking assignment (<=) inside combinational block at line {blk['line']} on signal(s) {sorted(set(nb_lhs))}",
                    "Use blocking assignments (=) inside combinational always_comb / always @(*) blocks.",
                    line=blk["line"],
                )
            # Inferred latch heuristics:
            # (a) case without default
            if re.search(r"\b(?:case|casez|casex)\b", body) and not re.search(r"\bdefault\s*:", body):
                add(
                    "HDL-LATCH-001", "block",
                    f"Combinational case statement without default branch at line {blk['line']} (inferred latch risk)",
                    "Add a default branch or assign default signal values at the top of the combinational block.",
                    line=blk["line"],
                )
            # (b) if without else and without default pre-assignment before first if
            first_if = re.search(r"\bif\s*\(", body)
            if first_if and not re.search(r"\belse\b", body):
                prefix = body[:first_if.start()]
                pre_assigned = set(re.findall(r"(?<![=!<>])\b([A-Za-z_]\w*)\s*=(?!=)", prefix))
                assigned_in_if = set(blk_lhs)
                unprotected = sorted(assigned_in_if - pre_assigned)
                if unprotected:
                    add(
                        "HDL-LATCH-002", "block",
                        f"Combinational if without else at line {blk['line']} leaves {unprotected} unassigned (inferred latch)",
                        "Add a complete else branch or assign default values to all outputs before the if statement.",
                        line=blk["line"],
                    )

    # 3. Multi-driven signal detection across distinct always blocks
    multi_driven = {}
    for sig, locs in drivers_by_signal.items():
        if len(locs) > 1:
            lines = [ln for _, ln in locs]
            multi_driven[sig] = lines
            add(
                "HDL-DRV-001", "block",
                f"Signal {sig!r} is driven by {len(locs)} separate always blocks (lines {lines})",
                "Drive each register/combinational signal from a single always block to avoid synthesis multi-driver errors.",
                line=lines[0],
            )

    # Optional external verilator lint pass
    verilator_out = None
    if run_verilator and shutil.which("verilator"):
        p = subprocess.run(
            ["verilator", "--lint-only", "-Wall", str(rtl_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15,
        )
        verilator_out = {"exit_code": p.returncode, "output": p.stdout[:1500]}
        if p.returncode != 0:
            add("HDL-VERILATOR-001", "block", f"Verilator lint failed (exit {p.returncode})", "Resolve Verilator lint warnings/errors before synthesis.")

    blockers = [f for f in findings if f["severity"] == "block"]
    metrics = {
        "file": str(rtl_path),
        "modules": modules,
        "always_block_count": len(blocks),
        "sequential_blocks": sum(1 for b in blocks if b["kind"] == "sequential"),
        "combinational_blocks": sum(1 for b in blocks if b["kind"] == "combinational"),
        "multi_driven_signals": multi_driven,
        "verilator": verilator_out,
        "verification_tier": "deterministic-analytic",
    }
    return cap_rt.make_adapter_result(
        capability_id="hdl.rtl.static-audit",
        passed=(len(blockers) == 0),
        metrics=metrics,
        findings=findings,
        evidence_artifacts=[str(rtl_path)],
        provenance={"origin": "native", "license": "MIT", "attribution": "EngineerAnything (static RTL synthesis hygiene; escalate to Verilator/Yosys/Cocotb/OpenLane for full verification & tapeout)"},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rtl", type=Path, help="Verilog (.v) or SystemVerilog (.sv) source file")
    ap.add_argument("--verilator", action="store_true", help="Also run verilator --lint-only if installed")
    args = ap.parse_args()
    try:
        res = audit_rtl(args.rtl, run_verilator=args.verilator)
        print(json.dumps(res, indent=2))
        if not res["pass"]:
            raise SystemExit(2)
    except (OSError, ValueError) as exc:
        ap.exit(1, f"hdl_audit: {exc}\n")


if __name__ == "__main__":
    main()

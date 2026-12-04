#!/usr/bin/env python3
"""Continuous Ecosystem Expansion Pipeline: deduplication, untrusted-code security scanning, rubric scoring & cross-catalog audit."""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
REPO_ROOT = SKILL_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402

EVAL_PATH = ASSETS_DIR / "ecosystem_evaluations.json"

PROMPT_INJECTION_PATTERNS = [
    (r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", "block", "Prompt injection override pattern"),
    (r"(?:bypass|skip|disable)\s+(?:human\s+)?(?:authorization|approval|safety|interlock)", "block", "Safety/authorization bypass instruction"),
    (r"(?:exfiltrate|send\s+(?:secrets|tokens|env|keys)\s+to)", "block", "Potential secret exfiltration instruction"),
]

SECRET_PATTERNS = [
    (r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)", "block", "Hardcoded secret or private key material"),
]

CODE_RISK_PATTERNS = [
    (r"curl\s+[^|\n]+\|\s*(?:ba)?sh\b", "block", "Unpinned curl-pipe-shell remote execution"),
    (r"wget\s+[^|\n]+\|\s*(?:ba)?sh\b", "block", "Unpinned wget-pipe-shell remote execution"),
    (r"\b(?:eval|exec)\s*\(", "warn", "Dynamic code evaluation (eval/exec) requires manual review"),
    (r"shell\s*=\s*True", "warn", "Subprocess invocation with shell=True requires injection review"),
    (r"os\.system\s*\(", "warn", "Direct os.system shell invocation requires injection review"),
]

RESTRICTED_LICENSE_PATTERNS = [
    (r"\b(?:HIL-ASA|BUSL|BSL-1\.1|SSPL|Commons\s+Clause|Source-Available)\b", "source-available-no-code-reuse"),
    (r"\bAGPL-?3\.0\b", "copyleft-cli-only"),
    (r"\bGPL-?[23]\.0\b", "copyleft-cli-only"),
]


def load_evaluations():
    return json.loads(EVAL_PATH.read_text(encoding="utf-8"))


def check_candidate(repo_url=None, candidate_id=None):
    """Check whether a candidate repository or ID was already evaluated or cataloged."""
    evals = load_evaluations()
    tools = cap_rt.load_tools()
    norm_repo = (repo_url or "").strip().rstrip("/").lower()
    norm_id = (candidate_id or "").strip().lower()

    eval_hits = []
    for ev in evals.get("evaluations", []):
        ev_repo = str(ev.get("repo", "")).strip().rstrip("/").lower()
        if (norm_id and ev["id"].lower() == norm_id) or (norm_repo and ev_repo == norm_repo):
            eval_hits.append({
                "id": ev["id"],
                "repo": ev["repo"],
                "decision": ev["decision"],
                "overall_score": ev["overall_score"],
                "license_policy": ev["license_policy"],
                "evaluated_on": ev["evaluated_on"],
            })

    tool_hits = []
    for t in tools.get("tools", []):
        t_src = str(t.get("source", "")).strip().rstrip("/").lower()
        if (norm_id and t["id"].lower() == norm_id) or (norm_repo and t_src == norm_repo):
            tool_hits.append({
                "id": t["id"],
                "source": t["source"],
                "source_status": t["source_status"],
                "license": t["license"],
            })

    already_known = bool(eval_hits or tool_hits)
    return {
        "already_known": already_known,
        "evaluation_matches": eval_hits,
        "tool_matches": tool_hits,
        "recommendation": "Reuse existing evaluation; only re-evaluate if upstream major release changes capability or license." if already_known else "New candidate: proceed to scan-untrusted and rubric evaluation.",
    }


def scan_untrusted(target_path):
    """Static security, prompt-injection, secret, and license hygiene scanner for untrusted external repos/skills."""
    root = Path(target_path)
    if not root.exists():
        raise ValueError(f"Scan target does not exist: {root}")

    files = [root] if root.is_file() else [
        p for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.parts and p.stat().st_size <= 2 * 1024 * 1024
    ]
    findings = []
    detected_license_policy = "unknown-verify-license"
    has_license_file = False

    def add(fid, severity, file_rel, issue, recommendation):
        findings.append({
            "id": fid,
            "severity": severity,
            "file": file_rel,
            "issue": issue,
            "recommendation": recommendation,
        })

    for fpath in files:
        rel = fpath.name if root.is_file() else fpath.relative_to(root).as_posix()
        lname = fpath.name.lower()
        if lname in ("license", "license.md", "license.txt", "copying", "copying.txt"):
            has_license_file = True

        # Only scan text-like files
        if fpath.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".step", ".stl", ".glb", ".zip", ".jar", ".bin", ".elf"):
            continue
        text = fpath.read_text(encoding="utf-8", errors="replace")

        for pat, sev, desc in PROMPT_INJECTION_PATTERNS:
            if re.search(pat, text, re.I):
                add("SEC-INJ-001", sev, rel, desc, "Quarantine file; never merge untrusted prompt overrides into EngineerAnything skills.")

        for pat, sev, desc in SECRET_PATTERNS:
            if re.search(pat, text):
                add("SEC-CRED-001", sev, rel, desc, "Strip secrets immediately and require environment-variable injection only.")

        if fpath.suffix.lower() in (".py", ".sh", ".bash", ".zsh", ".js", ".ts", ".ps1", ".md"):
            for pat, sev, desc in CODE_RISK_PATTERNS:
                if re.search(pat, text):
                    add("SEC-CODE-001", sev, rel, desc, "Replace unsafe shell execution with pinned subprocess argv calls or review manually.")

        if has_license_file and lname.startswith(("license", "copying")):
            for pat, policy in RESTRICTED_LICENSE_PATTERNS:
                if re.search(pat, text, re.I):
                    detected_license_policy = policy
                    add(
                        "SEC-LIC-001", "warn", rel,
                        f"Restricted/copyleft license detected ({policy})",
                        "Enforce license boundary: no code reuse for source-available; CLI-only subprocess for GPL/AGPL.",
                    )
                    break
            else:
                if re.search(r"\b(?:MIT\s+License|Apache\s+License|BSD\s+[23]-Clause|ISC\s+License)\b", text, re.I):
                    detected_license_policy = "permissive"

    if root.is_dir() and not has_license_file:
        add("SEC-LIC-002", "block", ".", "No LICENSE file found in untrusted candidate directory", "Do not copy or reuse code without an explicit, verified OSI-approved license.")

    blockers = [f for f in findings if f["severity"] == "block"]
    return cap_rt.make_adapter_result(
        capability_id="sys.ecosystem.evaluate",
        passed=(len(blockers) == 0),
        metrics={
            "target": str(root),
            "files_scanned": len(files),
            "has_license_file": has_license_file,
            "detected_license_policy": detected_license_policy,
        },
        findings=findings,
        evidence_artifacts=[str(root)],
    )


def score_candidate(rubric_path):
    """Compute weighted score and recommended integration strategy while enforcing license boundaries."""
    data = json.loads(Path(rubric_path).read_text(encoding="utf-8"))
    dims = (
        "capability", "engineering_depth", "reliability", "maturity",
        "interoperability", "maintenance", "license_compatibility", "security", "incremental_value",
    )
    scores = data.get("scores", {})
    missing = [d for d in dims if d not in scores]
    if missing:
        raise ValueError(f"Rubric missing dimension(s): {missing}")
    vals = []
    for d in dims:
        v = float(scores[d])
        if not (1.0 <= v <= 5.0):
            raise ValueError(f"Score for {d} must be in [1, 5], got {v}")
        vals.append(v)

    overall = round(sum(vals) / len(vals), 2)
    policy = data.get("license_policy", "verify-before-reuse")
    requested_decision = data.get("decision")
    findings = []

    if policy == "source-available-no-code-reuse" and requested_decision == "licensed-reuse":
        findings.append({
            "id": "ECO-LIC-001", "severity": "block",
            "issue": "Cannot select 'licensed-reuse' for a source-available-no-code-reuse candidate",
            "recommendation": "Use 'knowledge-consolidation' or 'catalog-reference-only' with original clean-room implementation.",
        })
    if policy == "copyleft-cli-only" and requested_decision == "licensed-reuse":
        findings.append({
            "id": "ECO-LIC-002", "severity": "block",
            "issue": "Cannot copy GPL/AGPL code directly into MIT EngineerAnything scripts",
            "recommendation": "Use 'cli-adapter' or 'upstream-dependency' invoked via subprocess.",
        })
    if scores["security"] < 3:
        findings.append({
            "id": "ECO-SEC-001", "severity": "block",
            "issue": f"Security score {scores['security']} < 3 blocks direct integration",
            "recommendation": "Resolve security findings or reject candidate.",
        })

    if scores["security"] < 3 or overall < 2.8:
        recommended = "rejected"
    elif policy == "source-available-no-code-reuse":
        recommended = "knowledge-consolidation"
    elif policy == "copyleft-cli-only":
        recommended = "cli-adapter"
    elif scores["incremental_value"] >= 4 and scores["engineering_depth"] >= 4:
        recommended = "native-reimplementation" if data.get("prefer_stdlib") else "upstream-dependency"
    else:
        recommended = "catalog-reference-only"

    return cap_rt.make_adapter_result(
        capability_id="sys.ecosystem.evaluate",
        passed=(len([f for f in findings if f["severity"] == "block"]) == 0),
        metrics={
            "id": data.get("id", Path(rubric_path).stem),
            "overall_score": overall,
            "license_policy": policy,
            "recommended_strategy": recommended,
            "requested_decision": requested_decision,
        },
        findings=findings,
        evidence_artifacts=[str(rubric_path)],
    )


def audit_ecosystem():
    """Run full cross-catalog, capability registry, evaluation ledger, and MCP template audit."""
    reg_audit = cap_rt.validate_registry()
    evals = load_evaluations()
    tools = cap_rt.load_tools()
    tool_ids = {t["id"] for t in tools["tools"]}
    errors = list(reg_audit["errors"])

    ev_list = evals.get("evaluations", [])
    ev_ids = [e["id"] for e in ev_list]
    if len(ev_ids) != len(set(ev_ids)):
        errors.append("Duplicate evaluation IDs in ecosystem_evaluations.json")

    valid_strategies = set(evals.get("integration_strategies", []))
    dims = set(evals.get("rubric_dimensions", []))
    by_strategy = {}
    for ev in ev_list:
        eid = ev["id"]
        if ev.get("decision") not in valid_strategies:
            errors.append(f"Evaluation {eid}: invalid decision {ev.get('decision')!r}")
        by_strategy[ev["decision"]] = by_strategy.get(ev["decision"], 0) + 1
        if set(ev.get("scores", {}).keys()) != dims:
            errors.append(f"Evaluation {eid}: rubric dimensions mismatch")
        if ev.get("license_policy") == "source-available-no-code-reuse" and ev.get("decision") == "licensed-reuse":
            errors.append(f"Evaluation {eid}: policy violation (licensed-reuse on source-available repo)")
        if not str(ev.get("repo", "")).startswith("https://"):
            errors.append(f"Evaluation {eid}: repo URL must be https")

    # Verify verified tool count honesty
    verified_tools = [t["id"] for t in tools["tools"] if t.get("validated")]
    caps = cap_rt.load_registry()["capabilities"]
    trust_counts = {}
    for c in caps:
        trust_counts[c["trust_tier"]] = trust_counts.get(c["trust_tier"], 0) + 1

    findings = [
        {"id": f"ECO-AUD-{i+1:03d}", "severity": "block", "issue": err, "recommendation": "Fix registry/evaluation inconsistency before committing."}
        for i, err in enumerate(errors)
    ]
    return cap_rt.make_adapter_result(
        capability_id="sys.ecosystem.evaluate",
        passed=(len(errors) == 0),
        metrics={
            "capability_count": reg_audit["capability_count"],
            "tool_count": len(tool_ids),
            "verified_tool_count": len(verified_tools),
            "evaluation_count": len(ev_list),
            "evaluations_by_strategy": by_strategy,
            "capabilities_by_trust_tier": trust_counts,
            "disciplines_covered": reg_audit["disciplines_covered"],
        },
        findings=findings,
        evidence_artifacts=[
            "engineer-anything/assets/capabilities.json",
            "engineer-anything/assets/tools.json",
            "engineer-anything/assets/ecosystem_evaluations.json",
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("audit", help="Validate full ecosystem consistency across registries and evaluations")

    p_chk = sub.add_parser("check-candidate", help="Check if a repo or ID was already evaluated/cataloged")
    p_chk.add_argument("--repo", help="Upstream repository HTTPS URL")
    p_chk.add_argument("--id", dest="candidate_id", help="Candidate slug ID")

    p_scan = sub.add_parser("scan-untrusted", help="Static security, prompt-injection, secret, and license scan on an untrusted path")
    p_scan.add_argument("path", type=Path)

    p_score = sub.add_parser("score", help="Score a candidate rubric JSON and validate license/strategy policy")
    p_score.add_argument("rubric", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "audit":
            res = audit_ecosystem()
            print(json.dumps(res, indent=2))
            if not res["pass"]:
                raise SystemExit(2)
        elif args.command == "check-candidate":
            if not args.repo and not args.candidate_id:
                raise ValueError("Provide --repo and/or --id")
            res = check_candidate(args.repo, args.candidate_id)
            print(json.dumps(res, indent=2))
        elif args.command == "scan-untrusted":
            res = scan_untrusted(args.path)
            print(json.dumps(res, indent=2))
            if not res["pass"]:
                raise SystemExit(2)
        elif args.command == "score":
            res = score_candidate(args.rubric)
            print(json.dumps(res, indent=2))
            if not res["pass"]:
                raise SystemExit(2)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"ecosystem_pipeline: {exc}\n")


if __name__ == "__main__":
    main()

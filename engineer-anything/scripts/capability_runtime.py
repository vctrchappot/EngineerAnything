#!/usr/bin/env python3
"""Universal Capability Registry, Context-Aware Router, Fallback Resolver & Adapter Contract."""
import argparse
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import cad_env  # noqa: E402  (stdlib-only sibling module)

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parent
ASSETS_DIR = SKILL_DIR / "assets"

DISCIPLINES = (
    "mechanical-cad",
    "cgi-3d-assets",
    "additive-manufacturing",
    "subtractive-manufacturing",
    "pcb-electronics",
    "embedded-firmware",
    "software-interfaces",
    "engineering-simulation",
    "robotics-mechatronics",
    "systems-industrial-design",
)

DISCIPLINE_TO_SKILL = {
    "mechanical-cad": "parametric-cad",
    "cgi-3d-assets": "cgi-3d-assets",
    "additive-manufacturing": "additive-manufacturing",
    "subtractive-manufacturing": "subtractive-manufacturing",
    "pcb-electronics": "pcb-electronics",
    "embedded-firmware": "embedded-firmware",
    "software-interfaces": "software-interfaces",
    "engineering-simulation": "engineering-simulation",
    "robotics-mechatronics": "robotics-mechatronics",
    "systems-industrial-design": "systems-industrial-design",
}
SKILL_TO_DISCIPLINE = {v: k for k, v in DISCIPLINE_TO_SKILL.items()}

GATES = {
    "requirements", "architecture",
    "geometry", "dimensions", "assembly", "material",
    "asset",
    "fdm", "resin", "subtractive",
    "electrical", "integrity", "firmware",
    "software", "simulation", "safety",
    "manufacturing", "availability", "cost",
    "reproducibility", "physical", "production",
}

TRUST_TIERS = (
    "verified-stdlib",
    "verified-native",
    "verified-container",
    "documented-unverified",
    "external-untrusted",
)
SIDE_EFFECT_LEVELS = (
    "read-only",
    "local-write",
    "hardware-actuation-gated",
    "external-network-gated",
)

_ENV_CACHE = None


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_registry():
    return load_json(ASSETS_DIR / "capabilities.json")


def load_tools():
    return load_json(ASSETS_DIR / "tools.json")


# ---------------------------------------------------------------------------
# Standardized Adapter Contract (adapter-result-v1)
# ---------------------------------------------------------------------------

def make_adapter_result(
    capability_id,
    passed,
    metrics=None,
    findings=None,
    evidence_artifacts=None,
    provenance=None,
    fallback_used=None,
    authorization_required=False,
    status=None,
):
    """Construct a standardized adapter-result-v1 dictionary."""
    f_list = list(findings or [])
    blockers = sum(1 for f in f_list if f.get("severity") == "block")
    warnings = sum(1 for f in f_list if f.get("severity") == "warn")
    if status is None:
        if not passed or blockers > 0:
            status = "fail"
        elif warnings > 0:
            status = "warn"
        else:
            status = "pass"
    return {
        "schema": "adapter-result-v1",
        "capability_id": capability_id,
        "status": status,
        "pass": bool(passed) and blockers == 0,
        "blocking_count": blockers,
        "warning_count": warnings,
        "metrics": metrics or {},
        "findings": f_list,
        "evidence_artifacts": list(evidence_artifacts or []),
        "provenance": provenance or {"origin": "native", "license": "MIT"},
        "fallback_used": fallback_used,
        "authorization_required": bool(authorization_required),
    }


def validate_adapter_result(payload):
    """Validate that a payload conforms to adapter-result-v1."""
    required = (
        "schema", "capability_id", "status", "pass",
        "metrics", "findings", "evidence_artifacts", "provenance",
    )
    for key in required:
        if key not in payload:
            raise ValueError(f"adapter-result-v1 missing required key {key!r}")
    if payload["schema"] != "adapter-result-v1":
        raise ValueError(f"Unexpected schema {payload['schema']!r}")
    if payload["status"] not in ("pass", "warn", "fail", "refused", "unavailable"):
        raise ValueError(f"Invalid adapter status {payload['status']!r}")
    if not isinstance(payload["pass"], bool):
        raise ValueError("pass must be boolean")
    if not isinstance(payload["findings"], list):
        raise ValueError("findings must be a list")
    for f in payload["findings"]:
        for fk in ("id", "severity", "issue", "recommendation"):
            if not str(f.get(fk, "")).strip():
                raise ValueError(f"Finding missing required field {fk!r}")
        if f["severity"] not in ("block", "warn", "info"):
            raise ValueError(f"Invalid finding severity {f['severity']!r}")
    return True


# ---------------------------------------------------------------------------
# Registry Integrity Validation
# ---------------------------------------------------------------------------

def validate_registry(registry=None, tools_data=None):
    """Verify full cross-referential integrity across capabilities.json, tools.json, and repo files."""
    reg = registry or load_registry()
    tools = tools_data or load_tools()
    errors = []

    if reg.get("schema_version") != 1:
        errors.append(f"Unsupported capabilities schema_version: {reg.get('schema_version')}")

    caps = reg.get("capabilities", [])
    cap_ids = [c["id"] for c in caps]
    if len(cap_ids) != len(set(cap_ids)):
        errors.append("Duplicate capability IDs detected")
    cap_map = {c["id"]: c for c in caps}
    tool_ids = {t["id"] for t in tools.get("tools", [])}

    for c in caps:
        cid = c["id"]
        if not re.fullmatch(r"[a-z0-9]+(\.[a-z0-9-]+)+", cid):
            errors.append(f"{cid}: capability id must use dotted lowercase namespace")
        if c.get("discipline") not in DISCIPLINES:
            errors.append(f"{cid}: unknown discipline {c.get('discipline')!r}")
        for sec in c.get("secondary_disciplines", []):
            if sec not in DISCIPLINES:
                errors.append(f"{cid}: unknown secondary discipline {sec!r}")
        if c.get("trust_tier") not in TRUST_TIERS:
            errors.append(f"{cid}: invalid trust_tier {c.get('trust_tier')!r}")
        if c.get("side_effect_level") not in SIDE_EFFECT_LEVELS:
            errors.append(f"{cid}: invalid side_effect_level {c.get('side_effect_level')!r}")
        for tid in c.get("tool_ids", []):
            if tid not in tool_ids:
                errors.append(f"{cid}: references unknown tool_id {tid!r}")
        for gate in c.get("gates_evidenced", []):
            if gate not in GATES:
                errors.append(f"{cid}: references unknown gate {gate!r}")
        for fb in c.get("fallbacks", []):
            if fb == cid:
                errors.append(f"{cid}: self-referential fallback")
            elif fb not in cap_map:
                errors.append(f"{cid}: references unknown fallback capability {fb!r}")
        for ref in c.get("load_refs", []):
            if not (REPO_ROOT / ref).exists():
                errors.append(f"{cid}: load_ref path does not exist: {ref}")
        prov = c.get("provenance", {})
        for pk in ("origin", "license", "attribution"):
            if not str(prov.get(pk, "")).strip():
                errors.append(f"{cid}: provenance missing {pk}")

    # Detect cycles in fallback chains (DFS)
    for cid in cap_map:
        visited = set()
        stack = [(cid, [cid])]
        while stack:
            cur, path = stack.pop()
            for nxt in cap_map[cur].get("fallbacks", []):
                if nxt in path:
                    errors.append(f"Fallback cycle detected: {' -> '.join(path + [nxt])}")
                    break
                if nxt not in visited and nxt in cap_map:
                    visited.add(nxt)
                    stack.append((nxt, path + [nxt]))

    covered_disciplines = sorted({c["discipline"] for c in caps})
    missing_disciplines = sorted(set(DISCIPLINES) - set(covered_disciplines))
    if missing_disciplines:
        errors.append(f"Disciplines with zero primary capabilities: {missing_disciplines}")

    return {
        "valid": len(errors) == 0,
        "capability_count": len(caps),
        "tool_count": len(tool_ids),
        "disciplines_covered": covered_disciplines,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Environment Probing & Fallback Resolution
# ---------------------------------------------------------------------------

def _probe_python_packages(python_exe, packages):
    """Query installed distribution versions in a target Python interpreter."""
    if not python_exe or not Path(python_exe).exists():
        return {}
    if Path(python_exe).resolve() == Path(sys.executable).resolve():
        found = {}
        for pkg in packages:
            try:
                found[pkg] = importlib.metadata.version(pkg)
            except importlib.metadata.PackageNotFoundError:
                pass
        return found
    code = (
        "import importlib.metadata as m, json, sys\n"
        "out = {}\n"
        "for p in sys.argv[1:]:\n"
        "    try: out[p] = m.version(p)\n"
        "    except m.PackageNotFoundError: pass\n"
        "print(json.dumps(out))\n"
    )
    try:
        proc = subprocess.run(
            [str(python_exe), "-c", code, *packages],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout.strip())
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {}


def detect_environment(use_cache=True, check_docker=True):
    """Safely detect local Python packages (including CAD venv), CLI binaries, and Docker images."""
    global _ENV_CACHE
    if use_cache and _ENV_CACHE is not None:
        return _ENV_CACHE

    tracked_pkgs = [
        "build123d", "trimesh", "numpy", "scipy", "pygltflib",
        "ezdxf", "matplotlib", "Pillow", "scikit-rf", "mujoco", "pin",
        "gmsh", "shapely", "networkx", "pyamg", "bpy",
    ]
    try:
        for cap in load_registry().get("capabilities", []):
            for pkg in cap.get("dependencies", {}).get("python_packages", []):
                if pkg not in tracked_pkgs:
                    tracked_pkgs.append(pkg)
    except (OSError, ValueError):
        pass
    py_envs = {}
    # Cross-platform CAD venv candidates (HARDWARE_CAD_PYTHON -> ~/.engineer-anything/venv -> legacy -> sys.executable)
    # plus the bpy render venv (EA_RENDER_PYTHON -> ~/.engineer-anything/render-venv); see cad_env.py.
    candidates = [path for _, path in cad_env.cad_python_candidates()]
    if os.environ.get(cad_env.RENDER_ENV_VAR, "").strip():
        candidates.append(os.environ[cad_env.RENDER_ENV_VAR].strip())
    candidates.append(str(cad_env.venv_python(cad_env.default_render_venv())))

    seen = set()
    all_pkgs = {}
    for cand in candidates:
        if not cand or not Path(cand).exists():
            continue
        key = str(Path(cand).resolve())
        if key in seen:
            continue
        seen.add(key)
        pkgs = _probe_python_packages(cand, tracked_pkgs)
        if pkgs or key == str(Path(sys.executable).resolve()):
            py_envs[cand] = pkgs
            for pkg, ver in pkgs.items():
                all_pkgs.setdefault(pkg, {"version": ver, "python": cand})

    tracked_bins = {
        "python3": ["python3"],
        "clang": ["clang"],
        "gcc": ["gcc"],
        "cargo": ["cargo"],
        "node": ["node"],
        "java": ["java"],
        "kicad-cli": ["kicad-cli", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"],
        "prusa-slicer": ["prusa-slicer", "/Applications/Original Prusa Drivers/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"],
        "blender": ["blender", "/Applications/Blender.app/Contents/MacOS/Blender"],
        "gmsh": ["gmsh"],
        "ngspice": ["ngspice"],
        "FreeCADCmd": ["FreeCADCmd"],
        "openscad": ["openscad"],
        "ato": ["ato"],
        "probe-rs": ["probe-rs"],
        "pyocd": ["pyocd"],
        "openocd": ["openocd"],
        "renode": ["renode"],
        "wokwi-cli": ["wokwi-cli"],
        "sigrok-cli": ["sigrok-cli"],
        "easyeda2kicad": ["easyeda2kicad"],
    }
    binaries = {}
    for name, names in tracked_bins.items():
        path = next((p for n in names if (p := shutil.which(n)) or (Path(n).is_file() and os.access(n, os.X_OK) and (p := n))), None)
        if path:
            binaries[name] = path

    docker_images = []
    docker_bin = shutil.which("docker")
    if check_docker and docker_bin:
        for img in (
            "engineer-anything-studio:debian13",
            "hardware-engineering-bench:debian13",
            "engineer-anything-firmware:debian13",
        ):
            try:
                p = subprocess.run(
                    [docker_bin, "image", "inspect", img],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3,
                )
                if p.returncode == 0:
                    docker_images.append(img)
            except (OSError, subprocess.TimeoutExpired):
                # If Docker daemon times out once, skip remaining images immediately
                break

    env = {
        "python_environments": py_envs,
        "packages": all_pkgs,
        "binaries": binaries,
        "docker_images": docker_images,
    }
    if use_cache:
        _ENV_CACHE = env
    return env


def check_capability_availability(cap, env):
    """Determine if a single capability can run locally (host, venv, or container)."""
    deps = cap.get("dependencies", {})
    req_pkgs = deps.get("python_packages", [])
    req_bins = deps.get("binaries", [])
    req_img = deps.get("docker_image")

    missing_pkgs = [p for p in req_pkgs if p not in env["packages"]]
    missing_bins = [b for b in req_bins if b not in env["binaries"]]

    if not missing_pkgs and not missing_bins:
        py_runtime = None
        if req_pkgs:
            # Prefer a single Python interpreter containing all requested packages
            for py_path, installed in env["python_environments"].items():
                if all(p in installed for p in req_pkgs):
                    py_runtime = py_path
                    break
        mode = "native-venv" if (py_runtime and Path(py_runtime).resolve() != Path(sys.executable).resolve()) else "native-host"
        return {
            "available": True,
            "execution_mode": mode,
            "python_runtime": py_runtime,
            "missing_packages": [],
            "missing_binaries": [],
        }

    if req_img and req_img in env["docker_images"]:
        return {
            "available": True,
            "execution_mode": "docker-container",
            "docker_image": req_img,
            "missing_packages": missing_pkgs,
            "missing_binaries": missing_bins,
        }

    return {
        "available": False,
        "execution_mode": "unavailable",
        "missing_packages": missing_pkgs,
        "missing_binaries": missing_bins,
        "docker_image_hint": req_img,
    }


def resolve_with_fallback(cap_id, cap_map, env):
    """Resolve a capability against host environment, walking fallback chain if unavailable."""
    cap = cap_map[cap_id]
    primary_status = check_capability_availability(cap, env)
    if primary_status["available"]:
        return {
            "requested_id": cap_id,
            "selected_id": cap_id,
            "fallback_used": False,
            "status": primary_status,
        }

    visited = {cap_id}
    queue = list(cap.get("fallbacks", []))
    while queue:
        fb_id = queue.pop(0)
        if fb_id in visited or fb_id not in cap_map:
            continue
        visited.add(fb_id)
        fb_cap = cap_map[fb_id]
        fb_status = check_capability_availability(fb_cap, env)
        if fb_status["available"]:
            return {
                "requested_id": cap_id,
                "selected_id": fb_id,
                "fallback_used": True,
                "degradation_note": f"Primary {cap_id} unavailable (missing pkgs={primary_status['missing_packages']}, bins={primary_status['missing_binaries']}); substituted {fb_id}.",
                "status": fb_status,
            }
        queue.extend(fb_cap.get("fallbacks", []))

    return {
        "requested_id": cap_id,
        "selected_id": None,
        "fallback_used": False,
        "status": primary_status,
    }


# ---------------------------------------------------------------------------
# Context-Aware Bilingual Skill, Regime & Capability Router
# ---------------------------------------------------------------------------

# Each rule: (regex_pattern, weight, is_strong)
# Word boundaries (\b) prevent false substring collisions like "ble" in "blender"/"cable" or "cad" in "kicad".
SKILL_SIGNAL_RULES = {
    "cgi-3d-assets": [
        (r"\bafter\s+effects\b", 3.0),
        (r"\bblender\b", 3.0),
        (r"\bunreal(?:\s+engine)?\b", 2.5),
        (r"\bunity\b", 2.0),
        (r"\b(?:pbr|hdri|glbs?|gltf|usdz?|usdc|uvs?|retopolog\w*|low[- ]poly|vfx|cgi)\b", 2.5),
        (r"\b(?:game\s+asset|3d\s+model|fighter\s+jet|turntable|clay\s+render)\b", 2.5),
        (r"\b(?:render\w*|material\w*|shader\w*|poly\s+haven)\b", 1.5),
        # Product renderings / presentation (v3.x product-renderings workflow)
        (r"\b(?:renderings?|explosionsansicht\w*|exploded\s+views?|produktbild\w*|product\s+(?:shots?|images?|renders?|renderings?))\b", 2.0),
    ],
    "parametric-cad": [
        (r"\b(?:build123d|cadquery|freecad|openscad|opencascade|openforma)\b", 3.0),
        (r"\b(?:parametric\s+(?:cad|model|bracket|enclosure|housing|part|flange|duct))\b", 3.0),
        (r"\b(?:b-?rep|step\s+(?:file|model|export)|o-?ring(?:-?nut)?|heat-?set|ruthex|iso\s+drawing|tolerance\s+stack|iso\s*286|h[5-9]/[a-z]{1,2}\d|gd&t|flatness)\b", 2.5),
        (r"\b(?:bracket|enclosure|housing|flange|duct|chassis|fixture|spacer|standoff|mounting\s+plate|shaft\s+fit|lens\s+barrel)\b", 2.0),
        (r"(?:\bgehäuse\b|gehäuse|\bkonstruiere\b|\bhalterung\b|\bflansch\b|\bzeichnung\b|\bpassung\b)", 2.5),
        (r"(?<![a-z])cad(?![a-z])", 2.0),
        (r"\b(?:reverse[- ]engineer\w*|reconstruct\w*)\b", 1.5),
        # FDM workflows (v3.1 WP10): improve an STL, rebuild a mount, compare variants
        (r"\b(?:stl|mounts?)\b", 2.0),
        (r"\b(?:improve|verbesser\w*|variants?|variante\w*)\b", 1.0),
    ],
    "additive-manufacturing": [
        (r"\b(?:3d[- ]print\w*|fdm|sla|msla|prusaslicer|orcaslicer|bambu\s+studio|octoprint|moonraker|prusalink)\b", 3.0),
        (r"\b(?:petg|pla\+?|abs|asa|tpu|resin|photopolymer|g-?code|\.sl1|slicer|overhang|infill)\b", 2.5),
        (r"(?:3d[- ]druck\w*|\bharz\b|\bresin-?gehäuse\b|\bdruckbett\b)", 2.5),
        # FDM workflows (v3.1 WP10): printer fit / printability phrasing (DE + EN)
        (r"\b(?:druckt|drucker\w*|gedruckt\w*|bauraum|printers?|prints|printed(?!\s+circuit)|build\s+volume)\b", 2.5),
    ],
    "subtractive-manufacturing": [
        (r"\b(?:cnc|dxf|waterjet|sheet\s+metal|endmill|milling|milled|turning|lathe|cam\s+toolpath)\b", 3.0),
        (r"\b(?:laser[- ]cut\w*|sendcutsend|6061(?:-t6)?|7075|3k[- ]carbon|carbon[- ]fiber|cfk)\b", 2.5),
        (r"(?:\bfräs\w*|\bblech\w*|\blaserschneid\w*|\bschneide\b.*carbon|carbon.*drohnenrahmen)", 2.5),
    ],
    "pcb-electronics": [
        (r"\b(?:pcb|platine\w*|kicad|gerber\w*|schaltplan|schematic\w*|netlist|erc|drc|footprint\w*|cpl|jlcpcb|pcbway|lcsc|digikey|mouser)\b", 3.0),
        (r"\b(?:atopile|tscircuit|circuit-synth|skidl|kikit|kibot|freerouting|easyeda2kicad|kicad-happy|kicad-skills)\b", 3.0),
        (r"\b(?:usb-?c|ldo|buck(?:\s+converter)?|boost|mosfet|op-?amp|pull-?up|decoupling|trace\s+width|annular\s+ring|impedance|4-?layer|2-?layer)\b", 2.2),
        (r"\b(?:battery\s+pack|c-?rate|peukert|voltage\s+sag|inductor\s+sat\w*|pybamm|pandapower|cpwg|microstrip|stripline|rf\s+antenna|antenna\s+feedline|50\s*ohm|circuit|regulator|power\s+tree|voltage\s+divider|filter\s+circuit|esd|tvs)\b", 2.2),
        (r"\b(?:i2c|spi|can\s+bus|bom)\b", 1.2),
    ],
    "embedded-firmware": [
        (r"\b(?:firmware|zephyr|platformio|esp-?idf|pico\s+sdk|stm32cube|renode|wokwi|probe-?rs|pyocd|openocd|sigrok|swd|jtag|rtt|hil|hardware-in-the-loop)\b", 3.0),
        (r"\b(?:verilog|systemverilog|rtl\b|fpga|yosys|verilator|cocotb|openlane|inferred\s+latch|always_ff|always_comb)\b", 3.0),
        (r"\b(?:mcu|microcontroller|bare-?metal|rtos|freertos|embassy|watchdog|bootloader|flash\w*\s+(?:firmware|preflight)|host\s+unit\s+test\w*|hosttest\w*)\b", 2.5),
        (r"\b(?:stm32\w*|esp32\w*|rp2040|nrf52\w*|cortex-?m\d?)\b", 1.5),
    ],
    "software-interfaces": [
        (r"\b(?:websocket\w*|dashboard|serial\s+bridge|telemetry|rest\s+api|fastapi|mqtt|playwright|web[- ]interface|web\s+ui)\b", 3.0),
        (r"\b(?:bluetooth\s+low\s+energy|(?<![a-z])ble(?![a-z])|gatt|grpc|device\s+bridge|control\s+software|cli\s+client)\b", 2.5),
    ],
    "engineering-simulation": [
        (r"\b(?:fea|fem|gmsh|calculix|elmer|fenicsx?|ngspice|spice|openems|scikit-rf|cfd|openfoam|openmodelica|coolprop|optiland|rayoptics|openmdao|pymoo|salib)\b", 3.0),
        (r"\b(?:darcy-?weisbach|pressure\s+drop|heatsink|fin\s+array|nusselt|optical\s+imaging|optics|fov\b|abcd\s+ray|focal\s+length|airy\s+disk|diffraction\s+limit|depth\s+of\s+field|pareto|mdo|latin\s+hypercube|sensitivity\s+analysis)\b", 2.8),
        (r"\b(?:structural\s+(?:stress|analysis|check)|von\s+mises|deflection|safety\s+factor|thermal\s+resistance|junction\s+temp|s-?parameter)\b", 2.5),
        (r"\b(?:simulation|simulate|filterprüfung|spice-?filter|transient|ac\s+sweep|mesh\s+convergence|pid\s+control\s+sim)\b", 2.5),
    ],
    "robotics-mechatronics": [
        (r"\b(?:robot\w*|urdf|sdf|mjcf|mujoco|pinocchio|genesis|ros\s*2|gazebo|pybullet|mechatronic\w*)\b", 3.0),
        (r"\b(?:bldc|servo|stepper|actuator|e-?stop|kinematics|inverse\s+dynamics|dof|propeller|quadcopter|fpv|drone|drohne\w*)\b", 2.5),
    ],
    "systems-industrial-design": [
        (r"\b(?:trade\s+study|topsis|fmea|ergonomics|ce/fcc|fcc\s+part\s+15|rohs|ul\s+compliance|compliance\s+plan|cmf|industrial\s+design)\b", 3.0),
        (r"\b(?:spc\b|cpk\b|dpmo|western\s+electric|constraint\s+propagation|selective\s+revalidation|change[- ]impact)\b", 2.8),
        (r"\b(?:icd|interfaces\.json|interface\s+control\s+document|system\s+architecture|requirements\s+traceability|landed\s+cost|moq|bom\s+(?:nrnd|eol|lifecycle)|nrnd|eol)\b", 2.5),
        (r"\b(?:handheld\s+product|product\s+architecture|release\s+gates?|maker-?checker)\b", 2.0),
    ],
}

# Disambiguation: strong phrases that suppress incidental secondary matches
# Example: "ESP32 sensor PCB in KiCad with Gerbers and BOM" is PCB-focused unless firmware/code is requested.
CONTEXT_BOOSTERS = [
    (r"\b(?:pcb|kicad|gerber|schematic|schaltplan)\b", "pcb-electronics", 1.0),
    (r"\b(?:firmware|code|zephyr|platformio|flash|rtos|driver|hil|renode|wokwi)\b", "embedded-firmware", 1.5),
    (r"\b(?:fea|stress|thermal\s+resistance|spice|cfd|simulate)\b", "engineering-simulation", 1.0),
]

REGIME_PATTERNS = {
    "pcb:high-current": r"\b(?:high[- ]current|motor\s+driver|esc|pdb|mosfet|2oz|4oz|\b(?:10|15|20|30|40|50|60|100)\s*a\b|efuse)\b",
    "pcb:high-speed": r"\b(?:high[- ]speed|ddr\d?|pcie|ethernet|usb\s*3|hdmi|mipi|diff(?:erential)?\s+pair|controlled\s+impedance|100\s*mhz|ghz)\b",
    "pcb:rf-lowpower": r"\b(?:rf\b|antenna|2\.4\s*ghz|sub-?ghz|lora|ble\s+antenna|cpwg|50\s*ohm|s-?parameter|ultra-?low[- ]power|mppt)\b",
    "fw:hil": r"\b(?:hil\b|hardware-in-the-loop|renode|wokwi|probe-?rs|pyocd|sigrok|logic\s+analyzer|rtt|swd)\b",
    "am:sla": r"\b(?:sla|msla|resin|\.sl1|photopolymer|suction\s+cup)\b",
    "am:fdm": r"\b(?:fdm|petg|pla|tpu|abs|asa|g-?code|prusaslicer|orcaslicer|octoprint|moonraker)\b",
    "cnc:carbon": r"\b(?:carbon|cfk|3k[- ]carbon|fpv|drone\s+frame|drohnenrahmen)\b",
    "cad:rugged-enclosure": r"\b(?:o-?ring|waterproof|ip6[578]|wasserdicht|rugged|gasket|heat-?set)\b",
}

SKILL_PRIMARY_CAPABILITIES = {
    "parametric-cad": ["cad.parametric.brep", "cad.tolerance.stackup", "cad.mesh.dfm-critique", "cad.drawing.iso-hlr"],
    "cgi-3d-assets": ["cgi.asset.audit", "cgi.render.blender-studio", "cgi.pbr.polyhaven"],
    "additive-manufacturing": ["am.fdm.slice", "am.fdm.gcode-audit", "am.sla.audit", "cad.mesh.dfm-critique", "am.fdm.printability"],
    "subtractive-manufacturing": ["cnc.dxf.audit", "cad.drawing.iso-hlr", "sim.structural.beam"],
    "pcb-electronics": ["eda.schematic.semantic-audit", "eda.circuit.sizing", "eda.pcb.dfm-review", "eda.kicad.audit", "eda.fab.release-pack"],
    "embedded-firmware": ["fw.build.host-test", "fw.hil.link"],
    "software-interfaces": ["sw.interface.bridge-test"],
    "engineering-simulation": ["sim.structural.beam", "sim.fea.3d-linear", "sim.thermal.network", "sim.spice.batch", "sim.control.pid"],
    "robotics-mechatronics": ["rob.kinematics.sim", "sim.control.pid"],
    "systems-industrial-design": ["sys.project.scaffold", "sys.icd.validate", "supply.bom.quote-audit", "supply.cost.landed", "sys.gates.validate"],
}

SPECIFIC_CAPABILITY_TRIGGERS = [
    (r"\b(?:o-?ring|heat-?set|ruthex|lipo|noctua|lofted\s+duct)\b", "cad.features.packaging"),
    (r"\b(?:octoprint|moonraker|prusalink|send\s+to\s+printer|print\s+job)\b", "am.printer.link"),
    (r"\b(?:schematic|schaltplan|power\s+tree|pull-?up|usb-?c\s+cc|decoupling|kicad_sch)\b", "eda.schematic.semantic-audit"),
    (r"\b(?:footprint|\.kicad_mod|lcsc|easyeda2kicad)\b", "eda.footprint.fetch-audit"),
    (r"\b(?:atopile|tscircuit|circuit-synth|skidl)\b", "eda.code-eda.compile"),
    (r"\b(?:rf\b|s-?parameter|antenna|openems|scikit-rf|50\s*ohm|cpwg)\b", "sim.rf.em-network"),
    (r"\b(?:spice|ngspice|filter|rc\s+filter|transient|ac\s+sweep)\b", "sim.spice.batch"),
    (r"\b(?:fea|fem|gmsh|stress|deflection|von\s+mises)\b", "sim.fea.3d-linear"),
    (r"\b(?:thermal|heatsink|junction\s+temp|r_?ja|r_?jc)\b", "sim.thermal.network"),
    (r"\b(?:pid|control\s+loop|settling\s+time|overshoot)\b", "sim.control.pid"),
    (r"\b(?:icd|interface\s+control|pin\s+conflict|i2c\s+address|keepout)\b", "sys.icd.validate"),
    (r"\b(?:bom|quote|nrnd|eol|stock|moq|landed\s+cost|costing)\b", "supply.bom.quote-audit"),
    (r"\b(?:maker-?checker|adversarial\s+review)\b", "sys.review.maker-checker"),
    (r"\b(?:contact\s+sheet|visual\s+critique)\b", "cad.visual.contact-sheet"),
    (r"\b(?:stl|hole\s+pattern|lochbild\w*|preserve\s+features?|reference\s+holes?)\b", "cad.mesh.features"),
    (r"\b(?:printab\w*|druckbar\w*|overhangs?|bridges?|islands?|prints\s+without\s+supports?)\b", "am.fdm.printability"),
    (r"\b(?:too\s+big|zu\s+gro(?:ß|ss)|build\s+volume|bauraum|split\w*|teilen|dovetail)\b", "am.fdm.split"),
    (r"\b(?:print\s+package|druckpaket|deliverables?|print-settings)\b", "am.fdm.print-package"),
    (r"\b(?:preview|vorschau|exploded\s+preview)\b", "cad.preview.raster"),
    (r"\b(?:renderings?|explosionsansicht\w*|exploded\s+views?|produktbild\w*|product\s+(?:shots?|images?|renders?|renderings?))\b", "cgi.render.product-scene"),
    (r"\b(?:setup\s+--apply|venv|render\s+venv|install\s+(?:cad|build123d|bpy))\b", "sys.env.setup"),
    (r"\b(?:hil\b|hardware-in-the-loop|renode|wokwi|probe-?rs|pyocd|sigrok|flash\w*)\b", "fw.hil.link"),
    (r"\b(?:battery\s+pack|c-?rate|peukert|voltage\s+sag|pybamm)\b", "pwr.battery.sizing"),
    (r"\b(?:buck(?:\s+converter)?|inductor\s+sat\w*|output\s+ripple|switching\s+loss)\b", "pwr.dcdc.buck-sizing"),
    (r"\b(?:darcy-?weisbach|pressure\s+drop|pipe\s+flow|duct\s+flow|reynolds|coolprop)\b", "sim.thermo.duct-flow"),
    (r"\b(?:heatsink|fin\s+array|fin\s+efficiency|nusselt)\b", "sim.thermo.heatsink"),
    (r"\b(?:abcd\s+ray|ray[- ]transfer|efl\b|bfl\b|optiland|rayoptics)\b", "opt.ray.abcd-trace"),
    (r"\b(?:fov\b|focal\s+length|airy\s+disk|diffraction\s+limit|depth\s+of\s+field|mm/px)\b", "opt.imaging.budget"),
    (r"\b(?:spc\b|cpk\b|dpmo|western\s+electric)\b", "met.spc.capability"),
    (r"\b(?:iso\s*286|h[5-9]/[a-z]{1,2}\d|clearance\s+fit|interference\s+fit|shaft\s+fit)\b", "met.iso286.fit"),
    (r"\b(?:flatness|gd&t|cmm\s+points|open3d)\b", "met.gdt.flatness"),
    (r"\b(?:verilog|systemverilog|rtl\b|fpga|yosys|verilator|cocotb|openlane|inferred\s+latch)\b", "hdl.rtl.static-audit"),
    (r"\b(?:constraint\s+propagation|selective\s+revalidation|change[- ]impact|product\s+composition)\b", "sys.compose.propagate"),
    (r"\b(?:pareto|mdo|latin\s+hypercube|sensitivity\s+analysis|design[- ]space\s+exploration|openmdao|pymoo|salib)\b", "sim.mdo.optimize"),
    (r"\b(?:trade\s+study|topsis)\b", "sim.mdo.trade-study"),
]


def _estimate_file_tokens(rel_path):
    p = REPO_ROOT / rel_path
    if not p.is_file():
        return 0
    words = len(p.read_text(encoding="utf-8", errors="replace").split())
    return int(round(words * 1.35))


def compute_full_repo_context_tokens():
    """Measure total tokens if an agent naively loaded all 11 SKILL.md files + all references/*.md."""
    total = 0
    files = []
    for skill in ("engineer-anything", *DISCIPLINE_TO_SKILL.values()):
        rel = f"{skill}/SKILL.md"
        t = _estimate_file_tokens(rel)
        total += t
        files.append((rel, t))
    for ref in sorted((SKILL_DIR / "references").glob("*.md")):
        rel = ref.relative_to(REPO_ROOT).as_posix()
        t = _estimate_file_tokens(rel)
        total += t
        files.append((rel, t))
    return total, files


def route_request(prompt, env=None, probe_env=False, budget_tokens=None):
    """Context-aware bilingual routing with progressive disclosure and fallback resolution."""
    low = prompt.lower()
    scores = {}
    matched_signals = {}

    for skill, rules in SKILL_SIGNAL_RULES.items():
        score = 0.0
        hits = []
        for pattern, weight in rules:
            if re.search(pattern, low):
                score += weight
                hits.append(pattern)
        if score > 0:
            scores[skill] = score
            matched_signals[skill] = hits

    for pattern, skill, boost in CONTEXT_BOOSTERS:
        if skill in scores and re.search(pattern, low):
            scores[skill] += boost

    # Select skills meeting threshold (>= 2.0), suppressing weak incidental hits
    # when strong primary domains exist (e.g. "ESP32 sensor PCB" -> esp32=1.5 < 2.0)
    active_skills = [
        skill for skill, sc in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        if sc >= 2.0
    ]

    # If a prompt clearly asks for a simulation check on an existing part ("aluminum bracket"),
    # avoid activating parametric-cad unless design/generation/modeling is also requested.
    if "engineering-simulation" in active_skills and "parametric-cad" in active_skills:
        sim_only_verbs = re.search(r"\b(?:run\s+a|check\s+on|analyze|simulate|verify)\b", low)
        cad_verbs = re.search(r"\b(?:design|create|model|generate|build|konstruiere|erstelle|parametric|cad|step|drawing|enclosure|gehäuse)\b", low)
        if sim_only_verbs and not cad_verbs and scores.get("parametric-cad", 0) < 3.0:
            active_skills.remove("parametric-cad")

    # A presentation request ("bessere Renderings von meiner Halterung") is studio work on an existing
    # part; drop parametric-cad unless modelling/editing of the geometry is also requested.
    if "cgi-3d-assets" in active_skills and "parametric-cad" in active_skills:
        presentation = re.search(r"\b(?:renderings?|explosionsansicht\w*|exploded\s+views?|produktbild\w*|product\s+(?:shots?|images?|renders?|renderings?))\b", low)
        geometry_edit = re.search(r"\b(?:design|model\w*|parametric|cad|step|stl|konstruiere|improve|verbesser\w*|rebuild|modify|ändere)\b", low)
        if presentation and not geometry_edit:
            active_skills.remove("parametric-cad")

    active_disciplines = [SKILL_TO_DISCIPLINE[s] for s in active_skills if s in SKILL_TO_DISCIPLINE]

    # Detect engineering regimes
    regimes = [r for r, pat in REGIME_PATTERNS.items() if re.search(pat, low)]

    # Build ordered capability execution plan
    reg = load_registry()
    cap_map = {c["id"]: c for c in reg["capabilities"]}
    selected_cap_ids = []

    def add_cap(cid):
        if cid in cap_map and cid not in selected_cap_ids:
            selected_cap_ids.append(cid)

    # First: explicit high-signal capability triggers
    for pat, cid in SPECIFIC_CAPABILITY_TRIGGERS:
        if re.search(pat, low):
            add_cap(cid)

    # Second: cross-disciplinary ICD coupling check when >= 2 disciplines interact
    cross_disciplinary = len(active_disciplines) >= 2
    if cross_disciplinary:
        add_cap("sys.icd.validate")

    # Third: primary capabilities for each active skill (respecting regime specificity)
    for skill in active_skills:
        for cid in SKILL_PRIMARY_CAPABILITIES.get(skill, []):
            # Don't load SLA audit for FDM-only prompts and vice-versa
            if cid == "am.sla.audit" and "am:fdm" in regimes and "am:sla" not in regimes:
                continue
            if cid in ("am.fdm.slice", "am.fdm.gcode-audit") and "am:sla" in regimes and "am:fdm" not in regimes:
                continue
            add_cap(cid)

    # Always include 22-gate validator for complete engineering projects
    if active_skills:
        add_cap("sys.gates.validate")

    # Resolve progressive disclosure bundle (minimal skills + references)
    load_skills = ["engineer-anything/SKILL.md"] + [f"{s}/SKILL.md" for s in active_skills]
    load_refs = []
    for cid in selected_cap_ids:
        for ref in cap_map[cid].get("load_refs", []):
            if ref not in load_refs:
                load_refs.append(ref)

    # Optional token budget trimming (drop lowest-priority secondary refs first)
    skill_tokens = sum(_estimate_file_tokens(p) for p in load_skills)
    ref_tokens_map = [(r, _estimate_file_tokens(r)) for r in load_refs]
    if budget_tokens is not None:
        kept_refs = []
        running = skill_tokens
        for r, t in ref_tokens_map:
            if running + t <= budget_tokens:
                kept_refs.append(r)
                running += t
        load_refs = kept_refs
        ref_tokens = running - skill_tokens
    else:
        ref_tokens = sum(t for _, t in ref_tokens_map)

    selected_tokens = skill_tokens + ref_tokens
    full_tokens, _ = compute_full_repo_context_tokens()
    token_savings_pct = round((1.0 - (selected_tokens / max(full_tokens, 1))) * 100.0, 2)

    resolved_plan = []
    if env is None and probe_env:
        env = detect_environment(use_cache=True, check_docker=True)

    for cid in selected_cap_ids:
        cap = cap_map[cid]
        entry = {
            "id": cid,
            "name": cap["name"],
            "discipline": cap["discipline"],
            "entrypoint": cap["entrypoint"],
            "trust_tier": cap["trust_tier"],
            "side_effect_level": cap["side_effect_level"],
            "requires_authorization": cap["requires_authorization"],
            "gates_evidenced": cap["gates_evidenced"],
        }
        if env is not None:
            entry["resolution"] = resolve_with_fallback(cid, cap_map, env)
        resolved_plan.append(entry)

    return {
        "prompt": prompt,
        "active_skills": active_skills,
        "active_disciplines": active_disciplines,
        "cross_disciplinary": cross_disciplinary,
        "regimes": regimes,
        "skill_scores": {k: round(v, 2) for k, v in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))},
        "capabilities": resolved_plan,
        "progressive_disclosure": {
            "skills_to_load": load_skills,
            "references_to_load": load_refs,
            "estimated_tokens": selected_tokens,
            "full_repo_tokens": full_tokens,
            "token_savings_pct": token_savings_pct,
        },
    }


def query_capabilities(discipline=None, kind=None, trust=None, gate=None, available_only=False, env=None):
    """Query the Capability Registry with optional filters and host availability."""
    reg = load_registry()
    cap_map = {c["id"]: c for c in reg["capabilities"]}
    if available_only and env is None:
        env = detect_environment(use_cache=True, check_docker=True)

    rows = []
    for c in reg["capabilities"]:
        if discipline and c["discipline"] != discipline and discipline not in c.get("secondary_disciplines", []):
            continue
        if kind and c["kind"] != kind:
            continue
        if trust and c["trust_tier"] != trust:
            continue
        if gate and gate not in c.get("gates_evidenced", []):
            continue
        item = dict(c)
        if env is not None:
            res = resolve_with_fallback(c["id"], cap_map, env)
            item["availability"] = res
            if available_only and res["selected_id"] is None:
                continue
        rows.append(item)
    return {"count": len(rows), "capabilities": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate-registry", help="Validate capabilities.json cross-referential integrity")

    p_list = sub.add_parser("list", help="Query registered engineering capabilities")
    p_list.add_argument("--discipline", choices=DISCIPLINES)
    p_list.add_argument("--kind", choices=("native-module", "cli-adapter", "external-tool", "mcp-optional", "reference-block"))
    p_list.add_argument("--trust", choices=TRUST_TIERS)
    p_list.add_argument("--gate", choices=sorted(GATES))
    p_list.add_argument("--available-only", action="store_true")
    p_list.add_argument("--probe-env", action="store_true")

    p_route = sub.add_parser("route", help="Route a user prompt to skills, regimes, capabilities, and progressive-disclosure bundle")
    p_route.add_argument("prompt")
    p_route.add_argument("--probe-env", action="store_true")
    p_route.add_argument("--budget-tokens", type=int)

    p_env = sub.add_parser("env", help="Inspect detected Python environments, binaries, and Docker images")
    p_env.add_argument("--no-docker", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "validate-registry":
            res = validate_registry()
            print(json.dumps(res, indent=2))
            if not res["valid"]:
                raise SystemExit(2)
        elif args.command == "list":
            env = detect_environment() if (args.probe_env or args.available_only) else None
            res = query_capabilities(args.discipline, args.kind, args.trust, args.gate, args.available_only, env)
            print(json.dumps(res, indent=2))
        elif args.command == "route":
            res = route_request(args.prompt, probe_env=args.probe_env, budget_tokens=args.budget_tokens)
            print(json.dumps(res, indent=2))
        elif args.command == "env":
            res = detect_environment(use_cache=False, check_docker=not args.no_docker)
            print(json.dumps(res, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"capability_runtime: {exc}\n")


if __name__ == "__main__":
    main()

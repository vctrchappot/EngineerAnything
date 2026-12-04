#!/usr/bin/env python3
"""EngineerAnything CLI: scaffolding, discovery, diagnostics, sync, validation, cost accounting & manifests."""
import argparse
import glob
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cad_env  # noqa: E402  (stdlib-only sibling module)
import fdm_rules  # noqa: E402  (stdlib-only sibling module)
import package as print_package  # noqa: E402  (stdlib-only sibling module)

SKILL = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL.parent
ASSETS = SKILL / "assets"
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import capability_runtime as cap_rt  # noqa: E402
import compose_runtime as comp_rt  # noqa: E402
import mdo_optimizer as mdo_opt  # noqa: E402

GATES = (
    "requirements", "architecture",
    "geometry", "dimensions", "assembly", "material",
    "asset",
    "fdm", "resin", "subtractive",
    "electrical", "integrity", "firmware",
    "software", "simulation", "safety",
    "manufacturing", "availability", "cost",
    "reproducibility", "physical", "production",
)
LEVELS = ("draft", "digital", "prototype", "physical", "production")
PROMOTION = {
    "manufacturing": 2, "availability": 2, "cost": 2,
    "physical": 3, "production": 4,
}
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
DISCIPLINE_GATES = {
    "mechanical-cad": {"geometry", "dimensions", "material", "assembly"},
    "cgi-3d-assets": {"geometry", "asset"},
    "additive-manufacturing": {"geometry", "dimensions", "material"},
    "subtractive-manufacturing": {"geometry", "dimensions", "material", "subtractive"},
    "pcb-electronics": {"electrical", "integrity"},
    "embedded-firmware": {"firmware"},
    "software-interfaces": {"software"},
    "engineering-simulation": {"simulation"},
    "robotics-mechatronics": {"geometry", "dimensions", "assembly", "electrical", "firmware", "simulation", "safety"},
    "systems-industrial-design": {"requirements", "architecture", "safety"},
}
DOMAIN_PRESETS = {
    "mechanical": (["mechanical-cad"], True),
    "electronic": (["pcb-electronics"], True),
    "hybrid": (["mechanical-cad", "pcb-electronics"], True),
    "cgi": (["cgi-3d-assets"], False),
    "subtractive": (["mechanical-cad", "subtractive-manufacturing"], True),
    "software": (["software-interfaces"], False),
    "simulation": (["engineering-simulation"], False),
    "robotics": (["mechanical-cad", "pcb-electronics", "embedded-firmware", "robotics-mechatronics", "engineering-simulation"], True),
    "full-product": (["mechanical-cad", "pcb-electronics", "embedded-firmware", "software-interfaces", "systems-industrial-design"], True),
}
ALLOWED_PROCESSES = {"fdm", "resin", "subtractive", "pcb", "other"}
CLIENTS = {
    "codex": ".agents/skills",
    "claude": ".claude/skills",
    "cursor": ".cursor/skills",
    "gemini": ".gemini/skills",
    "antigravity": ".agents/skills",
    "t3-code": ".agents/skills",
    "compatible": ".agents/skills",
}
PROJECT_COPY_FILES = (
    "validation.json", "cost.json", "test-plan.md",
    "interfaces.json", "assembly.md", "bom.csv", "changelog.md",
)
DISCIPLINE_CAPABILITIES = {
    "mechanical-cad": ("cad", "mesh-check"),
    "cgi-3d-assets": ("mesh-check", "gltf"),
    "additive-manufacturing": ("mesh-check", "slice"),
    "subtractive-manufacturing": ("dxf",),
    "pcb-electronics": ("schematic", "pcb", "erc", "drc", "gerber"),
    "embedded-firmware": ("c-compiler",),
    "software-interfaces": ("javascript",),
    "engineering-simulation": ("scientific-python", "fea"),
}
REQUIREMENTS_CAD = SKILL / "requirements-cad.txt"
SETUP_PROFILES = {
    "cad": ("build123d", "trimesh", "matplotlib", "pygltflib", "ezdxf", "numpy", "scipy", "shapely", "networkx", "pillow"),
    "sim": ("numpy", "scipy", "gmsh", "pyamg", "trimesh", "shapely", "networkx", "matplotlib", "pillow"),
    "all": None,
    "render": "render",     # separate venv: Python 3.11 + bpy (Blender as a module), see cad_env.RENDER_*
}
IMPORT_NAMES = {"pillow": "PIL"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(dump(value))


def absolute_artifact(root, value):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Invalid project-relative artifact {value!r}")
    candidate = root / path
    if any(
        parent.is_symlink()
        for parent in (candidate, *candidate.parents)
        if parent != root and root in parent.parents
    ):
        raise ValueError(f"Symlink in artifact {value!r}")
    if not candidate.is_file() or candidate.stat().st_size == 0:
        raise ValueError(f"Missing or empty artifact {value!r}")
    return candidate


def hash_tree(root, exclude=None):
    files = {}
    for path in sorted(root.rglob("*")):
        if path == exclude or ".git" in path.relative_to(root).parts:
            continue
        if path.is_symlink():
            raise ValueError(f"Release contains a symlink: {path}")
        if path.is_file():
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            files[path.relative_to(root).as_posix()] = digest.hexdigest()
    return files


def resolve_disciplines(project):
    if "disciplines" in project and project["disciplines"]:
        discs = list(project["disciplines"])
        unknown = set(discs) - set(DISCIPLINES)
        if unknown:
            raise ValueError(f"Unknown discipline(s): {sorted(unknown)}")
        return discs
    domain = project.get("domain")
    if domain not in DOMAIN_PRESETS:
        raise ValueError(f"Unknown domain {domain!r} and no disciplines specified")
    return list(DOMAIN_PRESETS[domain][0])


def validate(root):
    project = load(root / "requirements" / "product.json")
    record = load(root / "validation.json")
    level = LEVELS.index(record["state"])
    if not project["revision"].strip() or project["revision"] != record["revision"]:
        raise ValueError("Project and validation revisions must match")

    disciplines = resolve_disciplines(project)
    physical_deliverable = project.get("physical_deliverable", True)
    if type(physical_deliverable) is not bool:
        raise ValueError("physical_deliverable must be boolean")

    required = {"requirements", "architecture", "reproducibility", "safety", "production"}
    for disc in disciplines:
        required |= DISCIPLINE_GATES[disc]
    if physical_deliverable:
        required |= {"manufacturing", "availability", "cost", "physical"}

    processes = set(project.get("processes", []))
    if processes - ALLOWED_PROCESSES:
        raise ValueError(f"Unknown manufacturing process(es): {sorted(processes - ALLOWED_PROCESSES)}")
    required |= processes & {"fdm", "resin", "subtractive"}
    if project.get("firmware"):
        required.add("firmware")

    def check(item, label, due, applicable=True):
        state = item["status"]
        if state not in {"pass", "fail", "pending", "na"}:
            raise ValueError(f"{label}: invalid status {state}")
        if state == "na" and (applicable or not item.get("notes", "").strip()):
            raise ValueError(f"{label}: applicability or rationale missing")
        if level and level >= due and applicable and state != "pass":
            raise ValueError(f"{label}: {state} blocks {record['state']}")
        if state == "pass":
            for field in ("method", "result", "date"):
                if not item.get(field, "").strip():
                    raise ValueError(f"{label}: missing {field}")
            if not item.get("artifacts") or not isinstance(item["artifacts"], list):
                raise ValueError(f"{label}: missing evidence artifacts")
            for path in item["artifacts"]:
                absolute_artifact(root, path)

    requirements = project["requirements"]
    ids = [item["id"] for item in requirements]
    if not ids or len(ids) != len(set(ids)) or set(ids) != set(record["requirements"]):
        raise ValueError("Requirement evidence must match unique requirement IDs")
    for item in requirements:
        for key in ("id", "statement", "criterion", "method", "source"):
            if not item[key].strip():
                raise ValueError(f"Missing requirement {key}")
        if type(item["critical"]) is not bool or item["stage"] not in LEVELS[1:]:
            raise ValueError(f"Invalid release classification for {item['id']}")
        due = LEVELS.index(item["stage"]) if item["critical"] else 5
        check(record["requirements"][item["id"]], item["id"], due)

    if set(record["gates"]) != set(GATES):
        missing = sorted(set(GATES) - set(record["gates"]))
        extra = sorted(set(record["gates"]) - set(GATES))
        raise ValueError(f"Validation gates mismatch (missing={missing}, extra={extra})")
    for gate, item in record["gates"].items():
        check(item, gate, PROMOTION.get(gate, 1), gate in required or item["status"] != "na")

    if level >= 2 and physical_deliverable:
        absolute_artifact(root, record["physical_test_plan"])
    result = {
        "revision": record["revision"],
        "state": record["state"],
        "disciplines": disciplines,
        "physical_deliverable": physical_deliverable,
        "structural_check": "pass",
    }
    fdm = fdm_gate(root, record)
    if fdm is not None:
        result["fdm"] = fdm
        if fdm["failures"]:
            result["gate_failures"] = [{"gate": "fdm", "reason": msg} for msg in fdm["failures"]]
    return result


DEFAULT_PRINT_PARTS = ("exports/**/*.stl", "1_print_STL/**/*.stl", "deliverables/**/1_print_STL/*.stl")


def fdm_gate(root, record=None):
    """Build-volume check of every print part against interfaces.json -> fabrication.fdm (stdlib)."""
    interfaces = root / "interfaces.json"
    if not interfaces.is_file():
        return None
    fdm = load(interfaces).get("fabrication", {}).get("fdm")
    if not fdm:
        return None
    prof = fdm_rules.validate_fdm_profile(fdm)
    patterns = fdm.get("parts") or DEFAULT_PRINT_PARTS
    files = sorted({p for pat in patterns for p in root.glob(pat) if p.is_file()})
    rows, failures = [], []
    for path in files:
        rel = path.relative_to(root).as_posix()
        fit = fdm_rules.fit_in_bed(fdm_rules.read_stl_points(path), prof["bed_mm"])
        rows.append({"part": rel, **fit})
        if not fit["fits"]:
            failures.append(f"{rel} does not fit the build volume {prof['bed_mm']} mm "
                            f"(best footprint {fit['footprint_mm']} mm at {fit['rotation_deg']} deg, "
                            f"height {fit['height_mm']} mm); split it (split.py) or re-orient")
    gate = (record or {}).get("gates", {}).get("fdm", {})
    if failures and gate.get("status") == "pass":
        failures.append("validation.json marks the fdm gate as pass although a print part does not fit")
    return {"profile": {k: prof[k] for k in ("bed_mm", "nozzle_mm", "line_width_mm", "layer_mm", "material",
                                             "max_bridge_mm", "overhang_deg")},
            "confirmed": bool(fdm.get("confirmed", False)), "parts": rows, "failures": failures,
            "status": "fail" if failures else ("pass" if rows else "no-parts")}


def money(value):
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise ValueError("Amounts must be finite and nonnegative")
    return result


def count(value, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError(f"Expected integer quantity >= {minimum}, got {value!r}")
    return value


def cost(data):
    if not data["lines"] or len(data["currency"]) != 3:
        raise ValueError("Supply currency and payable cost lines")
    units = count(data["requested_units"])
    total = Decimal(0)
    complete = True
    rows = []
    for row in data["lines"]:
        needed = max(count(row["needed"]), count(row.get("minimum", 1)))
        pack = count(row.get("pack", 1))
        quantity = ((needed + pack - 1) // pack) * pack
        tiers = [(count(t["minimum"]), money(t["unit_price"])) for t in row["tiers"]]
        if len({minimum for minimum, _ in tiers}) != len(tiers):
            raise ValueError("Duplicate tier quantity")
        tier = max((t for t in tiers if t[0] <= quantity), default=None)
        if tier is None:
            complete = False
            subtotal = None
        else:
            if not row["source"].strip() or not row["as_of"].strip():
                raise ValueError("Prices require a source and an observation date")
            subtotal = tier[1] * quantity
            total += subtotal
        rows.append({
            "item": row["item"],
            "purchase_quantity": quantity,
            "subtotal": str(subtotal) if subtotal is not None else None,
        })
    budget = data.get("budget")
    return {
        "currency": data["currency"],
        "requested_units": units,
        "lines": rows,
        "known_subtotal": str(total),
        "landed_total": str(total) if complete else None,
        "budget_met": total <= money(budget) if complete and budget is not None else None,
    }


def python_environment(python=None):
    """Resolve the CAD interpreter and read every registry distribution from it (one subprocess)."""
    registry = load(ASSETS / "tools.json")
    names = sorted({t["distribution"] for t in registry["tools"] if t.get("distribution")})
    resolved = cad_env.resolve_cad_python(("build123d",)) if python is None else {
        "python": python, "source": "explicit", "candidates": []}
    remote = cad_env.query_distributions(resolved["python"], names)
    local = {}
    for name in names:
        try:
            local[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            local[name] = None
    return {**resolved, "python_version": remote["python_version"], "error": remote["error"],
            "versions": remote["versions"], "running_versions": local}


def discover(capability, probe, env=None):
    registry = load(ASSETS / "tools.json")
    env = env or python_environment()
    rt_env = cap_rt.detect_environment(use_cache=True, check_docker=False)
    for tool in registry["tools"]:
        if capability and capability not in tool["capabilities"]:
            continue
        command = tool["probe"]
        executable = None
        if command:
            candidates = [command[0]]
            for pattern in tool.get("paths", []):
                candidates.extend(sorted(glob.glob(pattern), reverse=True) if "*" in pattern else [pattern])
            executable = next(
                (path for name in candidates
                 if (path := shutil.which(name)) or (Path(name).is_file() and os.access(name, os.X_OK) and (path := name))),
                None,
            )
        local_version, python_env = None, None
        if tool.get("distribution"):
            dist = tool["distribution"]
            if env["versions"].get(dist):
                local_version, python_env = env["versions"][dist], env["python"]
            elif dist in rt_env["packages"]:
                local_version = rt_env["packages"][dist]["version"]
                python_env = rt_env["packages"][dist]["python"]
            elif env["running_versions"].get(dist):
                local_version, python_env = env["running_versions"][dist], sys.executable
        result = {
            "id": tool["id"],
            "capabilities": tool["capabilities"],
            "executable": executable,
            "python_version": local_version,
            "python_env": python_env,
            "documented": tool["source_status"],
            "validated_environments": len(tool.get("validated", [])),
            "rank": tool["rank"],
            "local_status": "detected" if executable or local_version else "unobserved",
            "installation": tool["installation"],
            "download_url": tool.get("download_url") or tool.get("source"),
            "package_managers": tool.get("package_managers", {}),
        }
        if probe and executable and command:
            try:
                with tempfile.TemporaryDirectory(prefix="engineer-probe-") as temp:
                    env = {**os.environ, "XDG_CONFIG_HOME": temp, "XDG_CACHE_HOME": temp}
                    check = subprocess.run(
                        [executable, *command[1:]], cwd=temp, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        timeout=15, text=True, errors="replace",
                    )
                result.update(probe_exit=check.returncode, probe_output=check.stdout[:1500])
            except (OSError, subprocess.TimeoutExpired) as exc:
                result["probe_error"] = str(exc)
        yield result


def doctor(probe=False):
    env = python_environment()
    rows = list(discover(None, probe, env))
    detected_by_cap = {}
    for row in rows:
        if row["local_status"] == "detected":
            for cap in row["capabilities"]:
                detected_by_cap.setdefault(cap, []).append(row["id"])
    runtimes = {}
    for name in ("python3", "python", "uv", "docker", "git", "cmake", "clang", "node", "cargo", "gmsh"):
        runtimes[name] = shutil.which(name)
    docker_image_ready = False
    if runtimes["docker"]:
        try:
            check = subprocess.run(
                [runtimes["docker"], "image", "inspect", "hardware-engineering-bench:debian13"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
            )
            docker_image_ready = check.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            docker_image_ready = False

    readiness = {}
    for disc, required_caps in DISCIPLINE_CAPABILITIES.items():
        present = {cap: detected_by_cap[cap] for cap in required_caps if cap in detected_by_cap}
        missing = [cap for cap in required_caps if cap not in detected_by_cap]
        readiness[disc] = {
            "host_ready": len(missing) == 0,
            "present_capabilities": present,
            "missing_capabilities": missing,
        }

    recommendations = []
    render = cad_env.resolve_render_python()
    render_env = {"python": render["python"], "source": render["source"], "bpy": None,
                  "candidates": render["candidates"]}
    if render["python"]:
        info = cad_env.query_distributions(render["python"], ["bpy"])
        render_env.update(bpy=info["versions"].get("bpy"), python_version=info["python_version"])
    setup_cmd = f"python {Path(__file__).resolve()} setup --apply"
    if not render["python"]:
        recommendations.append("Product renderings (blender_studio.py --scene): create the bpy render venv: "
                               f"python {Path(__file__).resolve()} setup --profile render --apply")
    if not detected_by_cap.get("cad") or not detected_by_cap.get("fea"):
        recommendations.append(f"Create the pinned Python {cad_env.CAD_PYTHON_VERSION} CAD/simulation venv: {setup_cmd}")
    py_ver = env["python_version"] or ""
    if not env["versions"].get("build123d") and tuple(int(p) for p in py_ver.split(".")[:2] if p.isdigit()) >= (3, 13):
        recommendations.append(
            f"Resolved interpreter is Python {py_ver}; build123d/OCP ships no wheels for Python >= 3.13. "
            f"Use a Python {cad_env.CAD_PYTHON_VERSION} venv ({setup_cmd}).")
    if not detected_by_cap.get("pcb"):
        recommendations.append("Install KiCad (kicad-cli) locally or build engineer-anything/benchmarks/Dockerfile (hardware-engineering-bench:debian13)")
    if not detected_by_cap.get("slice"):
        recommendations.append("Install PrusaSlicer or OrcaSlicer locally, or use hardware-engineering-bench:debian13")

    cap_reg = cap_rt.load_registry()
    rt_env = cap_rt.detect_environment(use_cache=True, check_docker=False)
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "cad_python": {
            "python": env["python"], "source": env["source"], "python_version": env["python_version"],
            "error": env["error"], "candidates": env["candidates"],
        },
        "render_python": render_env,
        "python_environments_detected": list(rt_env["python_environments"].keys()),
        "runtimes": runtimes,
        "benchmark_docker_image_ready": docker_image_ready,
        "detected_tools": [row["id"] for row in rows if row["local_status"] == "detected"],
        "verified_in_registry": [row["id"] for row in rows if row["validated_environments"] > 0],
        "registered_capabilities_count": len(cap_reg["capabilities"]),
        "discipline_readiness": readiness,
        "recommendations": recommendations,
    }


def parse_requirements(path=REQUIREMENTS_CAD):
    """``{normalized_name: "name==version"}`` from a pinned requirements file."""
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "==" not in line:
            raise ValueError(f"Unpinned requirement in {path.name}: {line!r}")
        name = line.split("==", 1)[0].strip().lower()
        pins[name] = line
    return pins


def _base_python_command(version):
    """Interpreter command able to create a venv of ``version`` without uv (or None)."""
    if f"{sys.version_info[0]}.{sys.version_info[1]}" == version:
        return [sys.executable]
    if cad_env.is_windows() and shutil.which("py"):
        probe = subprocess.run(["py", f"-{version}", "-c", "pass"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if probe.returncode == 0:
            return ["py", f"-{version}"]
    exe = shutil.which(f"python{version}")
    return [exe] if exe else None


def setup_env(profile="all", apply=False, venv=None, python_version=None, use_uv=None):
    """Plan (dry-run) or create the pinned CAD/simulation venv (or the separate render venv) and verify it."""
    wanted = SETUP_PROFILES[profile]
    if wanted == "render":
        python_version = python_version or cad_env.RENDER_PYTHON_VERSION
        packages, names = list(cad_env.RENDER_PACKAGES), ["bpy"]
        default_dir = cad_env.default_render_venv()
    else:
        python_version = python_version or cad_env.CAD_PYTHON_VERSION
        default_dir = cad_env.default_venv()
    pins = parse_requirements()
    if wanted == "render":
        pass
    elif wanted is not None:
        missing = [n for n in wanted if n not in pins]
        if missing:
            raise ValueError(f"Profile {profile!r} needs unpinned packages: {missing}")
        packages = [pins[n] for n in wanted]
        names = list(wanted)
    else:
        packages, names = list(pins.values()), list(pins)
    venv_dir = Path(venv).expanduser().resolve() if venv else Path(str(default_dir))
    target = Path(str(cad_env.venv_python(venv_dir)))
    uv = shutil.which("uv") if use_uv is not False else None
    steps, notes = [], []
    existing = cad_env.query_distributions(target, []) if target.exists() else None
    if existing and existing["python_version"] and not existing["python_version"].startswith(python_version + "."):
        raise ValueError(
            f"{venv_dir} already holds Python {existing['python_version']} (need {python_version}); "
            "remove it or pass --venv to another directory")
    if uv:
        backend = "uv"
        if not existing:
            steps.append([uv, "venv", "--python", python_version, str(venv_dir)])
        steps.append([uv, "pip", "install", "--python", str(target), *packages])
    else:
        backend = "venv+pip"
        base = _base_python_command(python_version)
        if base is None and not existing:
            raise ValueError(
                f"Neither uv nor a Python {python_version} interpreter was found. Install uv "
                "(https://docs.astral.sh/uv/getting-started/installation/ - Windows: winget install astral-sh.uv) "
                f"or Python {python_version}, then rerun setup.")
        if not existing:
            steps.append([*base, "-m", "venv", str(venv_dir)])
        steps.append([str(target), "-m", "pip", "install", *packages])
    if cad_env.is_windows():
        notes.append("Windows: no OpenCASCADE system libraries needed; wheels bundle them.")
    else:
        notes.append("Linux: OpenCASCADE/gmsh wheels need libgl1 libglib2.0-0 libglu1-mesa libxcursor1 libxinerama1 libxft2 (apt).")
    if wanted == "render":
        notes = ["bpy wheels bundle Blender (~400 MB download); no system Blender needed. "
                 "Used by blender_studio.py --scene, which finds this venv on its own."]
    env_var = cad_env.RENDER_ENV_VAR if wanted == "render" else cad_env.ENV_VAR
    env_cmd = cad_env.env_var_command(target)
    if wanted == "render":
        env_cmd = env_cmd.replace(cad_env.ENV_VAR, cad_env.RENDER_ENV_VAR)
    result = {
        "profile": profile, "backend": backend, "venv": str(venv_dir), "python": str(target),
        "python_version_target": python_version, "packages": packages, "steps": steps,
        "applied": False, "env_var": env_var,
        "env_var_command": env_cmd,
        "env_var_note": "Optional: tools find the default venv automatically; set the variable for custom locations.",
        "notes": notes,
    }
    if not apply:
        return result
    log = []
    for cmd in steps:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        log.append({"command": cmd[:6] + (["..."] if len(cmd) > 6 else []), "exit": proc.returncode, "tail": proc.stdout[-800:]})
        if proc.returncode != 0:
            result.update(applied=True, log=log, verified=False)
            raise SetupError(result)
    imports = [IMPORT_NAMES.get(n, n) for n in names]
    probe = subprocess.run([str(target), "-c", "import " + ", ".join(imports)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    installed = cad_env.query_distributions(target, names)
    result.update(applied=True, log=log, verified=probe.returncode == 0, import_check=probe.stdout[-800:] or "ok",
                  installed=installed["versions"], python_version=installed["python_version"])
    if not result["verified"]:
        raise SetupError(result)
    return result


class SetupError(Exception):
    def __init__(self, result):
        super().__init__("setup failed")
        self.result = result


def available_skills(all_skills=False):
    if not all_skills:
        return [SKILL]
    skills = []
    for child in sorted(REPO_ROOT.iterdir()):
        if child.is_dir() and not child.name.startswith(".") and (child / "SKILL.md").is_file():
            skills.append(child)
    return skills or [SKILL]


def _is_dir_link(path):
    """Symlink, or a Windows directory junction (created when symlinks need admin rights)."""
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def _remove_link(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    else:
        os.rmdir(path)  # junction: removes the link only, never the target


def _link_dir(src, dst):
    """Directory symlink; on Windows without symlink privilege fall back to a junction."""
    try:
        dst.symlink_to(src, target_is_directory=True)
        return "symlink"
    except OSError:
        if not cad_env.is_windows():
            raise
        import _winapi
        _winapi.CreateJunction(str(src), str(dst))
        return "junction"


def _copy_skill(src, dst):
    if _is_dir_link(dst) or dst.is_file():
        _remove_link(dst)
    elif dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src, dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
    )


def install(workspace, client, apply, mode="symlink", all_skills=False, check=False):
    client_list = sorted(set(CLIENTS.values())) if client == "all" else [CLIENTS[client]]
    skills = available_skills(all_skills)
    actions = []
    for rel_dir in client_list:
        for skill_dir in skills:
            destination = workspace / rel_dir / skill_dir.name
            if check:
                if _is_dir_link(destination) and destination.resolve() == skill_dir.resolve():
                    status = "linked"
                elif destination.is_dir() and (destination / "SKILL.md").is_file():
                    status = "copied" if (destination / "SKILL.md").read_bytes() == (skill_dir / "SKILL.md").read_bytes() else "drifted"
                else:
                    status = "missing"
                actions.append({"skill": skill_dir.name, "destination": str(destination), "status": status})
                continue
            if not apply:
                actions.append({
                    "skill": skill_dir.name, "source": str(skill_dir),
                    "destination": str(destination), "mode": mode, "applied": False,
                })
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            applied_mode = mode
            if mode == "symlink":
                if _is_dir_link(destination) and destination.resolve() == skill_dir.resolve():
                    pass
                else:
                    if _is_dir_link(destination) or destination.is_file():
                        _remove_link(destination)
                    elif destination.exists():
                        raise FileExistsError(f"Refusing to overwrite non-symlink directory {destination}; use --mode copy")
                    applied_mode = _link_dir(skill_dir, destination)
            else:
                _copy_skill(skill_dir, destination)
            actions.append({
                "skill": skill_dir.name, "source": str(skill_dir),
                "destination": str(destination), "mode": applied_mode, "applied": True,
            })
    if len(actions) == 1 and not all_skills and client != "all" and not check:
        return actions[0]
    return {"workspace": str(workspace), "client": client, "actions": actions}


def init(root, domain=None, disciplines=None, physical_deliverable=None, fdm=None):
    if disciplines:
        disc_list = [d.strip() for d in disciplines.split(",") if d.strip()]
        unknown = set(disc_list) - set(DISCIPLINES)
        if unknown:
            raise ValueError(f"Unknown discipline(s): {sorted(unknown)}")
        preset_physical = bool(set(disc_list) - {"cgi-3d-assets", "software-interfaces", "engineering-simulation"})
        resolved_domain = domain or ("hybrid" if len(disc_list) > 1 else disc_list[0])
    else:
        if not domain or domain not in DOMAIN_PRESETS:
            raise ValueError(f"Provide --disciplines or a valid --domain ({sorted(DOMAIN_PRESETS)})")
        disc_list, preset_physical = DOMAIN_PRESETS[domain]
        resolved_domain = domain

    is_physical = preset_physical if physical_deliverable is None else physical_deliverable
    root.mkdir(parents=True, exist_ok=False)
    (root / "requirements").mkdir()
    project = load(ASSETS / "project" / "product.json")
    project["domain"] = resolved_domain
    project["disciplines"] = list(disc_list)
    project["physical_deliverable"] = is_physical
    project["firmware"] = "embedded-firmware" in disc_list
    if "additive-manufacturing" in disc_list and not project.get("processes"):
        project["processes"] = ["fdm"]
    save(root / "requirements" / "product.json", project)
    for name in PROJECT_COPY_FILES:
        src = ASSETS / "project" / name
        if src.is_file():
            shutil.copyfile(src, root / name)
    result = {
        "project": str(root),
        "domain": resolved_domain,
        "disciplines": list(disc_list),
        "physical_deliverable": is_physical,
    }
    given = {k: v for k, v in (fdm or {}).items() if v is not None}
    if "additive-manufacturing" in disc_list or given:
        profile = fdm_rules.validate_fdm_profile(given)
        profile["confirmed"] = "bed_mm" in given
        if not profile["confirmed"]:
            profile["note"] = ("Defaults: ask the user for the printer (build volume, nozzle) and material, then "
                               "set confirmed=true")
        interfaces = load(root / "interfaces.json")
        interfaces.setdefault("fabrication", {})["fdm"] = profile
        (root / "interfaces.json").write_text(dump(interfaces), encoding="utf-8")
        result["fdm"] = profile
    return result


def find_slicer():
    """Executable of the first detected PrusaSlicer (preferred, INI profiles) or OrcaSlicer."""
    stub = {"versions": {}, "running_versions": {}, "python": None}
    rows = {row["id"]: row["executable"] for row in discover("slice", False, stub) if row["executable"]}
    return rows.get("prusaslicer") or rows.get("orcaslicer")


def package(root, out=None, lang="en", parts=None, step=None, source=None, walls=None, infill=0.25,
            assumptions=None, slice_parts=False):
    """Print-ready package (1_print_STL / 2_CAD_STEP / 3_source / README) -- see scripts/package.py."""
    import checks
    return print_package.build_package(root, out, lang, parts, step, source, walls, infill,
                                       assumptions=assumptions, slicer=find_slicer() if slice_parts else None,
                                       slice_parts=slice_parts, gcode_audit=checks.gcode_audit)


def query_resources(category=None, discipline=None, fmt=None, search=None):
    data = load(ASSETS / "resources.json")
    rows = []
    q = search.lower() if search else None
    fmt_l = fmt.lower() if fmt else None
    for r in data["resources"]:
        if category and r["category"] != category:
            continue
        if discipline and discipline not in r["disciplines"]:
            continue
        if fmt_l and not any(fmt_l in f.lower() for f in r["formats"]):
            continue
        if q:
            hay = " ".join([r["id"], r["name"], r["best_for"], r["notes"], " ".join(r["formats"])]).lower()
            if q not in hay:
                continue
        rows.append(r)
    return {"count": len(rows), "resources": rows}


def query_producers(process=None, region=None, api_only=False):
    data = load(ASSETS / "producers.json")
    rows = []
    reg_l = region.lower() if region else None
    for prod in data["producers"]:
        if process and process not in prod["processes"]:
            continue
        if reg_l and not any(reg_l in r.lower() for r in prod["regions"]):
            continue
        if api_only and not prod.get("api_url"):
            continue
        rows.append(prod)
    return {"count": len(rows), "producers": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    discovery = commands.add_parser("discover", help="Discover tools by capability")
    discovery.add_argument("--capability")
    discovery.add_argument("--probe", action="store_true", help="Execute registered local version/help probes")

    diag = commands.add_parser("doctor", help="Run safe environment diagnostics and readiness checks")
    diag.add_argument("--probe", action="store_true", help="Execute registered local version/help probes")

    setup_cmd = commands.add_parser("setup", help="Create the pinned Python 3.12 CAD/simulation venv or, with "
                                    "--profile render, the Python 3.11 bpy render venv (dry-run by default)")
    setup_cmd.add_argument("--profile", choices=sorted(SETUP_PROFILES), default="all")
    setup_cmd.add_argument("--venv", help="Environment directory (default ~/.engineer-anything/venv, "
                           "render: ~/.engineer-anything/render-venv)")
    setup_cmd.add_argument("--python-version", help="Default 3.12 (render: 3.11)")
    setup_cmd.add_argument("--no-uv", action="store_true", help="Use venv + pip even if uv is installed")
    setup_cmd.add_argument("--apply", action="store_true", help="Create/update the environment (dry-run by default)")

    for cmd_name in ("install", "sync"):
        installer = commands.add_parser(cmd_name, help="Install or synchronize skills into agent workspaces")
        installer.add_argument("workspace", type=Path)
        installer.add_argument("--client", choices=[*CLIENTS, "all"], default="compatible")
        installer.add_argument("--mode", choices=("symlink", "copy"), default="symlink")
        installer.add_argument("--all-skills", action="store_true", help="Include all companion domain skills alongside engineer-anything")
        installer.add_argument("--check", action="store_true", help="Check installation status without modifying files")
        installer.add_argument("--apply", action="store_true", help="Apply changes (dry-run by default)")

    scaffold = commands.add_parser("init", help="Scaffold a new multi-discipline engineering project")
    scaffold.add_argument("root", type=Path)
    scaffold.add_argument("--domain", choices=sorted(DOMAIN_PRESETS), help="Preset project domain")
    scaffold.add_argument("--disciplines", help=f"Comma-separated active disciplines from: {', '.join(DISCIPLINES)}")
    scaffold.add_argument("--digital-only", action="store_true", help="Mark project as non-physical digital deliverable")
    fdm_args = scaffold.add_argument_group("FDM printer/material profile (interfaces.json -> fabrication.fdm)")
    fdm_args.add_argument("--bed", type=float, nargs=3, metavar=("X", "Y", "Z"), help="Build volume in mm")
    fdm_args.add_argument("--nozzle", type=float, help="Nozzle diameter (mm)")
    fdm_args.add_argument("--line-width", type=float, help="Extrusion line width (mm)")
    fdm_args.add_argument("--layer", type=float, help="Layer height (mm)")
    fdm_args.add_argument("--material", help="Material preset (assets/materials.json)")
    fdm_args.add_argument("--max-bridge", type=float, help="Longest acceptable bridge (mm)")
    fdm_args.add_argument("--overhang-deg", type=float, help="Overhang limit from vertical (deg)")

    for name in ("validate", "manifest", "verify"):
        command = commands.add_parser(name)
        command.add_argument("root", type=Path)
        if name == "manifest":
            command.add_argument("--output", required=True, type=Path)
        if name == "verify":
            command.add_argument("manifest", type=Path)

    pkg = commands.add_parser("package", help="Build the print-ready FDM package (STL, STEP, source, README)")
    pkg.add_argument("root", type=Path)
    pkg.add_argument("--out", type=Path, help="Output directory (default deliverables/<name>-v<revision>)")
    pkg.add_argument("--lang", choices=("de", "en"), default="en", help="README language")
    pkg.add_argument("--part", action="append", help="Glob(s) of print STLs (default fabrication.fdm.parts or exports/**/*.stl)")
    pkg.add_argument("--step", action="append", help="Glob(s) of STEP files (default exports/**/*.step)")
    pkg.add_argument("--source", action="append", help="Extra source globs for 3_source")
    pkg.add_argument("--walls", type=int, help="Perimeters (default max(min_wall_lines, 3))")
    pkg.add_argument("--infill", type=float, default=0.25, help="Infill fraction for settings and weight (0..1)")
    pkg.add_argument("--assumption", action="append", help="Open assumption to list in the README")
    pkg.add_argument("--slice", action="store_true", help="Slice with PrusaSlicer and audit the G-code")

    commands.add_parser("cost", help="Calculate landed procurement cost").add_argument("data", type=Path)

    res_cmd = commands.add_parser("resources", help="Query curated COTS CAD, EDA, CGI, AI-3D & standards resources")
    res_cmd.add_argument("--category", help="Filter by category (cots-cad, eda-libraries, cgi-assets, ai-3d-generation, standards-handbooks)")
    res_cmd.add_argument("--discipline", choices=DISCIPLINES, help="Filter by engineering discipline")
    res_cmd.add_argument("--format", dest="fmt", help="Filter by file format (e.g. STEP, KiCad, glTF, EXR, PDF)")
    res_cmd.add_argument("--search", help="Keyword filter across names, formats, and descriptions")

    prod_cmd = commands.add_parser("producers", help="Query manufacturing producers, fab houses, and component distributors")
    prod_cmd.add_argument("--process", help="Filter by process (pcb, pcba, cnc, laser-cut, sheet-metal, carbon-fiber, 3d-print-sla, 3d-print-sls, components, hardware-fasteners)")
    prod_cmd.add_argument("--region", help="Filter by region substring (e.g. EU, US, Global)")
    prod_cmd.add_argument("--api-only", action="store_true", help="Only list producers with documented API endpoints")

    cap_cmd = commands.add_parser("capabilities", help="Query the unified Capability Registry with optional host fallback resolution")
    cap_cmd.add_argument("--discipline", choices=DISCIPLINES, help="Filter by engineering discipline")
    cap_cmd.add_argument("--kind", choices=("native-module", "cli-adapter", "external-tool", "mcp-optional", "reference-block"))
    cap_cmd.add_argument("--trust", choices=cap_rt.TRUST_TIERS)
    cap_cmd.add_argument("--gate", choices=sorted(GATES))
    cap_cmd.add_argument("--probe-env", action="store_true", help="Resolve host/venv/container availability and fallback chains")
    cap_cmd.add_argument("--available-only", action="store_true", help="Return only capabilities executable in the current environment (or via fallback)")

    route_cmd = commands.add_parser("route", help="Context-aware routing from user prompt to minimal skills, regimes, capabilities, and progressive-disclosure refs")
    route_cmd.add_argument("prompt", help="User engineering request (EN/DE)")
    route_cmd.add_argument("--probe-env", action="store_true", help="Resolve each planned capability against local host/venv/Docker tools and fallbacks")
    route_cmd.add_argument("--budget-tokens", type=int, help="Optional token budget ceiling for progressive-disclosure references")

    comp_cmd = commands.add_parser("compose", help="Run cross-disciplinary product composition, constraint propagation & selective revalidation")
    comp_cmd.add_argument("composition", type=Path, help="Path to product-composition-v1 JSON")
    comp_cmd.add_argument("--set", dest="overrides", action="append", default=[], help="Override parameter as key=value")
    comp_cmd.add_argument("--changed", action="append", default=[], help="Parameter(s) modified for selective revalidation")
    comp_cmd.add_argument("--impact-only", action="store_true", help="Compute transitive change-impact cone without running stages")

    opt_cmd = commands.add_parser("optimize", help="Run Multidisciplinary Design Optimization (LHS DoE, Pareto front, TOPSIS, sensitivity)")
    opt_cmd.add_argument("problem", type=Path, help="Path to MDO problem JSON (or trade-study JSON with --trade-study)")
    opt_cmd.add_argument("--trade-study", action="store_true", help="Run weighted TOPSIS trade study across discrete architectures")

    args = parser.parse_args()
    try:
        if args.command == "discover":
            rows = list(discover(args.capability, args.probe))
            if not rows:
                raise ValueError(f"Unknown capability {args.capability!r}")
            rows.sort(key=lambda row: (row["local_status"] != "detected", row["rank"]))
            result = {
                "os": platform.system(), "arch": platform.machine(),
                "python": platform.python_version(), "tools": rows,
            }
        elif args.command == "doctor":
            result = doctor(args.probe)
        elif args.command == "setup":
            try:
                result = setup_env(args.profile, args.apply, args.venv, args.python_version,
                                   use_uv=False if args.no_uv else None)
            except SetupError as exc:
                print(dump(exc.result), end="")
                parser.exit(2, "engineer: setup failed; see log above\n")
        elif args.command in ("install", "sync"):
            result = install(
                args.workspace.resolve(), args.client, args.apply,
                mode=args.mode, all_skills=args.all_skills, check=args.check,
            )
        elif args.command == "init":
            result = init(
                args.root.resolve(),
                domain=args.domain,
                disciplines=args.disciplines,
                physical_deliverable=(False if args.digital_only else None),
                fdm={"bed_mm": args.bed, "nozzle_mm": args.nozzle, "line_width_mm": args.line_width,
                     "layer_mm": args.layer, "material": args.material, "max_bridge_mm": args.max_bridge,
                     "overhang_deg": args.overhang_deg},
            )
        elif args.command == "validate":
            result = validate(args.root.resolve())
        elif args.command == "package":
            if not 0.0 <= args.infill <= 1.0:
                raise ValueError("--infill is a fraction between 0 and 1")
            result = package(args.root, args.out, args.lang, args.part, args.step, args.source, args.walls,
                             args.infill, args.assumption, args.slice)
        elif args.command == "cost":
            result = cost(load(args.data))
        elif args.command == "resources":
            result = query_resources(args.category, args.discipline, args.fmt, args.search)
        elif args.command == "producers":
            result = query_producers(args.process, args.region, args.api_only)
        elif args.command == "capabilities":
            env = cap_rt.detect_environment() if (args.probe_env or args.available_only) else None
            result = cap_rt.query_capabilities(
                args.discipline, args.kind, args.trust, args.gate, args.available_only, env,
            )
        elif args.command == "route":
            result = cap_rt.route_request(
                args.prompt, probe_env=args.probe_env, budget_tokens=args.budget_tokens,
            )
        elif args.command == "compose":
            overrides = comp_rt._parse_overrides(args.overrides)
            result = comp_rt.run_composition(
                args.composition, overrides=overrides, changed_params=args.changed, dry_run=args.impact_only,
            )
        elif args.command == "optimize":
            data = load(args.problem)
            result = mdo_opt.run_trade_study(data) if args.trade_study else mdo_opt.run_optimization(data)
        elif args.command == "manifest":
            result = {"sha256": hash_tree(args.root.resolve(), args.output.resolve())}
            if not result["sha256"]:
                raise ValueError("Release directory is empty")
            save(args.output, result)
        else:
            if load(args.manifest) != {"sha256": hash_tree(args.root.resolve(), args.manifest.resolve())}:
                raise ValueError("Manifest differs from current tree")
            result = {"manifest_check": "pass"}
        print(dump(result), end="")
        if isinstance(result, dict) and result.get("gate_failures"):
            parser.exit(2, "engineer: gate failed: " + "; ".join(f["gate"] + ": " + f["reason"]
                                                               for f in result["gate_failures"]) + "\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        parser.exit(1, f"engineer: {exc}\n")


if __name__ == "__main__":
    main()

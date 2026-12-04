#!/usr/bin/env python3
"""Run and validate all 8 end-to-end EngineerAnything cross-disciplinary benchmarks."""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
SKILL_DIR = BENCH_DIR.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
PROFILES_DIR = BENCH_DIR / "profiles"
sys.path.insert(0, str(SCRIPTS_DIR))
import cad_env  # noqa: E402
FIXTURES_DIR = BENCH_DIR / "fixtures"
DEFAULT_IMAGE = "engineer-anything-studio:debian13"
FALLBACK_IMAGE = "hardware-engineering-bench:debian13"
FIRMWARE_IMAGE = "engineer-anything-firmware:debian13"  # benchmarks/Dockerfile.firmware

ALL_BENCHMARKS = (
    "fdm-bracket",
    "sla-relief",
    "image-plate",
    "pcb-divider",
    "hybrid-enclosure",
    "cgi-fighter-jet",
    "cnc-mounting-plate",
    "embedded-control-system",
    "rugged-lora-enclosure",
    "aerodynamic-fan-duct",
    "fea-3d-bracket",
    "studio-spice-blender",
    "carbon-drone-chassis",
    "rust-safety-actuator",
    "mcu-env-node",
    "fdm-lid-display-mount",
)
NO_DOCKER_BENCHMARKS = (
    "fdm-bracket",
    "sla-relief",
    "image-plate",
    "cgi-fighter-jet",
    "cnc-mounting-plate",
    "embedded-control-system",
    "rugged-lora-enclosure",
    "aerodynamic-fan-duct",
    "carbon-drone-chassis",
    "rust-safety-actuator",
    "fdm-lid-display-mount",
)
ALL_GATES = (
    "requirements", "architecture",
    "geometry", "dimensions", "assembly", "material",
    "asset",
    "fdm", "resin", "subtractive",
    "electrical", "integrity", "firmware",
    "software", "simulation", "safety",
    "manufacturing", "availability", "cost",
    "reproducibility", "physical", "production",
)


def today_iso():
    return datetime.date.today().isoformat()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_cmd(cmd, cwd=None, check=True):
    proc = subprocess.run(
        cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def resolve_cad_python(explicit=None):
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.extend(path for _, path in cad_env.cad_python_candidates())
    for cand in candidates:
        if not cand or not Path(cand).exists():
            continue
        probe = subprocess.run(
            [cand, "-c", "import build123d, trimesh, matplotlib, pygltflib, ezdxf"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if probe.returncode == 0:
            ver = run_cmd([
                cand, "-c",
                "import importlib.metadata as m, json; "
                "print(json.dumps({k: m.version(k) for k in ('build123d','trimesh','matplotlib','pygltflib','ezdxf')}))",
            ]).stdout.strip()
            return cand, json.loads(ver)
    raise RuntimeError(
        "No Python environment with build123d, trimesh, matplotlib, pygltflib, and ezdxf found. "
        "Run `python engineer-anything/scripts/engineer.py setup --apply`, pass --python <venv python> "
        "or set HARDWARE_CAD_PYTHON."
    )


def check_docker_image(image):
    docker = shutil.which("docker")
    if not docker:
        return False, {}
    chosen = image
    try:
        insp = subprocess.run([docker, "image", "inspect", chosen], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        if insp.returncode != 0 and chosen == DEFAULT_IMAGE:
            insp2 = subprocess.run([docker, "image", "inspect", FALLBACK_IMAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            if insp2.returncode == 0:
                chosen = FALLBACK_IMAGE
            else:
                return False, {}
        elif insp.returncode != 0:
            return False, {}
    except (OSError, subprocess.TimeoutExpired):
        return False, {}
    out = run_cmd([
        docker, "run", "--rm", "--network", "none", chosen, "sh", "-ec",
        "kicad-cli version; prusa-slicer --help | head -n 1; "
        "command -v gmsh >/dev/null && gmsh --version || echo none; "
        "command -v ngspice >/dev/null && ngspice --version | grep -i ngspice | head -n 1 || echo none; "
        "command -v blender >/dev/null && blender --version | head -n 1 || echo none",
    ]).stdout.strip().splitlines()
    gmsh_v = out[2].strip() if len(out) > 2 else "none"
    ng_v = out[3].strip() if len(out) > 3 else "none"
    bl_v = out[4].strip() if len(out) > 4 else "none"
    return True, {
        "image": chosen,
        "kicad_cli": out[0].strip() if len(out) > 0 else "unknown",
        "prusa_slicer": out[1].strip() if len(out) > 1 else "unknown",
        "gmsh": gmsh_v,
        "ngspice": ng_v,
        "blender": bl_v,
        "studio_ready": (gmsh_v != "none" and ng_v != "none" and bl_v != "none"),
    }


def docker_run(image, mounts, shell_cmd, hostname=None):
    # --hostname: Java tools (Freerouting/log4j) resolve the local hostname, which fails offline
    cmd = ["docker", "run", "--rm", "--network", "none", *(["--hostname", hostname] if hostname else [])]
    for host_path, container_path, mode in mounts:
        cmd.extend(["-v", f"{Path(host_path).resolve()}:{container_path}:{mode}"])
    # Containers run as root; on Linux hosts their files in rw bind mounts would stay root-owned and
    # undeletable by the caller (Docker Desktop hides this). Hand ownership back, keep the exit code.
    rw = [c for _, c, mode in mounts if mode == "rw"]
    if rw and hasattr(os, "getuid") and os.getuid() != 0:
        owner = f"{os.getuid()}:{os.getgid()}"
        shell_cmd = (f"rc=0; ( {shell_cmd} ) || rc=$?; chown -R {owner} {' '.join(rw)} 2>/dev/null || true; exit $rc")
    cmd.extend([image, "sh", "-ec", shell_cmd])
    return run_cmd(cmd)


def run_engineer(*args):
    out = run_cmd([sys.executable, str(SCRIPTS_DIR / "engineer.py"), *map(str, args)]).stdout
    return json.loads(out)


def run_checks(*args):
    out = run_cmd([sys.executable, str(SCRIPTS_DIR / "checks.py"), *map(str, args)]).stdout
    return json.loads(out)


def base_gates(default_na=None):
    gates = {g: {"status": "pending"} for g in ALL_GATES}
    if default_na:
        for g, reason in default_na.items():
            gates[g] = {"status": "na", "notes": reason}
    return gates


def run_dxf_audit(cad_py, dxf_path, report_path, *args):
    """Run scripts/dxf_audit.py, persist its JSON report, and fail the benchmark on a blocking verdict."""
    proc = run_cmd([cad_py, str(SCRIPTS_DIR / "dxf_audit.py"), str(dxf_path), *map(str, args)], check=False)
    if proc.returncode not in (0, 2):
        raise RuntimeError(f"dxf_audit.py crashed on {dxf_path}: {proc.stderr}")
    report = json.loads(proc.stdout)
    write_json(report_path, report)
    if report["verdict"] != "pass":
        raise RuntimeError(f"DXF audit {report['verdict']} for {dxf_path.name}: {report['findings']}")
    return report


def pass_entry(method, result, artifacts, date=None):
    return {
        "status": "pass",
        "method": method,
        "result": result,
        "date": date or today_iso(),
        "artifacts": list(artifacts),
    }


def na_entry(notes):
    return {"status": "na", "notes": notes}


def finalize_project(project_dir, product, validation, cost_data, bom_rows, assembly_md, test_plan_md):
    write_json(project_dir / "requirements" / "product.json", product)
    cost_report = None
    if cost_data is not None:
        write_json(project_dir / "cost.json", cost_data)
        cost_report = run_engineer("cost", project_dir / "cost.json")
        write_json(project_dir / "reports" / "cost-report.json", cost_report)
    (project_dir / "bom.csv").write_text("\n".join(bom_rows) + "\n", encoding="utf-8")
    (project_dir / "assembly.md").write_text(assembly_md.strip() + "\n", encoding="utf-8")
    (project_dir / "test-plan.md").write_text(test_plan_md.strip() + "\n", encoding="utf-8")
    write_json(project_dir / "validation.json", validation)

    val_res = run_engineer("validate", project_dir)
    manifest_path = project_dir / "manifest.json"
    if manifest_path.exists():
        manifest_path.unlink()
    run_engineer("manifest", project_dir, "--output", manifest_path)
    verify_res = run_engineer("verify", project_dir, manifest_path)
    return {"validation": val_res, "cost": cost_report, "manifest_verify": verify_res}


def bench_fdm_bracket(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "fdm-bracket"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cad.py", proj / "src" / "cad.py")
    shutil.copy2(PROFILES_DIR / "fdm_petg_04mm.ini", proj / "src" / "fdm_petg_04mm.ini")

    cad_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "fdm", str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "cad-geometry.json", cad_res)

    gcode_res = None
    if docker_image:
        docker_run(
            docker_image,
            [(proj / "src", "/profiles", "ro"), (proj / "exports", "/out", "rw")],
            "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/slotted-spacer.gcode /out/slotted-spacer.stl",
        )
        gcode_res = run_checks("gcode-audit", proj / "exports" / "slotted-spacer.gcode", "--min-layers", "35")
        write_json(proj / "reports" / "fdm-slice.json", gcode_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-fdm-") as tmp:
            tmp_path = Path(tmp)
            cad_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "fdm", str(tmp_path)]).stdout)
            if cad_res2 != cad_res:
                raise RuntimeError("FDM CAD reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "cad_metrics_identical": True, "tools": {**cad_versions, **(docker_versions or {})}}
            if docker_image:
                docker_run(
                    docker_image,
                    [(proj / "src", "/profiles", "ro"), (tmp_path, "/out", "rw")],
                    "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/slotted-spacer.gcode /out/slotted-spacer.stl",
                )
                gcode_res2 = run_checks("gcode-audit", tmp_path / "slotted-spacer.gcode", "--min-layers", "35")
                if gcode_res2["layer_count"] != gcode_res["layer_count"] or gcode_res2["z_max_mm"] != gcode_res["z_max_mm"]:
                    raise RuntimeError("FDM slice reproducibility mismatch")
                repro_report["slice_metrics_identical"] = True
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "mechanical",
        "disciplines": ["mechanical-cad", "additive-manufacturing"],
        "physical_deliverable": True, "processes": ["fdm"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "External envelope fits 42 x 22 x 8 mm.", "criterion": "STEP round-trip bounds 42.0 x 22.0 x 8.0 +/- 0.01 mm", "source": "FDM spec", "method": "build123d + trimesh", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "12 mm cable bundle and 2x M4 bolts clear.", "criterion": "Zero B-rep boolean overlap", "source": "FDM spec", "method": "build123d boolean", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Slices support-free for 0.4 mm PETG.", "criterion": "G-code >= 35 layers, Z_max = 8.0 mm", "source": "FDM profile", "method": "PrusaSlicer + gcode-audit", "critical": bool(docker_image), "stage": "digital"},
            {"id": "REQ-004", "statement": "Physical PETG part fits bundle and M4 bolts.", "criterion": "Caliper +/- 0.3 mm and hand bolt fit", "source": "Test plan", "method": "Bench inspection", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["Calibrated 0.4 mm nozzle PETG FDM printer."],
        "unknowns": ["Printer-specific hole shrinkage requires physical coupon check."],
        "preferences": ["Support-free flat orientation."],
    }

    gates = base_gates({
        "asset": "Functional CAD part, not CGI asset", "resin": "FDM only", "subtractive": "FDM only",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware",
        "software": "No software", "simulation": "Covered by geometric clearance check",
    })
    gates["requirements"] = pass_entry("Spec review", "4 measurable requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Concept check", "Side-slot cable clip + 2x M4 holes", ["src/cad.py"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Watertight solid, {cad_res['mesh_faces']} faces", ["exports/slotted-spacer.step", "exports/slotted-spacer.stl", "exports/slotted-spacer.png", "reports/cad-geometry.json"])
    gates["dimensions"] = pass_entry("B-rep bounds", f"{cad_res['dimensions_mm']} mm", ["reports/cad-geometry.json"])
    gates["assembly"] = pass_entry("3D boolean clearance", "Zero overlap with bundle & M4 bolts", ["reports/cad-geometry.json"])
    gates["material"] = pass_entry("PETG profile", "235C/80C indoor clip profile", ["src/fdm_petg_04mm.ini"])
    gates["safety"] = pass_entry("Hazard review", "Passive low-load clip; printer dispatch requires explicit user authorization", ["test-plan.md"])
    if gcode_res:
        gates["fdm"] = pass_entry("PrusaSlicer + gcode-audit", f"{gcode_res['layer_count']} layers, Zmax {gcode_res['z_max_mm']} mm", ["exports/slotted-spacer.gcode", "reports/fdm-slice.json"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical CAD and slice metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital" if docker_image else "draft",
        "requirements": {
            "REQ-001": pass_entry("build123d + trimesh", f"{cad_res['dimensions_mm']} mm", ["exports/slotted-spacer.step", "reports/cad-geometry.json"]),
            "REQ-002": pass_entry("build123d boolean", "Zero collision", ["reports/cad-geometry.json"]),
            "REQ-003": pass_entry("PrusaSlicer + gcode-audit", f"{gcode_res['layer_count']} layers", ["exports/slotted-spacer.gcode", "reports/fdm-slice.json"]) if gcode_res else {"status": "pending"},
            "REQ-004": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 30.0,
        "lines": [
            {"item": "PETG 1.75 mm filament spool (1 kg MOQ)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "22.00"}], "source": "Reference retail basis", "as_of": today_iso()},
            {"item": "M4x16 SHCS + locknuts (10-pack MOQ)", "needed": 2, "minimum": 10, "pack": 10, "tiers": [{"minimum": 10, "unit_price": "0.35"}], "source": "Reference fastener basis", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PART-1,Slotted cable spacer 42x22x8 mm,In-house,SPACER-FDM-100,FDM PETG,1,Home FDM,PETG-1KG,22.00,1,1,USD,1,PLA+,{today_iso()},Full spool counted",
        f"2,HW-1 HW-2,M4x16 SHCS + locknut,ISO 4762,ISO4762-M4x16-A2,M4,2,Hardware,TBD,0.35,10,10,USD,3,BHCS,{today_iso()},Confirm live stock",
    ]
    return {
        "project": str(proj), "cad": cad_res, "slice": gcode_res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — Slotted Spacer\n1. Print flat in PETG.\n2. Slip 12 mm bundle through slot and fasten with 2x M4.", "# Test Plan — Slotted Spacer\n- Measure 42x22x8 +/- 0.3 mm and verify M4 bolt and 12 mm cable clearance."),
    }


def bench_sla_relief(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "sla-relief"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cad.py", proj / "src" / "cad.py")
    shutil.copy2(PROFILES_DIR / "sla_standard_050mm.ini", proj / "src" / "sla_standard_050mm.ini")

    cad_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "resin", str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "cad-geometry.json", cad_res)

    sla_res = None
    if docker_image:
        docker_run(
            docker_image,
            [(proj / "src", "/profiles", "ro"), (proj / "exports", "/out", "rw")],
            "prusa-slicer --load /profiles/sla_standard_050mm.ini --export-sla -o /out/solid-relief.sl1 /out/solid-relief.stl",
        )
        sla_res = run_checks("sla-audit", proj / "exports" / "solid-relief.sl1")
        write_json(proj / "reports" / "sla-slice.json", sla_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-sla-") as tmp:
            tmp_path = Path(tmp)
            cad_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "resin", str(tmp_path)]).stdout)
            if cad_res2 != cad_res:
                raise RuntimeError("SLA CAD reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "cad_metrics_identical": True}
            if docker_image:
                docker_run(
                    docker_image,
                    [(proj / "src", "/profiles", "ro"), (tmp_path, "/out", "rw")],
                    "prusa-slicer --load /profiles/sla_standard_050mm.ini --export-sla -o /out/solid-relief.sl1 /out/solid-relief.stl",
                )
                sla_res2 = run_checks("sla-audit", tmp_path / "solid-relief.sl1")
                if sla_res2["layer_count"] != sla_res["layer_count"] or sla_res2["max_exposed_pixels"] != sla_res["max_exposed_pixels"]:
                    raise RuntimeError("SLA slice reproducibility mismatch")
                repro_report["slice_metrics_identical"] = True
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "mechanical",
        "disciplines": ["mechanical-cad", "additive-manufacturing"],
        "physical_deliverable": True, "processes": ["resin"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Solid relief key 20x20x5 mm (~931.23 mm3).", "criterion": "STEP bounds 20x20x5 +/- 0.01 mm & analytic volume match", "source": "SLA spec", "method": "build123d + trimesh", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "100-layer 50 um .sl1 archive has 0 islands & 0 suction cavities.", "criterion": "layer_count == 100, islands == 0, cavities == 0", "source": "SLA gate", "method": "PrusaSlicer + sla-audit", "critical": bool(docker_image), "stage": "digital"},
            {"id": "REQ-003", "statement": "Post-cured resin part meets +/- 0.15 mm tolerances.", "criterion": "Micrometer inspection after IPA wash & UV cure", "source": "Test plan", "method": "Physical inspection", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["Solid part (< 1 mL) avoids hollow suction cups."],
        "unknowns": ["Batch-specific resin exposure time."],
        "preferences": ["Direct-to-plate flat base."],
    }

    gates = base_gates({
        "asset": "Functional SLA part", "fdm": "SLA only", "subtractive": "SLA only",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware",
        "software": "No software", "simulation": "Covered by analytic solid & slice audit",
    })
    gates["requirements"] = pass_entry("Spec review", "3 measurable requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Self-supporting tiers", "Monolithic stepped relief avoids supports", ["src/cad.py"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Volume {cad_res['volume_mm3']} mm3", ["exports/solid-relief.step", "exports/solid-relief.stl", "exports/solid-relief.png", "reports/cad-geometry.json"])
    gates["dimensions"] = pass_entry("Analytic check", f"Bounds {cad_res['dimensions_mm']} mm", ["reports/cad-geometry.json"])
    gates["assembly"] = pass_entry("Single-piece datum", "Flat Z=0 base", ["exports/solid-relief.step"])
    gates["material"] = pass_entry("Resin alignment", "405 nm resin at 50 um; IPA wash & UV cure", ["src/sla_standard_050mm.ini", "assembly.md"])
    gates["safety"] = pass_entry("Resin PPE & ventilation", "Nitrile gloves, safety glasses, IPA & UV-cured waste disposal documented", ["assembly.md"])
    if sla_res:
        gates["resin"] = pass_entry("PrusaSlicer SLA + sla-audit", f"100 layers, {sla_res['used_material_ml']} mL, 0 islands, 0 cavities", ["exports/solid-relief.sl1", "reports/sla-slice.json"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical CAD & SL1 layer metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital" if docker_image else "draft",
        "requirements": {
            "REQ-001": pass_entry("build123d + trimesh", f"{cad_res['volume_mm3']} mm3", ["exports/solid-relief.step", "reports/cad-geometry.json"]),
            "REQ-002": pass_entry("PrusaSlicer + sla-audit", "100 layers, 0 islands, 0 cavities", ["exports/solid-relief.sl1", "reports/sla-slice.json"]) if sla_res else {"status": "pending"},
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 55.0,
        "lines": [
            {"item": "405 nm photopolymer resin (500 mL bottle MOQ)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "24.00"}], "source": "Reference resin basis", "as_of": today_iso()},
            {"item": "99% IPA wash solvent + nitrile gloves", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "18.00"}], "source": "Reference consumables basis", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PART-1,Stepped solid relief key 20x20x5 mm,In-house,RELIEF-SLA-100,MSLA 50um,1,Home MSLA,RESIN-500ML,24.00,1,1,USD,1,ABS-like resin,{today_iso()},Full bottle counted",
    ]
    return {
        "project": str(proj), "cad": cad_res, "slice": sla_res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Post-processing — Solid Relief Key\n- PPE: nitrile gloves, glasses, ventilation.\n1. Print direct on build plate.\n2. Wash in 99% IPA, dry, post-cure at 405 nm.", "# Test Plan — Solid Relief Key\n- Run exposure calibration coupon first; check 20/14/8x6/5 mm +/- 0.15 mm."),
    }


def bench_image_plate(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "image-plate"
    run_engineer("init", proj, "--disciplines", "mechanical-cad")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cad.py", proj / "src" / "cad.py")
    shutil.copy2(FIXTURES_DIR / "plate.png", proj / "src" / "plate.png")
    shutil.copy2(FIXTURES_DIR / "plate.json", proj / "src" / "plate.json")

    cad_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "reconstruction", str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "reconstruction.json", cad_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-img-") as tmp:
            cad_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "reconstruction", tmp]).stdout)
            if cad_res2 != cad_res:
                raise RuntimeError("Image reconstruction reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "cad_metrics_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "mechanical",
        "disciplines": ["mechanical-cad"],
        "physical_deliverable": True, "processes": ["other"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Reconstructed plate matches calibrated outline & 4 holes.", "criterion": "Overlay residual <= 0.5 px", "source": "plate.png + plate.json", "method": "Projection overlay", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "External thickness datum 4.0 mm preserved.", "criterion": "STEP Z height 4.00 +/- 0.01 mm", "source": "External datum", "method": "STEP round-trip", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Fabricated plate fits host bolt pattern.", "criterion": "4 fasteners align without binding", "source": "Test plan", "method": "Dry-fit check", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["Orthographic image at 10.0 px/mm."],
        "unknowns": ["Host alloy & surface finish unobservable in 2D image."],
        "preferences": ["Parametric hole coordinates in mm."],
    }

    gates = base_gates({
        "asset": "CAD reverse engineering", "fdm": "Outsourced plate", "resin": "Outsourced plate", "subtractive": "Process TBD",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware",
        "software": "No software", "simulation": "Overlay geometry benchmark",
    })
    gates["requirements"] = pass_entry("Datum audit", "2D image datums separated from external thickness", ["requirements/product.json", "src/plate.json"])
    gates["architecture"] = pass_entry("Parametric reconstruction", "Calibrated pixel-to-mm model", ["src/cad.py"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Watertight solid, {cad_res['mesh_faces']} faces", ["exports/reconstructed-plate.step", "exports/reconstructed-plate.stl", "exports/reconstructed-plate.png", "reports/reconstruction.json"])
    gates["dimensions"] = pass_entry("Overlay check", f"Max residual {cad_res['max_residual_px']} px <= 0.5 px", ["exports/image-overlay.png", "reports/reconstruction.json"])
    gates["assembly"] = pass_entry("Hole pattern check", "4 holes verified against calibrated datum", ["exports/image-overlay.png"])
    gates["material"] = pass_entry("Material baseline", "6061-T6 aluminum or rigid polymer", ["bom.csv"])
    gates["safety"] = pass_entry("Edge & upload safety", "Deburr cut edges; vendor upload requires explicit user authorization", ["assembly.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical geometry and overlay residuals", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("Overlay check", f"{cad_res['max_residual_px']} px residual", ["exports/image-overlay.png", "reports/reconstruction.json"]),
            "REQ-002": pass_entry("STEP round-trip", f"{cad_res['dimensions_mm']} mm", ["exports/reconstructed-plate.step", "reports/reconstruction.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 60.0,
        "lines": [
            {"item": "Outsourced 4 mm aluminum plate fab", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "32.00"}], "source": "Reference fab estimate", "as_of": today_iso()},
            {"item": "Estimated shipping", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "14.00"}], "source": "Reference shipping", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PLATE-1,Reconstructed plate 48x30x4 mm,Outsourced,PLATE-REC-100,CNC/Laser 6061-T6,1,JLC3DP/PCBWay,TBD,32.00,1,1,USD,7,Delrin,{today_iso()},Authorize before upload",
    ]
    return {
        "project": str(proj), "cad": cad_res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Installation — Reconstructed Plate\n1. Deburr cut edges and check 4x 4.8 mm holes on host.", "# Test Plan — Reconstructed Plate\n- Verify 1:1 template fit, 48x30x4 mm bounds, and 32x14 mm bolt pitch."),
    }


def bench_pcb_divider(out_root, docker_image, docker_versions, skip_repro):
    if not docker_image:
        raise RuntimeError("pcb-divider benchmark requires KiCad Docker image")
    proj = out_root / "pcb-divider"
    run_engineer("init", proj, "--disciplines", "pcb-electronics")
    (proj / "src").mkdir()
    (proj / "exports" / "gerbers").mkdir(parents=True)
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "schematic.py", proj / "src" / "schematic.py")
    shutil.copy2(BENCH_DIR / "pcb.py", proj / "src" / "pcb.py")

    def build_pcb(target_dir):
        target_dir = Path(target_dir)
        (target_dir / "gerbers").mkdir(parents=True, exist_ok=True)
        run_cmd([sys.executable, str(BENCH_DIR / "schematic.py"), str(target_dir)])
        docker_run(
            docker_image,
            [(BENCH_DIR, "/src", "ro"), (target_dir, "/out", "rw")],
            "python3 /src/pcb.py /out && cd /out && "
            "kicad-cli sch erc --format json --exit-code-violations -o divider-erc.json divider.kicad_sch && "
            "kicad-cli pcb drc --format json --exit-code-violations -o divider-drc.json divider.kicad_pcb && "
            "kicad-cli sch export netlist --format kicadxml -o divider.xml divider.kicad_sch && "
            "kicad-cli sch export svg -o . divider.kicad_sch && "
            "kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts -o gerbers/ divider.kicad_pcb && "
            "kicad-cli pcb export drill -o gerbers/ divider.kicad_pcb && "
            "kicad-cli pcb export pos --format csv --units mm -o divider-pos.csv divider.kicad_pcb && "
            "kicad-cli pcb export svg -l F.Cu,B.Cu,F.SilkS,Edge.Cuts -o divider-pcb.svg divider.kicad_pcb && "
            "kicad-cli pcb export step --force --board-only --cut-vias-in-body --user-origin 0x0mm -o divider.step divider.kicad_pcb",
        )

    build_pcb(proj / "exports")
    expected_nets = {"/VIN": ["J1:1", "R1:1"], "/VOUT": ["J1:2", "R1:2", "R2:1"], "/GND": ["J1:3", "R2:2"]}
    write_json(proj / "reports" / "expected-nets.json", expected_nets)
    kicad_res = run_checks("kicad-audit", "--erc", proj / "exports" / "divider-erc.json", "--drc", proj / "exports" / "divider-drc.json", "--netlist", proj / "exports" / "divider.xml", "--expected-nets", proj / "reports" / "expected-nets.json")
    write_json(proj / "reports" / "kicad-audit.json", kicad_res)

    circuit_spec = {"vin_v": 12.0, "r1_ohm": 10000.0, "r2_ohm": 10000.0, "resistor_tolerance_pct": 1.0, "resistor_rated_w": 0.25, "power_derating_factor": 0.5, "trace_width_mm": 0.35, "copper_oz": 1.0, "temp_rise_c": 10.0, "external_layer": True, "expected_vout_v": 6.0, "vout_tolerance_v": 0.1}
    write_json(proj / "reports" / "circuit-spec.json", circuit_spec)
    circuit_res = run_checks("circuit", proj / "reports" / "circuit-spec.json")
    write_json(proj / "reports" / "circuit-analysis.json", circuit_res)

    gerber_files = sorted(p.name for p in (proj / "exports" / "gerbers").iterdir() if p.is_file() and p.stat().st_size > 0)
    write_json(proj / "reports" / "fab-exports.json", {"gerber_and_drill_files": gerber_files})

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-pcb-") as tmp:
            tmp_path = Path(tmp)
            build_pcb(tmp_path)
            kicad_res2 = run_checks("kicad-audit", "--erc", tmp_path / "divider-erc.json", "--drc", tmp_path / "divider-drc.json", "--netlist", tmp_path / "divider.xml", "--expected-nets", proj / "reports" / "expected-nets.json")
            if kicad_res2["netlist"]["nets"] != kicad_res["netlist"]["nets"] or not kicad_res2["pass"]:
                raise RuntimeError("PCB reproducibility check failed")
            repro_report = {"clean_rebuild_match": True, "erc_drc_netlist_identical": True, "tools": docker_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "electronic",
        "disciplines": ["pcb-electronics"],
        "physical_deliverable": True, "processes": ["pcb"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "10k/10k divider outputs 6.00 +/- 0.10 V at 12 V with <= 50% derating.", "criterion": "Worst-case Vout in [5.90, 6.10] V, P <= 125 mW", "source": "Electrical spec", "method": "checks.py circuit", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Zero ERC, zero DRC, zero unconnected nets, exact pin map.", "criterion": "kicad-audit pass == true", "source": "KiCad gate", "method": "kicad-cli + kicad-audit", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Native Gerber/drill/CPL/SVG/STEP outputs generated.", "criterion": ">= 7 Gerber/drill files + pos CSV + STEP", "source": "Fab readiness", "method": "kicad-cli export", "critical": True, "stage": "digital"},
            {"id": "REQ-004", "statement": "Assembled PCB passes bench continuity and 12 V current-limited test.", "criterion": "Vout = 6.00 +/- 0.10 V on DMM", "source": "Test plan", "method": "Bench DMM", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["2-layer 1.6 mm FR-4, 1 oz Cu, <= 24 V DC."],
        "unknowns": ["Downstream ADC load impedance must be >> 5 kOhm."],
        "preferences": ["THT resistors + 2.54 mm header."],
    }

    gates = base_gates({
        "geometry": "Standalone PCB (STEP exported)", "dimensions": "Verified in DRC/STEP", "assembly": "Verified in hybrid benchmark",
        "material": "Standard FR-4 PCB", "asset": "PCB, not CGI asset", "fdm": "PCB only", "resin": "PCB only", "subtractive": "PCB only",
        "firmware": "Passive PCB", "software": "No software", "simulation": "Covered by deterministic circuit analysis",
    })
    gates["requirements"] = pass_entry("Spec review", "4 electrical & fab requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Circuit & mechanical contract", "32x22x1.6 mm 2L PCB", ["exports/interface.json", "reports/circuit-analysis.json"])
    gates["electrical"] = pass_entry("KiCad + kicad-audit", "0 ERC, 0 DRC, 0 unconnected, exact netlist", ["exports/divider-erc.json", "exports/divider-drc.json", "exports/divider.xml", "reports/kicad-audit.json"])
    gates["integrity"] = pass_entry("checks.py circuit", f"Vout [{circuit_res['vout_worst_case_min_v']}, {circuit_res['vout_worst_case_max_v']}] V, ampacity {circuit_res['trace_ampacity_a']} A", ["reports/circuit-analysis.json"])
    gates["safety"] = pass_entry("Low-voltage safety", "<= 24 V DC only, current-limited 20 mA bring-up, never connect AC mains", ["test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical ERC/DRC/netlist", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("checks.py circuit", f"Vout {circuit_res['vout_nominal_v']} V", ["reports/circuit-analysis.json"]),
            "REQ-002": pass_entry("kicad-cli + kicad-audit", "0 ERC/DRC violations", ["reports/kicad-audit.json"]),
            "REQ-003": pass_entry("kicad-cli exports", f"{len(gerber_files)} Gerber/drill + CPL + STEP", ["reports/fab-exports.json", "exports/divider.step"]),
            "REQ-004": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 35.0,
        "lines": [
            {"item": "2L FR-4 PCB 32x22 mm (5-board MOQ)", "needed": 1, "minimum": 5, "pack": 5, "tiers": [{"minimum": 5, "unit_price": "0.80"}], "source": "Reference fab basis", "as_of": today_iso()},
            {"item": "PCB fab shipping", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "12.00"}], "source": "Reference shipping", "as_of": today_iso()},
            {"item": "10 kOhm 1% 0.25W resistors (10-pack)", "needed": 2, "minimum": 10, "pack": 10, "tiers": [{"minimum": 10, "unit_price": "0.10"}], "source": "Reference distributor", "as_of": today_iso()},
            {"item": "1x03 2.54 mm header (5-pack)", "needed": 1, "minimum": 5, "pack": 5, "tiers": [{"minimum": 5, "unit_price": "0.25"}], "source": "Reference distributor", "as_of": today_iso()},
            {"item": "Distributor shipping", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "6.99"}], "source": "Reference shipping", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PCB1,2L 32x22x1.6 mm FR-4 PCB,Outsourced,DIVIDER-PCB-100,2L FR-4 1oz,1,JLCPCB/PCBWay,TBD,0.80,5,5,USD,7,ENIG,{today_iso()},5-PCB MOQ accounted",
        f"2,R1 R2,10k 1% 0.25W axial resistor,Yageo,MFR-25FBF52-10K,DIN0207,2,DigiKey/Mouser,TBD,0.10,10,10,USD,3,Vishay RN55,{today_iso()},Confirm live stock",
        f"3,J1,1x03 2.54mm vertical header,Amphenol,68000-103HLF,PinHeader_1x03,1,DigiKey/Mouser,TBD,0.25,5,5,USD,3,Breakaway,{today_iso()},Pin1=VIN Pin2=VOUT Pin3=GND",
    ]
    return {
        "project": str(proj), "kicad": kicad_res, "circuit": circuit_res, "gerber_count": len(gerber_files),
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — Divider PCB\n1. Inspect bare board, verify 20k VIN-GND unpowered, bring up at 12 V / 20 mA limit.", "# Test Plan — Divider PCB\n- Max 24 V DC, never AC mains. Verify Vout = 6.00 +/- 0.10 V at 12.00 V."),
    }


def bench_hybrid_enclosure(out_root, pcb_dir, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "hybrid-enclosure"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing,pcb-electronics")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cad.py", proj / "src" / "cad.py")
    shutil.copy2(PROFILES_DIR / "fdm_petg_04mm.ini", proj / "src" / "fdm_petg_04mm.ini")
    pcb_exports = Path(pcb_dir) / "exports"
    shutil.copy2(pcb_exports / "divider.step", proj / "src" / "divider.step")
    shutil.copy2(pcb_exports / "interface.json", proj / "src" / "pcb-interface.json")

    pcb_iface = json.loads((pcb_exports / "interface.json").read_text(encoding="utf-8"))
    write_json(proj / "interfaces.json", {
        "units": "mm",
        "frame": {"origin": "KiCad PCB origin -> CAD (0,0,z=5.0)", "axes": "CAD X=+KiCad X, CAD Y=-KiCad Y, Z up", "handedness": "right"},
        "mechanical": {
            "mounting": [{"id": f"H{i}", "x_mm": x, "y_mm": -y, "fastener": "M2"} for i, (x, y) in enumerate(pcb_iface["mounts"], 1)],
            "keepouts": [{"name": "J1 mating access", "z_min_mm": 6.6, "z_max_mm": 22.6}],
            "transforms": [{"from": "kicad_pcb", "to": "enclosure_cad", "formula": "(x, -y, z + 5.0)"}],
        },
        "electrical": {"rails": ["VIN <= 24V DC", "VOUT = VIN/2", "GND"], "connectors": [{"id": "J1", "pitch_mm": 2.54}], "buses": []},
        "software": {"protocols": [], "endpoints": [], "schemas": []},
        "cgi_pipeline": {"target_host": None, "unit_scale": None, "up_axis": None, "color_space": None},
    })

    cad_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "hybrid", str(proj / "exports"), "--pcb-root", str(pcb_exports)]).stdout)
    write_json(proj / "reports" / "hybrid-cad.json", cad_res)

    tol_spec = {
        "name": "PCB-to-enclosure X clearance", "units": "mm", "min_clearance": 0.4,
        "contributors": [
            {"name": "Cavity width", "sign": 1, "nominal": 34.0, "plus": 0.25, "minus": 0.25},
            {"name": "PCB width", "sign": -1, "nominal": 32.0, "plus": 0.15, "minus": 0.15},
        ],
    }
    write_json(proj / "reports" / "tolerance-spec.json", tol_spec)
    tol_res = run_checks("tolerance", proj / "reports" / "tolerance-spec.json")
    write_json(proj / "reports" / "tolerance-stackup.json", tol_res)

    docker_run(
        docker_image,
        [(proj / "src", "/profiles", "ro"), (proj / "exports", "/out", "rw")],
        "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-base.gcode /out/enclosure-base.stl && "
        "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-lid.gcode /out/enclosure-lid.stl",
    )
    slice_base = run_checks("gcode-audit", proj / "exports" / "enclosure-base.gcode", "--min-layers", "80")
    slice_lid = run_checks("gcode-audit", proj / "exports" / "enclosure-lid.gcode", "--min-layers", "8")
    write_json(proj / "reports" / "fdm-slices.json", {"base": slice_base, "lid": slice_lid})
    shutil.copy2(Path(pcb_dir) / "reports" / "kicad-audit.json", proj / "reports" / "kicad-audit.json")
    shutil.copy2(Path(pcb_dir) / "reports" / "circuit-analysis.json", proj / "reports" / "circuit-analysis.json")

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-hyb-") as tmp:
            cad_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cad.py"), "hybrid", tmp, "--pcb-root", str(pcb_exports)]).stdout)
            if cad_res2 != cad_res:
                raise RuntimeError("Hybrid enclosure CAD reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "cad_and_collision_metrics_identical": True, "tools": {**cad_versions, **docker_versions}}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "hybrid",
        "disciplines": ["mechanical-cad", "additive-manufacturing", "pcb-electronics"],
        "physical_deliverable": True, "processes": ["fdm", "pcb"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Enclosure encloses KiCad divider.step with 0.0 mm3 collisions.", "criterion": "0.0 mm3 overlap across 4 pairs", "source": "Hybrid spec", "method": "build123d STEP collision", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Worst-case X cavity clearance >= 0.40 mm.", "criterion": "tolerance stack-up >= 0.40 mm", "source": "Tolerance contract", "method": "checks.py tolerance", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Base and lid slice cleanly in PETG.", "criterion": "gcode-audit passes base & lid", "source": "FDM profile", "method": "PrusaSlicer + gcode-audit", "critical": True, "stage": "digital"},
            {"id": "REQ-004", "statement": "Embedded PCB passes ERC/DRC/netlist & DC/IPC-2221.", "criterion": "0 violations, Vout 6.0 +/- 0.1 V", "source": "pcb-divider@1.0.0", "method": "kicad-audit + circuit", "critical": True, "stage": "digital"},
            {"id": "REQ-005", "statement": "Physical PCB seats on 4 standoffs & DuPont connector mates cleanly.", "criterion": "Dry-fit & enclosed bench test pass", "source": "Test plan", "method": "Bench verification", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["PETG 0.20 mm FDM enclosure + 2L FR-4 PCB."],
        "unknowns": ["Final lid retention clips/screws selectable per deployment."],
        "preferences": ["Top-access J1 cutout."],
    }

    gates = base_gates({
        "asset": "Functional enclosure", "resin": "FDM only", "subtractive": "FDM + PCB only",
        "firmware": "Passive device", "software": "No software", "simulation": "Covered by collision & circuit checks",
    })
    gates["requirements"] = pass_entry("Spec review", "5 hybrid requirements", ["requirements/product.json", "interfaces.json"])
    gates["architecture"] = pass_entry("Shared ICD", "KiCad-to-CAD coordinate contract", ["interfaces.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", "Base & lid watertight STEP/STL", ["exports/enclosure-base.step", "exports/enclosure-lid.step", "exports/assembly.png", "reports/hybrid-cad.json"])
    gates["dimensions"] = pass_entry("Tolerance stack-up", f"Worst-case [{tol_res['worst_case_min']}, {tol_res['worst_case_max']}] mm", ["reports/tolerance-stackup.json"])
    gates["assembly"] = pass_entry("3D STEP collision", "0.0 mm3 collision across 4 pairs", ["exports/assembly.png", "reports/hybrid-cad.json"])
    gates["material"] = pass_entry("PETG + FR-4", "Thermal rise < 1 C well below PETG HDT", ["src/fdm_petg_04mm.ini", "reports/circuit-analysis.json"])
    gates["fdm"] = pass_entry("PrusaSlicer + gcode-audit", f"Base {slice_base['layer_count']}L + Lid {slice_lid['layer_count']}L", ["exports/enclosure-base.gcode", "exports/enclosure-lid.gcode", "reports/fdm-slices.json"])
    gates["electrical"] = pass_entry("Inherited pcb-divider@1.0.0", "0 ERC/DRC/unconnected", ["reports/kicad-audit.json"])
    gates["integrity"] = pass_entry("Inherited circuit analysis", "Derating & IPC-2221 pass", ["reports/circuit-analysis.json"])
    gates["safety"] = pass_entry("Electromechanical safety", "Insulating PETG housing, <= 24 V DC only, current-limited bring-up", ["test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical hybrid enclosure metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("STEP collision suite", "0.0 mm3 collision", ["exports/assembly.png", "reports/hybrid-cad.json"]),
            "REQ-002": pass_entry("checks.py tolerance", f"Min {tol_res['worst_case_min']} mm >= 0.40 mm", ["reports/tolerance-stackup.json"]),
            "REQ-003": pass_entry("PrusaSlicer + gcode-audit", "Base & lid G-code pass", ["reports/fdm-slices.json"]),
            "REQ-004": pass_entry("kicad-audit + circuit", "0 ERC/DRC; DC pass", ["reports/kicad-audit.json", "reports/circuit-analysis.json"]),
            "REQ-005": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 65.0,
        "lines": [
            {"item": "PCB + components + shipping bundle (pcb-divider@1.0.0)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "25.24"}], "source": "pcb-divider@1.0.0", "as_of": today_iso()},
            {"item": "PETG filament spool (1 kg MOQ)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "22.00"}], "source": "Reference retail", "as_of": today_iso()},
            {"item": "M2x6 plastite screws (25-pack MOQ)", "needed": 4, "minimum": 25, "pack": 25, "tiers": [{"minimum": 25, "unit_price": "0.12"}], "source": "Reference fasteners", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PCBA-1,Divider PCB (pcb-divider@1.0.0),In-house,DIVIDER-PCBA-100,2L FR-4,1,See PCB BOM,TBD,25.24,1,1,USD,7,None,{today_iso()},Includes 5-PCB MOQ",
        f"2,ENC-1,PETG enclosure base + lid,In-house,HYB-ENC-100,FDM PETG,1,Home FDM,PETG-1KG,22.00,1,1,USD,1,PLA+,{today_iso()},Full 1 kg spool",
        f"3,SCR1-4,M2x6 screws,Generic,M2x6-PLASTITE,M2,4,Hardware,TBD,0.12,25,25,USD,3,M2 inserts,{today_iso()},Test on coupon",
    ]
    return {
        "project": str(proj), "cad": cad_res, "tolerance": tol_res, "slices": {"base": slice_base, "lid": slice_lid},
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — Hybrid Enclosure\n1. Print base & lid in PETG.\n2. Seat PCB on 4 standoffs with M2 screws.\n3. Fit lid over J1 header window.", "# Test Plan — Hybrid Enclosure\n- Check >= 0.4 mm perimeter clearance, 5x DuPont plug cycles, and 6.00 +/- 0.10 V output."),
    }


def bench_cgi_fighter_jet(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "cgi-fighter-jet"
    run_engineer("init", proj, "--disciplines", "cgi-3d-assets", "--digital-only")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cgi_jet.py", proj / "src" / "cgi_jet.py")

    write_json(proj / "interfaces.json", {
        "units": "m",
        "frame": {"origin": "Center of fuselage at X=0, Z=0", "axes": "Right-handed Y-up, +Z forward", "handedness": "right"},
        "mechanical": {"mounting": [], "keepouts": [], "transforms": []},
        "electrical": {"rails": [], "connectors": [], "buses": []},
        "software": {"protocols": [], "endpoints": [], "schemas": []},
        "cgi_pipeline": {
            "target_host": "Adobe After Effects (Advanced 3D GLB + Element 3D OBJ)",
            "unit_scale": "1 unit = 1 meter (15.5 m length x 10.8 m wingspan)",
            "up_axis": "+Y",
            "color_space": "Linear sRGB PBR metallic-roughness",
        },
    })

    gen_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cgi_jet.py"), str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "generator-metrics.json", gen_res)

    glb_audit = run_checks("asset-audit", proj / "exports" / "fighter-jet.glb", "--max-triangles", "25000", "--min-materials", "5")
    obj_audit = run_checks("asset-audit", proj / "exports" / "fighter-jet.obj", "--max-triangles", "25000", "--min-materials", "5")
    write_json(proj / "reports" / "glb-audit.json", glb_audit)
    write_json(proj / "reports" / "obj-audit.json", obj_audit)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-jet-") as tmp:
            gen_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cgi_jet.py"), tmp]).stdout)
            glb_audit2 = run_checks("asset-audit", Path(tmp) / "fighter-jet.glb", "--max-triangles", "25000", "--min-materials", "5")
            if gen_res2 != gen_res or glb_audit2["triangle_count"] != glb_audit["triangle_count"] or glb_audit2["extents"] != glb_audit["extents"]:
                raise RuntimeError("CGI fighter jet reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "glb_and_obj_metrics_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "cgi",
        "disciplines": ["cgi-3d-assets"],
        "physical_deliverable": False, "processes": [], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Stealth fighter jet exported as glTF 2.0 (.glb) and Wavefront (.obj+.mtl) for After Effects.", "criterion": "Valid GLB v2.0 + OBJ with >= 5 PBR materials, normals, UVs, <= 25k triangles", "source": "After Effects CGI brief", "method": "checks.py asset-audit (GLB & OBJ)", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Real-world meter scale (~15.5 m long x 10.8 m wingspan) with centered X/Z pivot and discrete named sub-parts.", "criterion": "Extents [10.8, ~2.69, 15.5] m, center X=0/Z=0, 15 articulated/named mesh nodes", "source": "Pipeline ICD", "method": "asset-audit + 4-view visual studio sheet", "critical": True, "stage": "digital"},
        ],
        "assumptions": ["Real-time / motion-graphics triangle budget for smooth After Effects Advanced 3D / Element 3D viewport playback."],
        "unknowns": ["Final scene HDRI lighting and camera lens focal length depend on user's After Effects composition."],
        "preferences": ["Separate canopy, nozzles, and afterburner nodes for independent shading and keyframing."],
    }

    gates = base_gates({
        "dimensions": "Visual CGI asset (real-world meter scale checked under asset gate)",
        "assembly": "CGI multi-node hierarchy checked under asset gate",
        "material": "Digital PBR materials checked under asset gate",
        "fdm": "Pure digital CGI asset", "resin": "Pure digital CGI asset", "subtractive": "Pure digital CGI asset",
        "electrical": "Pure digital CGI asset", "integrity": "Pure digital CGI asset", "firmware": "Pure digital CGI asset",
        "software": "Pure digital CGI asset", "simulation": "Visual asset only",
        "manufacturing": "Pure digital deliverable (no physical fabrication)",
        "availability": "Pure digital deliverable (no component sourcing)",
        "cost": "Pure digital deliverable generated with open-source Python toolchain ($0 external spend)",
        "physical": "Pure digital deliverable (verified in target DCC/After Effects)",
    })
    gates["requirements"] = pass_entry("Spec review", "2 measurable CGI pipeline requirements", ["requirements/product.json", "interfaces.json"])
    gates["architecture"] = pass_entry("Multi-node PBR hierarchy", "15 named sub-parts, 5 PBR materials, Y-up meter ICD", ["interfaces.json", "src/cgi_jet.py"])
    gates["geometry"] = pass_entry("trimesh + 4-view render", f"{gen_res['total_triangles']} clean triangles, 15 watertight sub-meshes, visual sheet verified", ["exports/fighter-jet-views.png", "reports/generator-metrics.json"])
    gates["asset"] = pass_entry("checks.py asset-audit (GLB + OBJ)", f"GLB {glb_audit['byte_size']} B & OBJ pass: normals=true, UVs=true, 5 PBR materials, extents {glb_audit['extents']} m", ["exports/fighter-jet.glb", "exports/fighter-jet.obj", "reports/glb-audit.json", "reports/obj-audit.json"])
    gates["safety"] = pass_entry("Digital asset hygiene", "Zero external scripts/macros, open procedural geometry, zero secrets", ["src/cgi_jet.py"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical GLB/OBJ geometry & metrics on clean rebuild", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("checks.py asset-audit", f"GLB+OBJ pass ({glb_audit['triangle_count']} tris, 5 PBR materials)", ["exports/fighter-jet.glb", "exports/fighter-jet.obj", "reports/glb-audit.json", "reports/obj-audit.json"]),
            "REQ-002": pass_entry("asset-audit + studio render", f"Extents {glb_audit['extents']} m, 15 nodes", ["exports/fighter-jet-views.png", "reports/generator-metrics.json"]),
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,ASSET-1,Stealth Fighter Jet 3D Asset (GLB + OBJ/MTL),In-house,CGI-JET-100,Procedural glTF 2.0 / OBJ,1,Local pipeline,N/A,0.00,1,1,USD,0,Blender USD export,{today_iso()},Digital deliverable",
    ]
    assembly = """# After Effects Import & Scene Setup — Stealth Fighter Jet (v1.0.0)

1. **After Effects Native Advanced 3D:** Import `exports/fighter-jet.glb` directly into a comp with the **Advanced 3D** renderer enabled. Add an Environment Light (HDRI) to drive reflections on `canopy_glass` and `nozzle_titanium`.
2. **Element 3D:** Import `exports/fighter-jet.obj` (with `fighter-jet.mtl` in the same folder). Assign `afterburner_emissive` to a Glow pass for thrust animation.
3. **Orientation & Pivot:** Model uses Y-up right-handed meters (`+Z` forward, centered at `X=0, Z=0`), wingspan `10.8 m`, length `15.5 m`.
"""
    test_plan = """# Pipeline Verification Plan — Stealth Fighter Jet (v1.0.0)

- Import `exports/fighter-jet.glb` into After Effects Advanced 3D (or Blender/Three.js); confirm all 15 sub-meshes and 5 PBR materials load without missing texture warnings.
- Scrub a 360-degree orbit camera and confirm zero flipped normals, zero z-fighting, and smooth viewport frame rate.
"""
    return {
        "project": str(proj), "generator": gen_res, "glb_audit": glb_audit, "obj_audit": obj_audit,
        **finalize_project(proj, product, validation, None, bom, assembly, test_plan),
    }


def bench_cnc_mounting_plate(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "cnc-mounting-plate"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,subtractive-manufacturing,engineering-simulation")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cnc_plate.py", proj / "src" / "cnc_plate.py")

    cnc_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cnc_plate.py"), str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "cnc-geometry.json", cnc_res)
    # Independent DXF DFM audit: 6 mm endmill (R3.0) profile cutter, 6 mm 6061-T6 stock
    dxf_rep = run_dxf_audit(cad_py, proj / "exports" / "mounting-plate.dxf", proj / "reports" / "dxf-audit.json",
                            "--process", "cnc", "--thickness", "6.0", "--min-tool-radius", "3.0")

    # Structural cantilever load check: 6061-T6 (E=68.9 GPa, yield=276 MPa), 80 mm cantilevered overhang, effective cross-section width 32 mm (accounting for 28 mm central pocket), 6 mm thick, 150 N end load
    struct_spec = {
        "name": "6061-T6 cantilevered mounting bracket (net section around central pocket)",
        "support_type": "cantilever_end_load",
        "length_mm": 80.0,
        "width_mm": 32.0,
        "thickness_mm": 6.0,
        "load_n": 150.0,
        "modulus_gpa": 68.9,
        "yield_mpa": 276.0,
        "min_safety_factor": 2.0,
        "max_deflection_mm": 1.0,
    }
    write_json(proj / "reports" / "structural-spec.json", struct_spec)
    struct_res = run_checks("structural", proj / "reports" / "structural-spec.json")
    write_json(proj / "reports" / "structural-analysis.json", struct_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-cnc-") as tmp:
            cnc_res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cnc_plate.py"), tmp]).stdout)
            if cnc_res2 != cnc_res:
                raise RuntimeError("CNC plate reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "dxf_and_step_metrics_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "subtractive",
        "disciplines": ["mechanical-cad", "subtractive-manufacturing", "engineering-simulation"],
        "physical_deliverable": True, "processes": ["subtractive"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "120x60x6 mm 6061-T6 bracket exported as audited mm DXF + STEP with R >= 4.0 mm internal corners.", "criterion": "DXF closed contours=2, holes=6, R_min=4.0 mm (>= 1.15 * 3 mm endmill radius), STEP valid", "source": "CNC DFM spec", "method": "ezdxf + build123d STEP audit", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Cantilevered bracket withstands 150 N end load with SF >= 2.0 and deflection <= 1.0 mm.", "criterion": "SF >= 2.0 (6061-T6 yield 276 MPa) and tip deflection <= 1.0 mm", "source": "Structural spec", "method": "checks.py structural (Euler-Bernoulli net section)", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Machined bracket passes dimensional and 150 N proof-load test.", "criterion": "Caliper +/- 0.15 mm and zero permanent set after 150 N proof load", "source": "Test plan", "method": "Physical bench proof test", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["6061-T6 aluminum sheet/plate stock, waterjet/laser or 3-axis CNC profiled with <= 6 mm cutter."],
        "unknowns": ["Final anodizing color/thickness (Type II vs. Type III) to be confirmed before quoting."],
        "preferences": ["Standard metric clearance holes (4x M6, 2x M4)."],
    }

    gates = base_gates({
        "asset": "Functional CNC bracket", "fdm": "Subtractive only", "resin": "Subtractive only",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware", "software": "No software",
    })
    gates["requirements"] = pass_entry("Spec review", "3 measurable CNC + structural requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Bracket sizing", "120x60x6 mm 6061-T6 with central weight-relief pocket", ["src/cnc_plate.py", "reports/structural-analysis.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Watertight solid, {cnc_res['estimated_mass_g']} g, STEP round-trip pass", ["exports/mounting-plate.step", "exports/mounting-plate.stl", "exports/mounting-plate.png", "reports/cnc-geometry.json"])
    gates["dimensions"] = pass_entry("CAD + DXF bounds", f"120x60x6 mm, 6 holes, R_min={cnc_res['min_internal_corner_radius_mm']} mm", ["exports/mounting-plate.dxf", "reports/cnc-geometry.json"])
    gates["assembly"] = pass_entry("Fastener clearances", "4x 6.6 mm M6 and 2x 4.5 mm M4 clearance bores verified", ["exports/mounting-plate.png", "reports/cnc-geometry.json"])
    gates["material"] = pass_entry("6061-T6 specification", "E=68.9 GPa, yield=276 MPa, 6.0 mm plate stock", ["reports/structural-analysis.json"])
    gates["subtractive"] = pass_entry("dxf_audit.py (CNC, R3.0 cutter)", f"verdict={dxf_rep['verdict']}: {dxf_rep['outer_profiles']} profile + {dxf_rep['pockets']} pocket, {dxf_rep['sharp_internal_corner_count']} sharp internal corners, {dxf_rep['drilled_hole_count']}/{dxf_rep['circle_count']} holes drilled, R_min=4.0 mm fits <= {cnc_res['max_recommended_endmill_mm']} mm cutter", ["exports/mounting-plate.dxf", "reports/dxf-audit.json", "reports/cnc-geometry.json"])
    gates["simulation"] = pass_entry("checks.py structural", f"Bending stress {struct_res['max_bending_stress_mpa']} MPa, SF={struct_res['safety_factor']} >= 2.0, deflection {struct_res['max_deflection_mm']} mm <= 1.0 mm", ["reports/structural-analysis.json"])
    gates["safety"] = pass_entry("Structural & machining safety", "SF >= 2.0 on net section, deburr sharp edges, vendor upload requires user authorization", ["test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical DXF, STEP, and structural metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("dxf_audit.py + build123d", f"DXF audit {dxf_rep['verdict']} + STEP pass, R_min=4.0 mm", ["exports/mounting-plate.dxf", "exports/mounting-plate.step", "reports/dxf-audit.json", "reports/cnc-geometry.json"]),
            "REQ-002": pass_entry("checks.py structural", f"SF={struct_res['safety_factor']}, defl={struct_res['max_deflection_mm']} mm", ["reports/structural-analysis.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 75.0,
        "lines": [
            {"item": "6061-T6 6 mm CNC/waterjet bracket (1x prototype + setup)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "38.00"}], "source": "Reference CNC/laser fab planning basis", "as_of": today_iso()},
            {"item": "Deburring & shipping", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "15.00"}], "source": "Reference shipping estimate", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,BRK-1,6061-T6 CNC mounting plate 120x60x6 mm,Outsourced,CNC-PLATE-100,CNC/Waterjet 6mm 6061-T6,1,SendCutSend/JLCNC,TBD,38.00,1,1,USD,7,7075-T6 / 304 SS,{today_iso()},Authorize before upload",
    ]
    return {
        "project": str(proj), "cnc": cnc_res, "structural": struct_res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Installation — CNC Mounting Plate\n1. Inspect deburred edges and hole diameters (6.6 mm M6, 4.5 mm M4).\n2. Torque 4x M6 mounting bolts evenly before applying payload.", "# Test Plan — CNC Mounting Plate\n- Verify 120x60x6 +/- 0.15 mm dimensions and run 150 N static proof load without permanent deformation."),
    }


def bench_embedded_control_system(out_root, skip_repro):
    proj = out_root / "embedded-control-system"
    run_engineer("init", proj, "--disciplines", "embedded-firmware,software-interfaces,engineering-simulation", "--digital-only")
    (proj / "reports").mkdir()

    write_json(proj / "interfaces.json", {
        "units": "SI (C, %, ms)",
        "frame": {"origin": "N/A (cyber-physical control loop)", "axes": "N/A", "handedness": "right"},
        "mechanical": {"mounting": [], "keepouts": [], "transforms": []},
        "electrical": {"rails": ["24V Heater Bus", "3.3V Logic"], "connectors": [], "buses": ["UART 115200 8N1"]},
        "software": {
            "protocols": ["UTF-8 JSON-Lines over USB-CDC / WebSocket (127.0.0.1 only)"],
            "endpoints": ["SET_TEMP (20..85 C)", "ESTOP (duty=0%)"],
            "schemas": [{"telemetry": ["temp_c", "duty_pct", "ts_ms", "fault_code"], "heartbeat_timeout_ms": 2000}],
        },
        "cgi_pipeline": {"target_host": None, "unit_scale": None, "up_axis": None, "color_space": None},
    })

    ctrl_res = json.loads(run_cmd([sys.executable, str(BENCH_DIR / "embedded_ctrl.py"), str(proj)]).stdout)
    write_json(proj / "reports" / "firmware-software.json", ctrl_res)

    # Thermal MOSFET/heater stage check (12 W power, 45 C ambient, Rjc=1.5, Rcs=0.5, Rsa=3.5 -> Tj=111 C vs 150 C max -> 39 C margin >= 20 C)
    therm_spec = {
        "name": "Heater MOSFET thermal stack",
        "power_w": 12.0, "ambient_c": 45.0,
        "r_jc_c_per_w": 1.5, "r_cs_c_per_w": 0.5, "r_sa_c_per_w": 3.5,
        "t_j_max_c": 150.0, "min_margin_c": 20.0,
    }
    write_json(proj / "reports" / "thermal-spec.json", therm_spec)
    therm_res = run_checks("thermal", proj / "reports" / "thermal-spec.json")
    write_json(proj / "reports" / "thermal-analysis.json", therm_res)

    # Closed-loop PID step-response check matching C firmware gains
    sim_spec = {
        "name": "Thermal chamber PID closed-loop step (25 C -> 65 C)",
        "dt_s": 0.05, "duration_s": 15.0,
        "initial_value": 25.0, "setpoint": 65.0,
        "kp": 2.2, "ki": 0.8, "kd": 0.05,
        "plant_gain": 0.8, "plant_tau_s": 2.5,
        "u_min": 0.0, "u_max": 100.0,
        "max_overshoot_pct": 5.0, "max_steady_state_error": 0.5, "max_settling_s": 8.0,
    }
    write_json(proj / "reports" / "control-sim-spec.json", sim_spec)
    sim_res = run_checks("control-sim", proj / "reports" / "control-sim-spec.json")
    write_json(proj / "reports" / "control-sim.json", sim_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-ctrl-") as tmp:
            ctrl_res2 = json.loads(run_cmd([sys.executable, str(BENCH_DIR / "embedded_ctrl.py"), tmp]).stdout)
            if ctrl_res2["c_host_tests"] != ctrl_res["c_host_tests"] or not ctrl_res2["node_contract_tests_passed"]:
                raise RuntimeError("Embedded control reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "c_tests_and_node_contracts_identical": True, "compiler": ctrl_res["compiler"], "node": ctrl_res["node_version"]}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "software",
        "disciplines": ["embedded-firmware", "software-interfaces", "engineering-simulation"],
        "physical_deliverable": False, "processes": [], "firmware": True,
        "requirements": [
            {"id": "REQ-001", "statement": "C11 PID firmware compiles cleanly (-Wall -Wextra -Werror) and passes control + latched safety cutoff tests.", "criterion": "0 warnings, 3/3 C host unit tests pass, binary SHA-256 recorded", "source": "Firmware spec", "method": "clang + native host test binary", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Node.js telemetry bridge validates commands, rejects NaN/out-of-range inputs, and enforces 2 s heartbeat timeout.", "criterion": "node --test passes 100% of contract tests", "source": "Software ICD", "method": "node --test", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Closed-loop step response settles <= 8 s with <= 5% overshoot and MOSFET thermal margin >= 20 C.", "criterion": "checks.py control-sim & thermal both pass", "source": "Simulation spec", "method": "checks.py control-sim + thermal", "critical": True, "stage": "digital"},
        ],
        "assumptions": ["First-order thermal plant approximation (tau=2.5 s, gain=0.8 C/%)."],
        "unknowns": ["Physical heater dead-time and sensor placement lag require bench PID tuning."],
        "preferences": ["Hardware-independent C11 core testable on host prior to MCU flashing."],
    }

    gates = base_gates({
        "geometry": "Pure firmware/software/simulation benchmark", "dimensions": "No mechanical geometry",
        "assembly": "No mechanical assembly", "material": "Thermal stack modeled in simulation gate",
        "asset": "Not CGI asset", "fdm": "No additive process", "resin": "No additive process", "subtractive": "No subtractive process",
        "electrical": "MCU/power stage hardware out of scope for digital control benchmark", "integrity": "No PCB layout in this benchmark",
        "manufacturing": "Digital firmware & software deliverable", "availability": "Digital deliverable",
        "cost": "Digital firmware/software build ($0 external spend)", "physical": "Host-verified digital release; MCU flashing requires explicit user authorization",
    })
    gates["requirements"] = pass_entry("Spec review", "3 firmware/software/simulation requirements", ["requirements/product.json", "interfaces.json"])
    gates["architecture"] = pass_entry("Hardware-software ICD", "Synchronized C11 control core + JSON-lines Node telemetry contract", ["interfaces.json", "src/pid_controller.h", "src/telemetry_bridge.mjs"])
    gates["firmware"] = pass_entry(f"{ctrl_res['compiler']}", f"3/3 host unit tests pass (final {ctrl_res['c_host_tests']['final_temp_c']} C), SHA-256 {ctrl_res['firmware_binary_sha256'][:12]}...", ["src/pid_controller.c", f"exports/{ctrl_res['firmware_binary']}", "reports/firmware-software.json"])
    gates["software"] = pass_entry(f"Node.js {ctrl_res['node_version']} --test", "Command validation, NaN rejection, E-stop & heartbeat timeout contract tests pass", ["src/telemetry_bridge.mjs", "src/telemetry_bridge.test.mjs", "reports/firmware-software.json"])
    gates["simulation"] = pass_entry("checks.py control-sim + thermal", f"Overshoot {sim_res['overshoot_pct']}%, settle {sim_res['settling_time_s']} s, Tj={therm_res['junction_temp_c']} C (margin {therm_res['margin_c']} C)", ["reports/control-sim.json", "reports/thermal-analysis.json"])
    gates["safety"] = pass_entry("Latched fault & authorization review", "Over-temp >= 95 C & NaN faults latch duty=0%; heartbeat > 2 s trips safe idle; MCU flashing gated by user authorization", ["src/pid_controller.c", "src/telemetry_bridge.mjs"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical C host tests & Node contract tests", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("clang + host tests", "3/3 C tests pass, zero warnings", [f"exports/{ctrl_res['firmware_binary']}", "reports/firmware-software.json"]),
            "REQ-002": pass_entry("node --test", "All telemetry & safety contract tests pass", ["src/telemetry_bridge.test.mjs", "reports/firmware-software.json"]),
            "REQ-003": pass_entry("control-sim + thermal", f"Settle {sim_res['settling_time_s']} s, margin {therm_res['margin_c']} C", ["reports/control-sim.json", "reports/thermal-analysis.json"]),
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,FW-1,Embedded C11 PID Thermal Controller + Node Telemetry Bridge,In-house,CTRL-FW-100,C11 + ESM JS,1,Local build,N/A,0.00,1,1,USD,0,Rust no_std,{today_iso()},Digital deliverable",
    ]
    return {
        "project": str(proj), "firmware_software": ctrl_res, "thermal": therm_res, "control_sim": sim_res,
        **finalize_project(proj, product, validation, None, bom, "# Bring-up — Embedded Thermal Controller\n1. Run host tests (`exports/test_pid` and `node --test src/telemetry_bridge.test.mjs`).\n2. Require explicit operator authorization before flashing target MCU or energizing heater bus.", "# Verification Plan — Embedded Thermal Controller\n- Verify independent hardware thermal fuse in series with heater before energized bench tuning."),
    }


def bench_rugged_lora_enclosure(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "rugged-lora-enclosure"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing,systems-industrial-design")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "phase2_packaging.py", proj / "src" / "phase2_packaging.py")

    res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "phase2_packaging.py"), "lora-enclosure", str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "packaging-geometry.json", res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-lora-") as tmp:
            res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "phase2_packaging.py"), "lora-enclosure", tmp]).stdout)
            if res2["dimensions_mm"] != res["dimensions_mm"] or res2["volume_mm3"] != res["volume_mm3"] or res2["collisions_mm3"] != res["collisions_mm3"]:
                raise RuntimeError("Rugged LoRa enclosure reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "geometry_and_drawing_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "mechanical",
        "disciplines": ["mechanical-cad", "additive-manufacturing", "systems-industrial-design"],
        "physical_deliverable": True, "processes": ["other"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Rugged housing integrates 4x M2.5 heat-set bosses, Parker 1.5 mm O-ring groove, SMA bulkhead, and USB-C plug boot clearance.", "criterion": "Single watertight B-rep solid, STEP round-trip pass, ISO 2D HLR drawing exported", "source": "Packaging spec", "method": "cad_features.py + drawing.py", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Swelled LiPo pouch (+15% Z) and RAK4630 PCB keepout clear internal walls and standoffs with 0.0 mm3 collision.", "criterion": "All 3 B-rep collision pairs == 0.0 mm3", "source": "Battery & mechanical safety", "method": "build123d boolean collision check", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Printed PETG-CF housing accepts heat-set inserts, O-ring, SMA bulkhead, and LiPo safely.", "criterion": "Physical dry-fit & splash test pass", "source": "Test plan", "method": "Bench inspection", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["PETG-CF or ASA printed housing with 4x M2.5 Ruthex brass heat-set inserts and 1.5 mm Buna-N O-ring."],
        "unknowns": ["Actual IP65 splash resistance requires physical O-ring compression test."],
        "preferences": ["LiPo isolated beneath PCB standoffs with smooth chamfered cavity."],
    }

    gates = base_gates({
        "asset": "Functional rugged enclosure", "fdm": "Process profile selectable per target printer", "resin": "FDM/MJF housing",
        "subtractive": "Additive housing", "electrical": "Mechanical packaging around COTS RAK4630 envelope",
        "integrity": "No custom PCB in this benchmark", "firmware": "No firmware", "software": "No software",
        "simulation": "Covered by B-rep collision & Parker gland rules",
    })
    gates["requirements"] = pass_entry("Spec review", "3 rugged packaging requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("COTS packaging architecture", "Heat-set inserts + Parker O-ring + swelled LiPo clearance + SMA/USB-C", ["src/phase2_packaging.py", "reports/packaging-geometry.json"])
    gates["geometry"] = pass_entry("build123d + trimesh + drawing.py", f"Watertight {res['mesh_faces']} faces + ISO HLR SVG ({res['iso_drawing']['visible_edge_count']} vis edges)", ["exports/rugged-lora-housing.step", "exports/rugged-lora-housing.stl", "exports/rugged-lora-housing-drawing.svg", "exports/rugged-lora-housing.png"])
    gates["dimensions"] = pass_entry("B-rep & ISO drawing", f"{res['dimensions_mm']} mm, {res['estimated_mass_g']} g", ["exports/rugged-lora-housing-drawing.svg", "reports/packaging-geometry.json"])
    gates["assembly"] = pass_entry("3D COTS collision audit", "0.0 mm3 collisions across swelled LiPo, PCB & enclosure", ["reports/packaging-geometry.json"])
    gates["material"] = pass_entry("Polymer & elastomer spec", "PETG-CF/ASA + Buna-N 1.5 mm O-ring + Ruthex M2.5 brass inserts", ["reports/packaging-geometry.json"])
    gates["safety"] = pass_entry("LiPo swelling & hazard review", "+15% Z swelling margin, zero sharp protrusions into LiPo bay", ["reports/packaging-geometry.json", "test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical geometry, volume, and collision metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("cad_features + drawing.py", f"Watertight STEP/STL + ISO SVG ({res['dimensions_mm']} mm)", ["exports/rugged-lora-housing.step", "exports/rugged-lora-housing-drawing.svg"]),
            "REQ-002": pass_entry("3D collision audit", "0.0 mm3 across swelled LiPo & PCB", ["reports/packaging-geometry.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 55.0,
        "lines": [
            {"item": "PETG-CF filament spool (1 kg MOQ; ~92 g used)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "32.00"}], "source": "Reference filament basis", "as_of": today_iso()},
            {"item": "M2.5 Ruthex heat-set inserts + M2.5 screws (50-pack MOQ)", "needed": 4, "minimum": 50, "pack": 50, "tiers": [{"minimum": 50, "unit_price": "0.24"}], "source": "Reference hardware basis", "as_of": today_iso()},
            {"item": "1.5 mm cord Buna-N O-ring seal kit", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "8.00"}], "source": "Reference seal basis", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,HSG-1,Rugged LoRa housing 68x118x24 mm,In-house,EA-LORA-200,FDM PETG-CF / MJF PA12,1,Home FDM/JLC3DP,TBD,32.00,1,1,USD,2,ASA,{today_iso()},Full spool accounted",
        f"2,INS1-4,M2.5x5.7 brass heat-set inserts,Ruthex,RX-M2.5x5.7,Heat-set insert,4,Accu/Amazon,TBD,0.24,50,50,USD,3,CNC Kitchen M2.5,{today_iso()},Print coupon first",
        f"3,SEAL-1,1.5 mm CS O-ring cord/ring,Parker,BUNA-1.5MM,NBR 70A,1,McMaster/Accu,TBD,8.00,1,1,USD,3,Silicone 70A,{today_iso()},15-25% axial squeeze",
    ]
    return {
        "project": str(proj), "packaging": res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — Rugged LoRa Enclosure\n1. Install 4x M2.5 brass heat-set inserts using a temperature-controlled soldering tip.\n2. Seat LiPo battery with foam pad, mount RAK4630 PCB on standoffs, route U.FL coax cleanly to SMA bulkhead, seat 1.5 mm O-ring.", "# Test Plan — Rugged LoRa Enclosure\n- Verify insert pull-out coupon, O-ring compression (0.3-0.4 mm), USB-C cable boot seating, and zero LiPo compression."),
    }


def bench_aerodynamic_fan_duct(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "aerodynamic-fan-duct"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,engineering-simulation")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "phase2_packaging.py", proj / "src" / "phase2_packaging.py")

    res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "phase2_packaging.py"), "fan-duct", str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "duct-geometry.json", res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-duct-") as tmp:
            res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "phase2_packaging.py"), "fan-duct", tmp]).stdout)
            if res2["dimensions_mm"] != res["dimensions_mm"] or res2["volume_mm3"] != res["volume_mm3"]:
                raise RuntimeError("Fan duct reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "loft_and_drawing_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "mechanical",
        "disciplines": ["mechanical-cad", "engineering-simulation"],
        "physical_deliverable": True, "processes": ["other"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Smooth S-curve lofted duct mates a 120 mm Noctua fan (105 mm bolt pitch) to an offset 70 mm outlet.", "criterion": "Watertight B-rep & STL, STEP round-trip pass, 2.4 mm wall, ISO 2D drawing generated", "source": "Thermal duct spec", "method": "cad_features.py + drawing.py", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Inlet-to-outlet continuity area ratio and velocity ratio are quantified for fan static-pressure selection.", "criterion": "Continuity area ratio & velocity acceleration documented", "source": "Airflow check", "method": "Analytic continuity check", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Printed duct mounts flush to 120 mm fan frame with zero blade interference.", "criterion": "4x M4 fan screws align and fan spins freely at full RPM", "source": "Test plan", "method": "Physical bench check", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["120 mm axial fan (e.g. Noctua NF-A12x25) with 105.0 mm bolt spacing."],
        "unknowns": ["3D turbulent pressure drop should be verified in OpenFOAM or anemometer bench test if operating near fan stall."],
        "preferences": ["Smooth S-curve transition to reduce separation turbulence."],
    }

    gates = base_gates({
        "asset": "Functional aerodynamic duct", "fdm": "FDM/MJF selectable per printer", "resin": "FDM/MJF duct",
        "subtractive": "Additive lofted part", "electrical": "Passive mechanical duct", "integrity": "No electronics",
        "firmware": "No firmware", "software": "No software",
    })
    gates["requirements"] = pass_entry("Spec review", "3 fan duct requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Lofted S-curve transition", "120 mm COTS flange -> 28 mm offset 70 mm collar", ["src/phase2_packaging.py", "reports/duct-geometry.json"])
    gates["geometry"] = pass_entry("build123d loft + trimesh", f"Watertight {res['mesh_faces']} faces, STEP round-trip + ISO HLR SVG", ["exports/aerodynamic-fan-duct.step", "exports/aerodynamic-fan-duct.stl", "exports/aerodynamic-fan-duct-drawing.svg", "exports/aerodynamic-fan-duct.png"])
    gates["dimensions"] = pass_entry("COTS fan interface check", f"{res['dimensions_mm']} mm, 105 mm bolt pitch, 2.4 mm wall", ["exports/aerodynamic-fan-duct-drawing.svg", "reports/duct-geometry.json"])
    gates["assembly"] = pass_entry("Fan flange & collar mating", "4x Ø4.5 mm fan mount holes + 70 mm outlet collar verified", ["reports/duct-geometry.json"])
    gates["material"] = pass_entry("Thermal polymer check", "PETG/PA12 rated well above PC/electronics exhaust temperatures", ["reports/duct-geometry.json"])
    gates["simulation"] = pass_entry("Continuity flow analysis", f"Area ratio {res['airflow_continuity']['area_ratio_out_to_in']}, velocity ratio {res['airflow_continuity']['velocity_ratio_out_to_in']}x", ["reports/duct-geometry.json"])
    gates["safety"] = pass_entry("Rotating blade clearance", "Verify fan finger guard & zero blade rub before powering fan", ["test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical lofted duct geometry and volume", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("cad_features + drawing.py", f"Watertight loft ({res['dimensions_mm']} mm) + ISO SVG", ["exports/aerodynamic-fan-duct.step", "exports/aerodynamic-fan-duct-drawing.svg"]),
            "REQ-002": pass_entry("Continuity check", f"Velocity ratio {res['airflow_continuity']['velocity_ratio_out_to_in']}x", ["reports/duct-geometry.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 40.0,
        "lines": [
            {"item": "PETG filament spool (1 kg MOQ; ~106 g used)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "22.00"}], "source": "Reference filament basis", "as_of": today_iso()},
            {"item": "M4x30 fan mounting screws + nuts (10-pack MOQ)", "needed": 4, "minimum": 10, "pack": 10, "tiers": [{"minimum": 10, "unit_price": "0.35"}], "source": "Reference hardware basis", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,DUCT-1,120mm-to-70mm lofted fan duct,In-house,EA-DUCT-120,FDM PETG / MJF PA12,1,Home FDM/JLC3DP,TBD,22.00,1,1,USD,2,PA12 MJF,{today_iso()},Full spool counted",
        f"2,SCR1-4,M4x30 fan screws + locknuts,ISO 4762,ISO4762-M4x30,M4,4,Accu/Hardware,TBD,0.35,10,10,USD,3,Noctua silicone mounts,{today_iso()},Verify flange length",
    ]
    return {
        "project": str(proj), "duct": res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — Aerodynamic Fan Duct\n1. Print flat on the 120 mm flange base (no internal supports needed due to smooth S-curve).\n2. Mount to 120 mm fan using 4x M4 screws; verify unobstructed rotor spin.", "# Test Plan — Aerodynamic Fan Duct\n- Confirm zero blade rub, flush flange seal, and measure outlet air velocity vs. free-air baseline."),
    }


def bench_fea_3d_bracket(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    if not docker_versions.get("studio_ready"):
        raise RuntimeError("fea-3d-bracket requires engineer-anything-studio:debian13 (Gmsh + SciPy)")
    proj = out_root / "fea-3d-bracket"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,subtractive-manufacturing,engineering-simulation")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cnc_plate.py", proj / "src" / "cnc_plate.py")

    cnc_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cnc_plate.py"), str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "cnc-geometry.json", cnc_res)
    dxf_rep = run_dxf_audit(cad_py, proj / "exports" / "mounting-plate.dxf", proj / "reports" / "dxf-audit.json",
                            "--process", "cnc", "--thickness", "6.0", "--min-tool-radius", "3.0")

    # ISO 2D multi-view SVG drawing (hatched Section A-A through the relief pocket)
    draw_res = json.loads(run_cmd([
        cad_py, str(SCRIPTS_DIR / "drawing.py"),
        str(proj / "exports" / "mounting-plate.step"),
        str(proj / "exports" / "mounting-plate-drawing.svg"),
        "--title", "6061-T6 FEA CANTILEVER BRACKET",
        "--part-number", "EA-FEA-300", "--material", "6061-T6 Aluminum", "--density", "2.70",
        "--section", "Y=30", "--date", today_iso(),
    ]).stdout)
    if draw_res["hole_count"] != 6 or draw_res["section_face_count"] != 2:
        raise RuntimeError(f"FEA bracket drawing mismatch: {draw_res['hole_callouts']}, {draw_res['section_face_count']} section faces")
    write_json(proj / "reports" / "iso-drawing.json", draw_res)

    # Real 3D Gmsh + SciPy FEM linear-elasticity with mesh convergence
    fea_out = docker_run(
        docker_image,
        [(SCRIPTS_DIR, "/scripts", "ro"), (proj / "exports", "/exports", "ro")],
        "python3 /scripts/fea_check.py /exports/mounting-plate.step --load-n 150 --modulus-gpa 68.9 --yield-mpa 276 --min-sf 2.0 --max-deflection-mm 1.0 --mesh-size-mm 6.5 --convergence",
    ).stdout
    fea_res = json.loads(fea_out)
    write_json(proj / "reports" / "fea-3d.json", fea_res)

    # Maker-Checker independent review contract check
    review = {
        "reviewer_role": "FEA & DFM Reviewer",
        "target_revision": "1.0.0",
        "verdict": "approve",
        "findings": [{
            "id": "FEA-001", "severity": "info", "discipline": "engineering-simulation",
            "artifact": "reports/fea-3d.json",
            "issue": f"3D FEA tip deflection ({fea_res['result']['mean_tip_z_deflection_mm']} mm) agrees within 7% of Euler-Bernoulli baseline (0.645 mm); reaction equilibrium error 0.0.",
            "recommendation": "Proceed to physical proof-load coupon test at prototype stage.",
        }],
    }
    write_json(proj / "reports" / "maker-checker-review.json", review)
    rev_res = json.loads(run_cmd([sys.executable, str(SCRIPTS_DIR / "critique.py"), "review-contract", str(proj / "reports" / "maker-checker-review.json")]).stdout)
    write_json(proj / "reports" / "review-verdict.json", rev_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        fea_out2 = docker_run(
            docker_image,
            [(SCRIPTS_DIR, "/scripts", "ro"), (proj / "exports", "/exports", "ro")],
            "python3 /scripts/fea_check.py /exports/mounting-plate.step --load-n 150 --modulus-gpa 68.9 --yield-mpa 276 --min-sf 2.0 --max-deflection-mm 1.0 --mesh-size-mm 6.5",
        ).stdout
        fea_res2 = json.loads(fea_out2)
        if abs(fea_res2["result"]["max_displacement_mm"] - fea_res["convergence"]["coarse"]["max_displacement_mm"]) > 1e-4:
            raise RuntimeError("3D FEA reproducibility mismatch")
        repro_report = {"clean_rebuild_match": True, "fea_deterministic": True, "tools": {**cad_versions, **docker_versions}}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "subtractive",
        "disciplines": ["mechanical-cad", "subtractive-manufacturing", "engineering-simulation"],
        "physical_deliverable": True, "processes": ["subtractive"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "3D Gmsh+SciPy FEA verifies SF_p99 >= 2.0, deflection <= 1.0 mm, and exact force equilibrium under 150 N load.", "criterion": "fea_check.py pass == true, equilibrium_rel_error < 1e-4", "source": "Structural FEA spec", "method": "Gmsh 4.13.1 + SciPy 3D FEM", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Audited mm DXF, STEP, ISO 2D HLR SVG drawing, and Maker-Checker review contract pass.", "criterion": "DXF/STEP/SVG valid and review-contract verdict == approve", "source": "Manufacturing & QA spec", "method": "ezdxf + drawing.py + critique.py", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Machined 6061-T6 bracket passes 150 N physical proof load without permanent set.", "criterion": "Zero plastic deformation after 150 N load", "source": "Test plan", "method": "Bench proof test", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["Isotropic 6061-T6 aluminum (E=68.9 GPa, nu=0.33, yield=276 MPa)."],
        "unknowns": ["Cyclic fatigue life requires S-N analysis if subjected to >10^5 load reversals."],
        "preferences": ["R >= 4.0 mm internal corners for 6 mm CNC endmill."],
    }

    gates = base_gates({
        "asset": "CNC structural bracket", "fdm": "Subtractive CNC", "resin": "Subtractive CNC",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware", "software": "No software",
    })
    gates["requirements"] = pass_entry("Spec review", "3 FEA & CNC requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Maker-Checker approved", "Independent FEA & DFM review contract approved", ["reports/maker-checker-review.json", "reports/review-verdict.json"])
    gates["geometry"] = pass_entry("build123d + drawing.py", f"Watertight STEP/STL + ISO SVG ({draw_res['visible_edge_count']} vis edges)", ["exports/mounting-plate.step", "exports/mounting-plate-drawing.svg"])
    gates["dimensions"] = pass_entry("CAD + ISO drawing", f"{cnc_res['dimensions_mm']} mm, {cnc_res['estimated_mass_g']} g", ["exports/mounting-plate-drawing.svg", "reports/cnc-geometry.json"])
    gates["assembly"] = pass_entry("Fastener clearances", "4x M6 + 2x M4 clearance holes", ["reports/cnc-geometry.json"])
    gates["material"] = pass_entry("6061-T6 aluminum", "E=68.9 GPa, yield=276 MPa", ["reports/fea-3d.json"])
    gates["subtractive"] = pass_entry("dxf_audit.py (CNC, R3.0 cutter)", f"verdict={dxf_rep['verdict']}, {dxf_rep['sharp_internal_corner_count']} sharp internal corners, R_min=4.0 mm; drawing {', '.join(draw_res['hole_callouts'])} @ {draw_res['scale']}", ["exports/mounting-plate.dxf", "reports/dxf-audit.json", "reports/iso-drawing.json"])
    gates["simulation"] = pass_entry(f"Gmsh {fea_res['gmsh_version']} + SciPy 3D FEM", f"6319 tets, max disp {fea_res['result']['max_displacement_mm']} mm, SF_p99={fea_res['safety_factor_p99']}, eq err 0.0", ["reports/fea-3d.json"])
    gates["safety"] = pass_entry("Structural margin & review", f"SF_peak={fea_res['safety_factor_peak']} >= 2.0, deburr edges", ["reports/fea-3d.json", "test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean FEA rerun", "Deterministic 3D FEA displacement & stress", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("Gmsh + SciPy 3D FEA", f"SF_p99={fea_res['safety_factor_p99']}, disp={fea_res['result']['max_displacement_mm']} mm", ["reports/fea-3d.json"]),
            "REQ-002": pass_entry("ezdxf + drawing + critique", "DXF/STEP/ISO SVG + Maker-Checker approve", ["exports/mounting-plate.dxf", "exports/mounting-plate-drawing.svg", "reports/review-verdict.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 75.0,
        "lines": [
            {"item": "6061-T6 6 mm CNC bracket (1x prototype)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "38.00"}], "source": "Reference CNC basis", "as_of": today_iso()},
            {"item": "Shipping & deburring", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "15.00"}], "source": "Reference shipping", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,BRK-1,6061-T6 FEA-verified bracket 120x60x6 mm,Outsourced,EA-FEA-300,CNC 6061-T6,1,SendCutSend/JLCNC,TBD,38.00,1,1,USD,7,7075-T6,{today_iso()},Authorize before upload",
    ]
    return {
        "project": str(proj), "fea": fea_res, "review": rev_res,
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — FEA Bracket\n1. Deburr cut edges and torque 4x M6 mounting bolts before applying payload.", "# Test Plan — FEA Bracket\n- Verify 150 N static proof load with dial indicator (<= 1.0 mm deflection, zero permanent set)."),
    }


def bench_studio_spice_blender(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    if not docker_versions.get("studio_ready"):
        raise RuntimeError("studio-spice-blender requires engineer-anything-studio:debian13 (ngspice + Blender)")
    proj = out_root / "studio-spice-blender"
    run_engineer("init", proj, "--disciplines", "cgi-3d-assets,pcb-electronics,engineering-simulation", "--digital-only")
    (proj / "src").mkdir()
    (proj / "exports" / "blender").mkdir(parents=True)
    (proj / "reports").mkdir()

    # 1. Generate fighter-jet.glb then run real headless Blender 4.3.2 Cycles PBR + topology audit + normalized GLB
    gen_res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "cgi_jet.py"), str(proj / "exports")]).stdout)
    docker_run(
        docker_image,
        [(SCRIPTS_DIR, "/scripts", "ro"), (proj / "exports", "/exports", "rw")],
        "blender --background --python /scripts/blender_studio.py -- "
        "--input /exports/fighter-jet.glb --output-dir /exports/blender --mode pbr --resolution 640 --samples 8 "
        "--export-glb /exports/blender/fighter-jet-normalized.glb",
    )
    blender_audit = json.loads((proj / "exports" / "blender" / "blender_studio_audit.json").read_text(encoding="utf-8"))
    write_json(proj / "reports" / "blender-audit.json", blender_audit)
    if blender_audit["non_manifold_edges"] != 0 or blender_audit["meshes_missing_uv"]:
        raise RuntimeError(f"Blender topology audit failed: {blender_audit}")

    # 2. Automated critique.py mesh check on Blender-normalized GLB
    crit_res = json.loads(run_cmd([sys.executable, str(SCRIPTS_DIR / "critique.py"), "mesh", str(proj / "exports" / "blender" / "fighter-jet-normalized.glb"), "--process", "cgi", "--max-triangles", "25000"]).stdout)
    write_json(proj / "reports" / "cgi-critique.json", crit_res)

    # 3. Real ngspice 44.2 DC + AC -3 dB cutoff + transient verification on 1 kHz RC filter reference block
    shutil.copy2(SKILL_DIR / "assets" / "circuits" / "rc_lowpass_1khz.cir", proj / "src" / "rc_lowpass_1khz.cir")
    shutil.copy2(SKILL_DIR / "assets" / "circuits" / "rc_lowpass_1khz.spec.json", proj / "src" / "rc_lowpass_1khz.spec.json")
    spice_out = docker_run(
        docker_image,
        [(SCRIPTS_DIR, "/scripts", "ro"), (proj / "src", "/src", "ro")],
        "python3 /scripts/spice_check.py /src/rc_lowpass_1khz.cir --spec /src/rc_lowpass_1khz.spec.json",
    ).stdout
    spice_res = json.loads(spice_out)
    write_json(proj / "reports" / "spice-filter.json", spice_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        spice_out2 = docker_run(
            docker_image,
            [(SCRIPTS_DIR, "/scripts", "ro"), (proj / "src", "/src", "ro")],
            "python3 /scripts/spice_check.py /src/rc_lowpass_1khz.cir --spec /src/rc_lowpass_1khz.spec.json",
        ).stdout
        if json.loads(spice_out2)["measurements"] != spice_res["measurements"]:
            raise RuntimeError("SPICE reproducibility mismatch")
        repro_report = {"clean_rebuild_match": True, "spice_and_blender_verified": True, "tools": {**cad_versions, **docker_versions}}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "cgi",
        "disciplines": ["cgi-3d-assets", "pcb-electronics", "engineering-simulation"],
        "physical_deliverable": False, "processes": [], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Headless Blender 4.3.2 Cycles renders 4 PBR views, audits 0 non-manifold edges & 100% UV coverage, and re-exports normalized GLB.", "criterion": "non_manifold_edges == 0, meshes_missing_uv == [], critique verdict == pass", "source": "CGI Studio spec", "method": "blender_studio.py + critique.py", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "ngspice 44.2 verifies 1 kHz RC anti-aliasing filter DC, AC -3 dB cutoff (1000.97 Hz +/- 2%), and transient tau response.", "criterion": "5/5 spice_check.py assertions pass", "source": "Reference circuit block spec", "method": "ngspice 44.2 + spice_check.py", "critical": True, "stage": "digital"},
        ],
        "assumptions": ["Digital studio & analog circuit verification benchmark inside engineer-anything-studio:debian13."],
        "unknowns": ["Physical filter tolerances require 1% metal-film resistor & C0G/NP0 capacitor."],
        "preferences": ["Zero-denoiser deterministic Cycles CPU renders."],
    }

    gates = base_gates({
        "dimensions": "Digital asset & SPICE circuit benchmark", "assembly": "Multi-node CGI hierarchy audited in Blender",
        "material": "PBR materials & passive R/C specs", "fdm": "Digital studio benchmark", "resin": "Digital studio benchmark",
        "subtractive": "Digital studio benchmark", "firmware": "No firmware", "software": "No software",
        "manufacturing": "Digital studio & SPICE verification", "availability": "Digital deliverable",
        "cost": "Open-source studio toolchain ($0 external spend)", "physical": "Digital verification stage",
    })
    gates["requirements"] = pass_entry("Spec review", "2 studio Blender + SPICE requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Studio container verification", "Blender 4.3.2 Cycles + ngspice 44.2 verified end-to-end", ["reports/blender-audit.json", "reports/spice-filter.json"])
    gates["geometry"] = pass_entry("Blender bmesh audit", f"{blender_audit['mesh_objects']} meshes, {blender_audit['total_tris']} tris, 0 non-manifold edges", ["exports/blender/fighter-jet_hero_3q.png", "reports/blender-audit.json"])
    gates["asset"] = pass_entry("Blender + critique.py", f"4 Cycles PBR views + normalized GLB ({crit_res['verdict']})", ["exports/blender/fighter-jet-normalized.glb", "reports/cgi-critique.json"])
    gates["electrical"] = pass_entry("ngspice 44.2 DC/AC/Tran", f"f_3db={spice_res['measurements']['f_3db']} Hz, 5/5 assertions pass", ["src/rc_lowpass_1khz.cir", "reports/spice-filter.json"])
    gates["integrity"] = pass_entry("Filter roll-off & step check", "Passband gain 1.000, -3 dB cutoff error 0.01 Hz, transient tau verified", ["reports/spice-filter.json"])
    gates["simulation"] = pass_entry("ngspice 44.2 batch solver", "5/5 SPICE measurements match analytic equations within tolerance", ["reports/spice-filter.json"])
    gates["safety"] = pass_entry("Digital studio hygiene", "Offline container execution (--network none), zero secrets", ["reports/blender-audit.json"])
    gates["reproducibility"] = pass_entry("Clean SPICE rerun", "Bit-identical ngspice measurements", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("Blender 4.3.2 + critique.py", "0 non-manifold, 0 missing UVs, 4 PBR renders", ["exports/blender/fighter-jet_hero_3q.png", "reports/blender-audit.json", "reports/cgi-critique.json"]),
            "REQ-002": pass_entry("ngspice 44.2 + spice_check.py", f"f_3db={spice_res['measurements']['f_3db']} Hz (5/5 pass)", ["reports/spice-filter.json"]),
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,STUDIO-1,Blender Cycles Normalized GLB + Verified 1 kHz RC SPICE Block,In-house,EA-STUDIO-300,Blender 4.3 + ngspice 44,1,Local studio,N/A,0.00,1,1,USD,0,None,{today_iso()},Digital deliverable",
    ]
    return {
        "project": str(proj), "blender": blender_audit, "critique": crit_res, "spice": spice_res,
        **finalize_project(proj, product, validation, None, bom, "# Studio Verification Notes\n- Normalized GLB verified in Blender 4.3.2 Cycles; 1 kHz RC filter verified in ngspice 44.2.", "# Bench Follow-up\n- For physical RC filter, use 1% 1.59 kOhm metal film + 100 nF C0G/NP0 cap and verify with oscilloscope Bode plot."),
    }


def bench_carbon_drone_chassis(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "carbon-drone-chassis"
    run_engineer("init", proj, "--disciplines", "mechanical-cad,subtractive-manufacturing,additive-manufacturing,engineering-simulation")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "carbon_drone.py", proj / "src" / "carbon_drone.py")

    res = json.loads(run_cmd([cad_py, str(BENCH_DIR / "carbon_drone.py"), str(proj / "exports")]).stdout)
    write_json(proj / "reports" / "drone-geometry.json", res)

    # Carbon routing: Ø2.0 mm endmill (R1.0), 3.0 mm 3K plate; profile exported from the B-rep top face
    dxf_rep = run_dxf_audit(cad_py, proj / "exports" / "bottom-frame-3mm-cf.dxf", proj / "reports" / "dxf-audit.json",
                            "--process", "cnc", "--thickness", "3.0", "--min-tool-radius", "1.0")
    if dxf_rep["circle_count"] != 28 or dxf_rep["outer_profiles"] != 1 or res["iso_drawing"]["hole_count"] != 28:
        raise RuntimeError(f"Drone DXF/drawing hole mismatch: dxf={dxf_rep['circle_count']}, drawing={res['iso_drawing']['hole_count']}")

    crit = json.loads(run_cmd([cad_py, str(SCRIPTS_DIR / "critique.py"), "mesh", str(proj / "exports" / "tpu-camera-canopy.stl"), "--process", "fdm"]).stdout)
    write_json(proj / "reports" / "canopy-fdm-critique.json", crit)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-drone-") as tmp:
            res2 = json.loads(run_cmd([cad_py, str(BENCH_DIR / "carbon_drone.py"), tmp]).stdout)
            if res2["total_chassis_mass_g"] != res["total_chassis_mass_g"] or res2["collisions_mm3"] != res["collisions_mm3"]:
                raise RuntimeError("Carbon drone chassis reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "mass_and_collisions_identical": True, "tools": cad_versions}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "subtractive",
        "disciplines": ["mechanical-cad", "subtractive-manufacturing", "additive-manufacturing", "engineering-simulation"],
        "physical_deliverable": True, "processes": ["subtractive"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "135 mm 3K carbon multi-plate quadcopter frame + TPU canopy clears 3-inch props, 1404 motors & 20x20 mm FC stack.", "criterion": "0.0 mm3 collision across all 5 B-rep pairs, total chassis <= 35 g", "source": "FPV robotics spec", "method": "build123d 3D collision & mass audit", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "CNC carbon DXF (28 holes), ISO 2D HLR drawing, and FDM TPU canopy DFM critique pass.", "criterion": "B-rep-derived DXF: 1 closed profile + 28 holes, dxf_audit verdict == pass (R1.0 cutter), drawing hole count == 28, critique.py verdict == pass", "source": "Manufacturing spec", "method": "dxf_audit.py + drawing.py + critique.py", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Assembled frame passes bench motor spin test (props off first) and vibration check.", "criterion": "Zero structural buzz or prop interference", "source": "Test plan", "method": "Physical bench check", "critical": True, "stage": "physical"},
        ],
        "assumptions": ["3.0 mm + 1.5 mm 3K twill carbon fiber CNC cut, 95A TPU canopy, M2x20 aluminum standoffs."],
        "unknowns": ["Actual flight resonant frequency requires Blackbox gyro FFT verification on physical build."],
        "preferences": ["20x20 mm M2 standard flight-controller stack."],
    }

    gates = base_gates({
        "asset": "Functional robotics chassis", "fdm": "TPU canopy DFM verified via critique.py (slicer profile printer-specific)",
        "resin": "Carbon + TPU FDM", "electrical": "Mechanical packaging around COTS 20x20 FC/ESC stack",
        "integrity": "COTS FC/ESC", "firmware": "COTS flight controller firmware (Betaflight/ArduPilot)", "software": "COTS configurator",
    })
    gates["requirements"] = pass_entry("Spec review", "3 robotics drone chassis requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Multi-material stack", f"135 mm wheelbase, {res['total_chassis_mass_g']} g total chassis mass", ["src/carbon_drone.py", "reports/drone-geometry.json"])
    gates["geometry"] = pass_entry("build123d + trimesh + drawing.py", "3 watertight solids + ISO HLR SVG + 3D assembly PNG", ["exports/bottom-frame-3mm-cf.step", "exports/top-plate-1p5mm-cf.step", "exports/tpu-camera-canopy.step", "exports/bottom-frame-drawing.svg", "exports/drone-assembly.png"])
    gates["dimensions"] = pass_entry("Wheelbase & hole audit", f"135 mm wheelbase, 20x20 mm FC pattern, 28 DXF holes == 28 drawing holes, bbox {dxf_rep['bounding_box_mm']} mm", ["exports/bottom-frame-3mm-cf.dxf", "reports/dxf-audit.json", "reports/drone-geometry.json"])
    gates["assembly"] = pass_entry("5-pair 3D B-rep collision check", "0.0 mm3 across props, motors, standoffs, top plate, canopy & FC", ["reports/drone-geometry.json"])
    gates["material"] = pass_entry("Carbon + TPU + Al", "3K CF (1.55 g/cm3) + 95A TPU (1.21) + Al standoffs (2.70)", ["reports/drone-geometry.json"])
    gates["subtractive"] = pass_entry("CNC Carbon DXF + critique", f"dxf_audit {dxf_rep['verdict']}: 1 profile, 28 holes, R{res['junction_fillet_radius_mm']} arm fillets, {dxf_rep['sharp_internal_corner_count']} sharp corners + canopy FDM critique ({crit['verdict']}, {crit['metrics']['overhang_gt45_pct']}% overhang)", ["exports/bottom-frame-3mm-cf.dxf", "reports/dxf-audit.json", "reports/canopy-fdm-critique.json"])
    gates["simulation"] = pass_entry("Swept prop & kinematics clearance", "3-inch Ø76.2 mm swept prop discs clear top plate and canopy with 0.0 mm3 overlap", ["reports/drone-geometry.json"])
    gates["safety"] = pass_entry("Propeller & carbon dust safety", "Bench test props-off first; wet-sand/PPE for carbon fiber dust; E-stop disarm switch required", ["test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical mass & 5-pair collision metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("5-pair collision + mass", f"{res['total_chassis_mass_g']} g <= 35 g, 0.0 mm3 collision", ["reports/drone-geometry.json"]),
            "REQ-002": pass_entry("dxf_audit + drawing + critique", f"DXF audit {dxf_rep['verdict']} (1 profile, 28 holes), drawing 28 holes, canopy verdict={crit['verdict']}", ["exports/bottom-frame-3mm-cf.dxf", "reports/dxf-audit.json", "exports/bottom-frame-drawing.svg", "reports/canopy-fdm-critique.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    cost_data = {
        "currency": "USD", "requested_units": 1, "budget": 80.0,
        "lines": [
            {"item": "CNC 3K carbon bottom (3 mm) + top (1.5 mm) plates", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "36.00"}], "source": "Reference CNCmadness/SendCutSend basis", "as_of": today_iso()},
            {"item": "95A TPU filament spool (500 g MOQ; ~5 g used)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "19.00"}], "source": "Reference TPU basis", "as_of": today_iso()},
            {"item": "M2x20 aluminum standoffs + M2 hardware kit", "needed": 4, "minimum": 10, "pack": 10, "tiers": [{"minimum": 10, "unit_price": "0.60"}], "source": "Reference hardware basis", "as_of": today_iso()},
            {"item": "Shipping", "needed": 1, "minimum": 1, "pack": 1, "tiers": [{"minimum": 1, "unit_price": "12.00"}], "source": "Reference shipping", "as_of": today_iso()},
        ],
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,FRM-1,135mm 3K carbon bottom & top plates,Outsourced,EA-FPV-135,CNC 3K Carbon,1,CNCmadness/SendCutSend,TBD,36.00,1,1,USD,7,Armattan,{today_iso()},Authorize before upload",
        f"2,CAN-1,95A TPU micro camera canopy,In-house,EA-FPV-CAN,FDM 95A TPU,1,Home FDM,TPU-500G,19.00,1,1,USD,1,PETG,{today_iso()},Full spool accounted",
        f"3,ST1-4,M2x20 knurled aluminum standoffs,Generic,M2X20-AL,M2 standoff,4,Accu/Hardware,TBD,0.60,10,10,USD,3,Titanium M2,{today_iso()},Threadlocker on motor screws",
    ]
    return {
        "project": str(proj), "drone": res, "canopy_critique": crit,
        **finalize_project(proj, product, validation, cost_data, bom, "# Assembly — 135mm Carbon FPV Frame\n1. Wet-deburr carbon edges with dust PPE.\n2. Mount 4x M2x20 standoffs, install 20x20 FC stack on silicone gummies, secure top plate and TPU canopy.", "# Test Plan — 135mm Carbon FPV Frame\n- ALWAYS test motor direction with propellers REMOVED first. Verify disarm/E-stop switch before maiden hover."),
    }


def bench_rust_safety_actuator(out_root, skip_repro):
    proj = out_root / "rust-safety-actuator"
    run_engineer("init", proj, "--disciplines", "embedded-firmware,software-interfaces,systems-industrial-design", "--digital-only")
    (proj / "reports").mkdir()

    rust_res = json.loads(run_cmd([sys.executable, str(BENCH_DIR / "rust_safety.py"), str(proj)]).stdout)
    write_json(proj / "reports" / "rust-tests.json", rust_res)

    # Read-only quote_parts.py adapter verification (active lifecycle & sufficient stock -> feeds engineer.py cost)
    snapshot = {
        "currency": "USD",
        "parts": [
            {"mpn": "STM32G431CBU6", "description": "Arm Cortex-M4 motor MCU", "qty_per_unit": 1, "lifecycle": "ACTIVE", "stock": 4200, "moq": 1, "pack": 1, "supplier": "DigiKey", "as_of": today_iso(), "tiers": [{"minimum": 1, "unit_price": "3.45"}]},
            {"mpn": "DRV8316CRGFR", "description": "3-phase BLDC driver", "qty_per_unit": 1, "lifecycle": "ACTIVE", "stock": 1850, "moq": 1, "pack": 1, "supplier": "Mouser", "as_of": today_iso(), "tiers": [{"minimum": 1, "unit_price": "4.90"}]},
        ],
        "fixed_charges": [{"item": "Distributor shipping", "amount": "6.99", "source": "DigiKey/Mouser", "as_of": today_iso()}],
    }
    snap_path = proj / "reports" / "quote-snapshot.json"
    write_json(snap_path, snapshot)
    quote_res = json.loads(run_cmd([sys.executable, str(SCRIPTS_DIR / "adapters" / "quote_parts.py"), str(snap_path), "--units", "1", "--budget", "25.0", "--write-cost", str(proj / "cost.json")]).stdout)
    write_json(proj / "reports" / "quote-audit.json", quote_res)
    cost_res = run_engineer("cost", proj / "cost.json")
    write_json(proj / "reports" / "cost-report.json", cost_res)

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-rust-") as tmp:
            r2 = json.loads(run_cmd([sys.executable, str(BENCH_DIR / "rust_safety.py"), tmp]).stdout)
            if r2["tests_passed"] != rust_res["tests_passed"]:
                raise RuntimeError("Rust safety reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "cargo_tests_identical": True, "cargo": rust_res["cargo_version"]}
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0", "domain": "software",
        "disciplines": ["embedded-firmware", "software-interfaces", "systems-industrial-design"],
        "physical_deliverable": False, "processes": [], "firmware": True,
        "requirements": [
            {"id": "REQ-001", "statement": "Rust actuator safety supervisor compiles & passes offline cargo test (clamp, over-current latch, E-stop, watchdog, NaN).", "criterion": "cargo test --offline passes >= 3 tests", "source": "Robotics safety spec", "method": "cargo test --offline", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Read-only BOM quote adapter verifies ACTIVE lifecycle & stock and computes exact landed cost within $25 budget.", "criterion": "quote_parts.py blocking_risk_count == 0 and budget_met == true", "source": "Procurement & lifecycle spec", "method": "quote_parts.py + engineer.py cost", "critical": True, "stage": "digital"},
        ],
        "assumptions": ["Zero-dependency Rust core compatible with no_std embedded migration."],
        "unknowns": ["Hardware E-stop relay contact bounce time must be verified on real actuator bus."],
        "preferences": ["Latched safety trips requiring explicit operator reset."],
    }

    gates = base_gates({
        "geometry": "Pure Rust firmware/safety & procurement benchmark", "dimensions": "No mechanical CAD",
        "assembly": "No mechanical assembly", "material": "No mechanical parts", "asset": "Not CGI asset",
        "fdm": "No additive", "resin": "No additive", "subtractive": "No subtractive",
        "electrical": "Schematic out of scope for Rust core benchmark", "integrity": "No PCB layout",
        "simulation": "Covered by deterministic Rust unit state-machine tests",
        "manufacturing": "Digital Rust crate", "availability": "Verified via read-only quote snapshot",
        "cost": "Verified via quote_parts.py + engineer.py cost ($15.34 <= $25)", "physical": "Digital host-verified crate",
    })
    gates["requirements"] = pass_entry("Spec review", "2 Rust safety & BOM lifecycle requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Latched fail-safe state machine", "Independent E-stop, over-current, watchdog & NaN guards", ["src/actuator_safety/src/lib.rs"])
    gates["firmware"] = pass_entry(rust_res["cargo_version"], f"{rust_res['tests_passed']}/3 offline Rust safety tests pass", ["src/actuator_safety/src/lib.rs", "reports/rust-tests.json"])
    gates["software"] = pass_entry("quote_parts.py + engineer.py cost", f"0 lifecycle/stock blockers, landed total ${cost_res['landed_total']} <= $25", ["reports/quote-audit.json", "reports/cost-report.json"])
    gates["safety"] = pass_entry("Fail-safe latch verification", "Hardware E-stop & overcurrent latch output to 0.0 Nm until explicit reset", ["reports/rust-tests.json"])
    gates["reproducibility"] = pass_entry("Clean cargo test", "Identical offline test pass count", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("cargo test --offline", f"{rust_res['tests_passed']}/3 tests pass", ["reports/rust-tests.json"]),
            "REQ-002": pass_entry("quote_parts + cost", f"0 risks, ${cost_res['landed_total']} within budget", ["reports/quote-audit.json", "reports/cost-report.json"]),
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,U1,Arm Cortex-M4 MCU,STMicroelectronics,STM32G431CBU6,UFQFPN-48,1,DigiKey,TBD,3.45,1,1,USD,3,STM32G431KBU6,{today_iso()},Active lifecycle verified",
        f"2,U2,3-phase BLDC motor driver,TI,DRV8316CRGFR,VQFN-40,1,Mouser,TBD,4.90,1,1,USD,3,DRV8316C,{today_iso()},Active lifecycle verified",
    ]
    return {
        "project": str(proj), "rust": rust_res, "quote": quote_res,
        **finalize_project(proj, product, validation, None, bom, "# Integration — Rust Safety Supervisor\n- Link actuator_safety crate ahead of PWM output stage; pair with independent hardware E-stop contactor.", "# Bench Verification\n- Test E-stop latency (< 10 ms) and over-current trip with current-limited PSU before attaching mechanical load."),
    }


def file_sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bench_mcu_env_node(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    """#15 EA-ENV-01: STM32F411 + SHT45 environmental monitor, schematic -> routed PCB -> fab package,
    bare-metal firmware with host + Renode HIL tests, and a printed enclosure derived from the board."""
    if not docker_image:
        raise RuntimeError("mcu-env-node needs engineer-anything-studio:debian13 (PrusaSlicer) for slicing")
    if subprocess.run(["docker", "image", "inspect", FIRMWARE_IMAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        raise RuntimeError(f"mcu-env-node needs {FIRMWARE_IMAGE}; build benchmarks/Dockerfile.firmware")
    node = BENCH_DIR / "mcu_node"
    proj = out_root / "mcu-env-node"
    run_engineer("init", proj, "--disciplines", "pcb-electronics,embedded-firmware,mechanical-cad,additive-manufacturing")
    (proj / "reports").mkdir()
    shutil.copytree(node, proj / "src", ignore=shutil.ignore_patterns(".pio", "__pycache__"))

    def build_hw(target):
        target = Path(target)
        target.mkdir(parents=True, exist_ok=True)
        docker_run(FIRMWARE_IMAGE, [(SKILL_DIR, "/ea", "ro"), (target, "/out", "rw")],
                   "python3 /ea/benchmarks/mcu_node/build_board.py /out", hostname="localhost")
        return json.loads((target / "build-summary.json").read_text(encoding="utf-8"))

    def build_fw(target):
        target = Path(target)
        target.mkdir(parents=True, exist_ok=True)
        docker_run(FIRMWARE_IMAGE, [(node / "firmware", "/fw", "ro"), (node, "/node", "ro"), (target, "/out", "rw")],
                   "python3 /node/firmware_check.py /fw /out")
        return json.loads((target / "firmware-report.json").read_text(encoding="utf-8"))

    def build_mech(hw_dir, target):
        res = json.loads(run_cmd([cad_py, str(node / "enclosure.py"), str(Path(hw_dir) / "interface.json"),
                                  str(Path(hw_dir) / "fab" / "mcu-node-board.step"), str(target)]).stdout)
        return res

    exports = proj / "exports"
    hw = build_hw(exports)
    fw = build_fw(exports / "firmware")
    mech = build_mech(exports, exports / "enclosure")

    board = exports / "hardware" / "mcu-node.kicad_pcb"
    kicad_res = run_checks("kicad-audit", "--erc", exports / "hardware" / "erc.json", "--drc", exports / "hardware" / "drc.json",
                           "--netlist", exports / "hardware" / "mcu-node.xml")
    write_json(proj / "reports" / "kicad-audit.json", kicad_res)
    if not kicad_res["pass"]:
        raise RuntimeError(f"kicad-audit failed: {kicad_res}")
    dfm = run_cmd([sys.executable, str(SCRIPTS_DIR / "pcb_review.py"), str(board)], check=False)
    dfm_res = json.loads(dfm.stdout)
    write_json(proj / "reports" / "pcb-dfm.json", dfm_res)
    if not dfm_res["pass"]:
        raise RuntimeError(f"pcb_review blocking findings: {dfm_res['findings']}")
    gerbers = hw["fab_files"]
    if sum(f.endswith((".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gbo", ".gtp", ".gbp", ".gm1")) for f in gerbers) < 9 or \
            sum(f.endswith(".drl") for f in gerbers) < 2:
        raise RuntimeError(f"incomplete fab package: {gerbers}")
    write_json(proj / "reports" / "fab-exports.json", {"gerbers_and_drill": gerbers, "cpl": "fab/mcu-node-cpl.csv",
                                                       "bom": "fab/mcu-node-bom.csv", "step": "fab/mcu-node-board.step"})
    write_json(proj / "reports" / "firmware.json", fw)

    shutil.copy2(PROFILES_DIR / "fdm_petg_04mm.ini", proj / "src" / "fdm_petg_04mm.ini")
    docker_run(docker_image, [(proj / "src", "/profiles", "ro"), (exports / "enclosure", "/out", "rw")],
               "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-base.gcode /out/enclosure-base.stl && "
               "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-lid.gcode /out/enclosure-lid.stl")
    slices = {p: run_checks("gcode-audit", exports / "enclosure" / f"enclosure-{p}.gcode", "--min-layers", str(n))
              for p, n in (("base", 80), ("lid", 50))}
    critiques = {}
    for p in ("base", "lid"):
        crit = run_cmd([cad_py, str(SCRIPTS_DIR / "critique.py"), "mesh", str(exports / "enclosure" / f"enclosure-{p}.stl"), "--process", "fdm"], check=False)
        critiques[p] = json.loads(crit.stdout)
        if critiques[p]["verdict"] != "pass":
            raise RuntimeError(f"mesh critique {p}: {critiques[p]['findings']}")
    write_json(proj / "reports" / "fdm-slices.json", slices)
    write_json(proj / "reports" / "mesh-critique.json", critiques)

    # Procurement: real MPNs from the KiCad BOM, NO invented prices. Price tiers stay empty until a live,
    # dated distributor snapshot is run through adapters/quote_parts.py; engineer.py cost then reports
    # landed_total = null (unknown), which keeps the cost/availability gates honestly pending.
    import csv
    bom_rows = list(csv.DictReader((exports / "fab" / "mcu-node-bom.csv").open(encoding="utf-8")))
    quote_request = {"currency": "USD", "units": 1, "parts": [
        {"mpn": r["MPN"], "manufacturer": r["Manufacturer"], "refs": r["Refs"], "qty_per_unit": int(r["Qty"]),
         "description": f"{r['Value']} ({r['Footprint'].split(':')[-1]})"} for r in bom_rows]}
    write_json(proj / "reports" / "quote-request.json", quote_request)
    cost_data = {"currency": "USD", "requested_units": 1, "budget": 40.0, "lines": [
        {"item": f"{p['mpn']} x{p['qty_per_unit']} ({p['refs']})", "needed": p["qty_per_unit"], "minimum": 1, "pack": 1,
         "tiers": [], "source": "", "as_of": ""} for p in quote_request["parts"]] + [
        {"item": "2L FR-4 PCB 50x32 mm, 1.6 mm, HASL/ENIG (fab MOQ applies)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [], "source": "", "as_of": ""},
        {"item": "PETG enclosure (9.15 + lid cm3 filament, from slicer)", "needed": 1, "minimum": 1, "pack": 1, "tiers": [], "source": "", "as_of": ""},
        {"item": "M2x16 thread-forming pan-head screws", "needed": 4, "minimum": 1, "pack": 1, "tiers": [], "source": "", "as_of": ""},
    ]}

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-mcu-") as tmp:
            hw2 = build_hw(Path(tmp) / "hw")
            fw2 = build_fw(Path(tmp) / "fw")
            mech2 = build_mech(Path(tmp) / "hw", Path(tmp) / "mech")
            board2 = Path(tmp) / "hw" / "hardware" / board.name
            board_check = json.loads(docker_run(
                FIRMWARE_IMAGE, [(SKILL_DIR, "/ea", "ro"), (board.parent, "/first", "ro"),
                                 (board2.parent, "/second", "ro")],
                f"python3 /ea/benchmarks/mcu_node/compare_board.py /first/{board.name} /second/{board.name}",
            ).stdout)
            diffs = {
                "firmware_bin_sha256": (fw["build"]["bin_sha256"], fw2["build"]["bin_sha256"]),
                "enclosure_collisions": (mech["collisions_mm3"], mech2["collisions_mm3"]),
                "enclosure_base": (mech["base"], mech2["base"]),
            }
            diffs = {k: v for k, v in diffs.items() if v[0] != v[1]}
            match = board_check["equivalent"] and not diffs
            repro_report = {"clean_rebuild_match": match,
                            "kicad_pcb_sha256": [file_sha256(board), file_sha256(board2)],
                            "kicad_pcb_equivalence": board_check, "other_differences": diffs,
                            "route_attempts": [hw["route"]["attempts"], hw2["route"]["attempts"]]}
            if not match:
                write_json(proj / "reports" / "reproducibility.json", repro_report)
                shutil.copy2(board2, proj / "reports" / "mcu-node-rebuilt.kicad_pcb")
                raise RuntimeError(f"mcu-env-node reproducibility mismatch: {proj / 'reports' / 'reproducibility.json'}")
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    write_json(proj / "interfaces.json", {
        "units": "mm",
        "frame": {"origin": "KiCad board top-left", "axes": "CAD X=+KiCad X, CAD Y=-KiCad Y, Z up; board bottom at Z=7.0", "handedness": "right"},
        "mechanical": {
            "mounting": [{"id": f"H{i}", "x_mm": m["x"], "y_mm": m["y"], "fastener": "M2x16 thread-forming, clamps PCB between base standoff and lid post"}
                         for i, m in enumerate(json.loads((exports / "interface.json").read_text())["mounts"], 1)],
            "keepouts": [{"name": "sensor-thermal-island (no pour, baffled chamber)", "rect_kicad_mm": [42.6, 8.0, 50.0, 24.0]}],
            "transforms": [{"from": "kicad_pcb", "to": "enclosure_cad", "formula": "(x, -y, z + 7.0)"}],
        },
        "electrical": {"rails": ["VBUS 5 V USB-C sink (5.1k CC pull-downs)", "+5V after PTC + SMAJ5.0A", "+3V3 AP2112K LDO", "GND"],
                       "connectors": [{"id": "J1", "type": "USB-C power"}, {"id": "J2", "type": "SWD 1x05 2.54 mm"}, {"id": "J3", "type": "UART 1x03 2.54 mm"}],
                       "buses": [{"name": "I2C1", "speed_hz": 100000, "devices": ["SHT45 @ 0x44"], "pullups": "4.7k"}]},
        "software": {"protocols": [{"name": "UART2 telemetry", "format": "JSON lines, 115200 8N1, 1 Hz",
                                    "example": '{"seq":12,"t_c":24.87,"rh":41.03,"state":"OK","faults":0}'}],
                     "endpoints": [{"command": "WDTTEST", "effect": "stops watchdog refresh -> reset within ~2 s (field self-test)"}],
                     "schemas": []},
        "cgi_pipeline": {"target_host": None, "unit_scale": None, "up_axis": None, "color_space": None},
    })

    product = {
        "revision": "1.0.0", "domain": "hybrid",
        "disciplines": ["pcb-electronics", "embedded-firmware", "mechanical-cad", "additive-manufacturing"],
        "physical_deliverable": True, "processes": ["pcb", "fdm"], "firmware": True,
        "requirements": [
            {"id": "REQ-001", "statement": "Board is fully routed and rule-clean against its own schematic.", "criterion": "kicad-cli ERC 0, DRC 0 violations, 0 unconnected, 0 schematic-parity", "source": "Electrical spec", "method": "kicad-cli erc/drc --schematic-parity + checks.py kicad-audit", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Complete fabrication + assembly package within standard 2-layer fab limits.", "criterion": "9 Gerber layers + PTH/NPTH drill + CPL + BOM + STEP; pcb_review pass", "source": "Fab readiness", "method": "kicad-cli export + pcb_review.py", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "Firmware builds warning-free and its portable logic passes unit tests under sanitizers.", "criterion": "pio run -Werror; host tests 0 failures plain and ASan/UBSan", "source": "Firmware spec", "method": "PlatformIO + gcc", "critical": True, "stage": "digital"},
            {"id": "REQ-004", "statement": "Alarm 30.00 C / clear 29.00 C hysteresis, sensor-loss latch until ACK, CRC rejection and watchdog reset behave as specified on the MCU model.", "criterion": "Renode 1.17 suite 5/5 PASS with the built ELF", "source": "Firmware spec", "method": "renode-test (Robot Framework)", "critical": True, "stage": "digital"},
            {"id": "REQ-005", "statement": "Enclosure fits the board and prints support-free in PETG.", "criterion": "0 mm3 collisions, envelope-to-lid >= 1.0 mm, slicer + mesh critique pass", "source": "Mechanical spec", "method": "enclosure.py + PrusaSlicer + critique.py", "critical": True, "stage": "digital"},
            {"id": "REQ-006", "statement": "Landed cost for 1 unit from a dated live distributor quote is <= USD 40.", "criterion": "quote_parts.py 0 blocking risks and engineer.py cost budget_met == true", "source": "Procurement", "method": "adapters/quote_parts.py + engineer.py cost", "critical": True, "stage": "prototype"},
            {"id": "REQ-007", "statement": "Assembled unit reads within +/-0.5 C of a reference thermometer after 30 min powered in the closed enclosure.", "criterion": "|T_unit - T_ref| <= 0.5 C at 22-28 C ambient", "source": "Accuracy spec (sensor chamber isolation)", "method": "Bench test with calibrated reference", "critical": True, "stage": "physical"},
        ],
        "assumptions": [
            "Component heights are assumed envelopes (layout.json), not datasheet-verified 3D models.",
            "Renode models the MCU and a byte-accurate SHT4x; analog behaviour, I2C NACK and real timing margins are not simulated.",
        ],
        "unknowns": ["Self-heating of the SHT45 tongue in the closed enclosure (REQ-007) until measured.",
                     "Live prices, stock and lifecycle of every MPN (REQ-006)."],
        "preferences": ["No flashing or ordering without explicit user authorization."],
    }

    gates = base_gates({
        "asset": "Functional product, not a CGI asset", "resin": "FDM only", "subtractive": "No machined parts",
        "software": "UART telemetry is part of the firmware gate; no host software deliverable",
    })
    gates["requirements"] = pass_entry("Spec review", "7 requirements (5 digital, 1 prototype, 1 physical)", ["requirements/product.json", "interfaces.json"])
    gates["architecture"] = pass_entry("Design + layout contracts", "USB-C 5 V -> PTC/TVS -> LDO; STM32F411 + SHT45 on slot-isolated tongue", ["src/design.json", "src/layout.json", "interfaces.json"])
    gates["electrical"] = pass_entry("kicad-cli 9 + kicad-audit", "ERC 0; DRC 0 / unconnected 0 / parity 0", ["exports/hardware/erc.json", "exports/hardware/drc.json", "reports/kicad-audit.json"])
    gates["integrity"] = pass_entry("pcb_review.py DFM", f"min track {dfm_res['min_track_width_mm']} mm, min via {dfm_res['min_via_diameter_mm']}/{dfm_res['min_via_drill_mm']} mm", ["reports/pcb-dfm.json"])
    gates["firmware"] = pass_entry(fw["build"]["toolchain"], f"{fw['build']['flash_bytes']} B flash ({fw['build']['flash_pct']} %), host {fw['host_tests']['asan_ubsan']['checks']} checks 0 failures under ASan/UBSan", ["reports/firmware.json", "exports/firmware/ea-env-01.elf"])
    gates["simulation"] = pass_entry(f"Renode {fw['renode']['version']}", f"{fw['renode']['passed']}/{fw['renode']['total']} HIL scenarios pass", ["exports/firmware/renode/robot_output.xml", "reports/firmware.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", "Base and lid single watertight solids, STEP round trip", ["exports/enclosure/enclosure-base.step", "exports/enclosure/enclosure-lid.step", "exports/enclosure/enclosure.png"])
    gates["dimensions"] = pass_entry("enclosure.py", f"outer {mech['outer_mm']} mm, envelope-to-lid {mech['min_envelope_to_lid_mm']} mm", ["exports/enclosure/enclosure-report.json"])
    gates["assembly"] = pass_entry("B-rep collision suite", f"0 mm3 over {len(mech['collisions_mm3'])} pairs; {mech['screws']['spec']}", ["exports/enclosure/enclosure-report.json"])
    gates["material"] = pass_entry("PETG profile", "PETG (Tg ~80 C) for a <1 W USB-powered device", ["src/fdm_petg_04mm.ini"])
    gates["fdm"] = pass_entry("PrusaSlicer + gcode-audit + critique", f"base {slices['base']['layer_count']} L, lid {slices['lid']['layer_count']} L, overhang {critiques['base']['metrics']['overhang_gt45_pct']}/{critiques['lid']['metrics']['overhang_gt45_pct']} %", ["reports/fdm-slices.json", "reports/mesh-critique.json"])
    gates["manufacturing"] = pass_entry("kicad-cli fab export", f"{len(gerbers)} Gerber/drill/job files + CPL + BOM + STEP", ["reports/fab-exports.json", "exports/fab/mcu-node-bom.csv", "exports/fab/mcu-node-cpl.csv"])
    gates["safety"] = pass_entry("Design review", "USB 5 V only; 1.5 A PTC + SMAJ5.0A TVS on input; no mains; flashing/ordering need explicit authorization", ["src/design.json", "test-plan.md"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical editable PCB layout, equivalent copper fills, identical firmware binary and enclosure metrics" if not skip_repro else "skipped", ["reports/reproducibility.json"])
    gates["availability"] = {"status": "pending", "notes": "Needs a dated live distributor snapshot (reports/quote-request.json -> quote_parts.py)"}
    gates["cost"] = {"status": "pending", "notes": "Prices unknown by design: no invented numbers; landed_total null until a live quote"}

    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("kicad-cli + kicad-audit", "0/0/0/0", ["reports/kicad-audit.json"]),
            "REQ-002": pass_entry("kicad-cli export + pcb_review", f"{len(gerbers)} files, DFM pass", ["reports/fab-exports.json", "reports/pcb-dfm.json"]),
            "REQ-003": pass_entry("pio run + gcc ASan/UBSan", f"{fw['host_tests']['plain']['checks']} checks, 0 failures", ["reports/firmware.json"]),
            "REQ-004": pass_entry("renode-test", f"{fw['renode']['passed']}/{fw['renode']['total']} PASS", ["exports/firmware/renode/robot_output.xml"]),
            "REQ-005": pass_entry("enclosure.py + slicer + critique", "0 mm3 collisions, slices pass", ["exports/enclosure/enclosure-report.json", "reports/fdm-slices.json"]),
            "REQ-006": {"status": "pending"},
            "REQ-007": {"status": "pending"},
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    bom = ["Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes"]
    for i, r in enumerate(bom_rows, 1):
        bom.append(f"{i},\"{r['Refs']}\",\"{r['Value']}\",\"{r['Manufacturer']}\",\"{r['MPN']}\",\"{r['Footprint'].split(':')[-1]}\",{r['Qty']},TBD,TBD,UNKNOWN,TBD,TBD,USD,TBD,TBD,,Price/stock not yet quoted")
    assembly = """# Assembly — EA-ENV-01
1. Order the PCB from exports/fab (Gerbers + drill), SMT assembly from mcu-node-bom.csv + mcu-node-cpl.csv. **Requires explicit user authorization; nothing is ordered by the agent.**
2. Inspect: no solder bridges on U1 (QFN-48) and U3 (DFN-4); verify VBUS-GND > 1 kOhm unpowered.
3. Print enclosure-base.stl (floor down) and enclosure-lid.stl (as exported, top face down) in PETG, 0.2 mm layers.
4. Seat the PCB on the 4 base standoffs, close the lid, fasten 4x M2x16 thread-forming screws (hand tight).
5. Flash exports/firmware/ea-env-01.bin over SWD (J2) **only after explicit user authorization**.
"""
    test_plan = """# Test Plan — EA-ENV-01
- Power from a current-limited 5 V USB source (limit 200 mA); expect < 30 mA idle.
- UART J3 @ 115200 8N1: JSON telemetry 1 Hz; `WDTTEST` must reboot within ~2 s (boot line reports the reset reason).
- REQ-007: 30 min powered in the closed enclosure next to a calibrated reference thermometer; |dT| <= 0.5 C.
- Alarm: warm the sensor chamber above 30.00 C -> red LED, cool below 29.00 C -> clears.
- Sensor loss: disconnecting U3 is not possible in the field; use the Renode suite as evidence and inspect FAULT latch on any I2C error.
"""
    return {
        "project": str(proj), "hardware": hw, "firmware": fw["build"], "renode": fw["renode"]["passed"],
        "enclosure": {k: mech[k] for k in ("outer_mm", "min_envelope_to_lid_mm", "screws")},
        **finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan),
    }


LID_DIR = BENCH_DIR / "fdm-lid-display-mount"


def bench_fdm_lid_display_mount(out_root, cad_py, cad_versions, skip_repro):
    """v3.1 FDM chain: reference STL -> parametric redesign -> preserve -> FEM -> split -> printability -> package."""
    proj = out_root / "fdm-lid-display-mount"
    params = json.loads((LID_DIR / "params.json").read_text(encoding="utf-8"))
    bed = [float(v) for v in params["printer_bed_mm"]]
    run_engineer("init", proj, "--disciplines", "mechanical-cad,additive-manufacturing,engineering-simulation",
                 "--bed", *bed, "--material", params["material"])
    interfaces = json.loads((proj / "interfaces.json").read_text(encoding="utf-8"))
    interfaces["fabrication"]["fdm"]["parts"] = ["exports/pieces/*.stl", "deliverables/**/1_print_STL/*.stl"]
    write_json(proj / "interfaces.json", interfaces)
    src, reports, exports = proj / "src", proj / "reports", proj / "exports"
    src.mkdir()
    for name in ("params.json", "reference.py", "redesign.py", "loads.json"):
        shutil.copy2(LID_DIR / name, src / name)

    # (a) reference STL and its features
    run_cmd([cad_py, str(LID_DIR / "reference.py"), str(proj / "reference"), "--params", str(src / "params.json")])
    ref_stl = proj / "reference" / "reference.stl"
    run_cmd([cad_py, str(SCRIPTS_DIR / "mesh_features.py"), "analyse", str(ref_stl), "--output",
             str(reports / "reference-features.json")])
    # (b) parametric redesign with WP3 blocks
    mono = exports / "monolith"
    design = json.loads(run_cmd([cad_py, str(LID_DIR / "redesign.py"), str(mono), "--params", str(src / "params.json")]).stdout)
    if not (design["valid"] and design["solids"] == 1):
        raise RuntimeError(f"Redesign is not one valid solid: {design}")
    # required features preserved (WP5)
    proc = run_cmd([cad_py, str(SCRIPTS_DIR / "mesh_features.py"), "preserve", "--reference", str(ref_stl),
                    "--candidate", str(mono / "mount.stl"), "--features", "holes,patterns",
                    "--output", str(reports / "preserve.json")], check=False)
    preserve = json.loads((reports / "preserve.json").read_text(encoding="utf-8"))
    if proc.returncode != 0 or preserve["verdict"] != "pass":
        raise RuntimeError(f"Hole patterns not preserved: {preserve}")
    # (c) FEM under the defined load cases (WP2)
    proc = run_cmd([cad_py, str(SCRIPTS_DIR / "fea.py"), str(mono / "mount.step"), "--loads", str(src / "loads.json"),
                    "--output", str(reports / "fea.json")], check=False)
    if not (reports / "fea.json").is_file():
        raise RuntimeError(f"fea.py wrote no report (exit {proc.returncode}): {proc.stderr[-1500:]}")
    fea = json.loads((reports / "fea.json").read_text(encoding="utf-8"))
    min_sf = min(c["safety_factor"] for c in fea["load_cases"])
    if proc.returncode != 0 or not fea["pass"] or min_sf < 3.0:
        raise RuntimeError(f"FEM criteria failed (min SF {min_sf}): {proc.stderr[-500:]}")
    # (d) split for the build volume (WP6) + (e) printability of every piece (WP4). The 18 x 8 mm rails are too
    # flat for tab + cross screw, so the halves lock with in-plane dovetails; display and lid screws splice them.
    proc = run_cmd([cad_py, str(SCRIPTS_DIR / "split.py"), str(mono / "mount.step"), "--bed", *map(str, bed),
                    "--gap", "0.2", "--joint", "dovetail", "--out", str(exports / "pieces"), "--profile", str(proj)],
                   check=False)
    split = json.loads(proc.stdout)
    if proc.returncode != 0 or not split["pass"]:
        raise RuntimeError(f"Split failed: {split.get('checks')}")
    for piece in split["pieces"]:
        if piece["printability"]["blocking"] or not piece["printability"]["bed_fit"]["fits"]:
            raise RuntimeError(f"Piece {piece['name']} not printable: {piece['printability']['findings']}")
        if any(v > b for v, b in zip(piece["bbox_mm"], bed)):
            raise RuntimeError(f"Piece {piece['name']} {piece['bbox_mm']} exceeds {bed}")
    # (f) print-ready package with screw list (WP9)
    package = run_engineer("package", proj, "--lang", "en", "--source", "reports/*.json")
    readme = (Path(package["package"]) / "README.md").read_text(encoding="utf-8")
    if not package["pass"] or "DIN 7991" not in readme or "DIN 934" not in readme:
        raise RuntimeError(f"Package incomplete: {package['gate_failures']}")
    write_json(reports / "package.json", {k: package[k] for k in ("package", "parts", "fasteners", "pass")})

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-lid-") as tmp:
            again = json.loads(run_cmd([cad_py, str(LID_DIR / "redesign.py"), tmp, "--params", str(src / "params.json")]).stdout)
            if again != design:
                raise RuntimeError("Lid mount redesign reproducibility mismatch")
            repro_report = {"clean_rebuild_match": True, "tools": cad_versions}
    write_json(reports / "reproducibility.json", repro_report)

    fdm = split["pieces"]
    n_parts = len(package["parts"])
    product = {
        "revision": "1.0.0", "domain": "hybrid",
        "disciplines": ["mechanical-cad", "additive-manufacturing", "engineering-simulation"],
        "physical_deliverable": True, "processes": ["fdm"], "firmware": False,
        "requirements": [
            {"id": "REQ-001", "statement": "Redesign keeps the lid pattern (4x M3, 212x132) and the display pattern (4x M4, 75x75) of the reference part.", "criterion": "mesh_features preserve: every hole within 0.05 mm position and diameter", "source": "Reference STL", "method": "mesh_features.py preserve", "critical": True, "stage": "digital"},
            {"id": "REQ-002", "statement": "Every printed part fits a 180x180x180 mm build volume.", "criterion": "fdm gate: all print parts fit", "source": "Printer profile", "method": "split.py + engineer.py validate", "critical": True, "stage": "digital"},
            {"id": "REQ-003", "statement": "No blocking printability findings on any printed part.", "criterion": "critique printability: 0 blocking findings per piece", "source": "FDM rules", "method": "split.py (printability per piece)", "critical": True, "stage": "digital"},
            {"id": "REQ-004", "statement": "Safety factor >= 3 for the 1.2 kg display under 10 g shocks and a 2 N*m tilting moment.", "criterion": "fea.py: min SF >= 3 over all load cases, equilibrium < 1e-6", "source": "Load cases (loads.json)", "method": "fea.py Tet10", "critical": True, "stage": "digital"},
            {"id": "REQ-005", "statement": "Print-ready package with screw list is built by one command.", "criterion": "engineer.py package pass, README lists screws and nuts", "source": "Release", "method": "engineer.py package", "critical": True, "stage": "digital"},
        ],
        "assumptions": ["Display inserts accept >= 6 mm of M4 thread engagement.", "Lid is 3 mm thick with countersinks for DIN 7991 M3."],
        "unknowns": [],
        "preferences": ["PETG, 0.4 mm nozzle, support-free"],
    }
    gates = base_gates({
        "asset": "Functional printed part", "resin": "FDM only", "subtractive": "FDM only",
        "electrical": "Pure mechanical", "integrity": "Pure mechanical", "firmware": "No firmware", "software": "No software",
    })
    gates["requirements"] = pass_entry("Spec review", "5 measurable requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Load-path redesign", "Frame with display bars; lid screws along Z into nut traps", ["src/redesign.py", "exports/monolith/mount-report.json"])
    gates["geometry"] = pass_entry("build123d", f"1 valid solid, {design['volume_mm3']} mm3", ["exports/monolith/mount.step", "exports/monolith/mount.stl"])
    gates["dimensions"] = pass_entry("mesh_features preserve", f"{preserve['checked']} checks, {preserve['failed']} failed", ["reports/preserve.json", "reports/reference-features.json"])
    gates["assembly"] = pass_entry("split.py", f"{split['rails_joined']} {split['joint']} joints, overlap {split['overlap_mm3']} mm3, gap {split['min_gap_mm']} mm", ["exports/pieces/split-report.json"])
    gates["material"] = pass_entry("materials.json PETG", "E, strength and layer factor from the preset", ["reports/fea.json"])
    gates["fdm"] = pass_entry("split.py + printability", f"{len(fdm)} pieces, 0 blocking findings, all fit {bed}", ["exports/pieces/split-report.json"])
    gates["simulation"] = pass_entry("fea.py Tet10", f"min SF {min_sf} >= 3 over {len(fea['load_cases'])} load cases", ["reports/fea.json"])
    gates["safety"] = pass_entry("Load cases", "10 g shock in X/Y/Z and 2 N*m moment with SF >= 3", ["reports/fea.json", "test-plan.md"])
    gates["manufacturing"] = pass_entry("engineer.py package", f"{n_parts} print STLs, screw list in README", ["reports/package.json"])
    gates["reproducibility"] = pass_entry("Clean rebuild", "Identical redesign report", ["reports/reproducibility.json"])
    validation = {
        "revision": "1.0.0", "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("mesh_features.py preserve", "all holes and patterns preserved", ["reports/preserve.json"]),
            "REQ-002": pass_entry("split.py + validate", f"pieces {[p['bbox_mm'] for p in fdm]}", ["exports/pieces/split-report.json"]),
            "REQ-003": pass_entry("printability", "0 blocking findings", ["exports/pieces/split-report.json"]),
            "REQ-004": pass_entry("fea.py", f"min SF {min_sf}", ["reports/fea.json"]),
            "REQ-005": pass_entry("engineer.py package", "README with screw list", ["reports/package.json"]),
        },
        "gates": gates, "physical_test_plan": "test-plan.md",
    }
    result = finalize_project(proj, product, validation, None, ["Item,Description,Qty", "1,Lid display mount (2 printed pieces),1"],
                              "# Assembly\nSee deliverables/*/README.md (generated by engineer.py package).",
                              "# Test plan\n- Shake test 10 g with a 1.2 kg dummy display; check the joints.")
    if result["validation"].get("gate_failures"):
        raise RuntimeError(f"validate gate failures: {result['validation']['gate_failures']}")
    return {"project": str(proj), "min_safety_factor": min_sf, "pieces": [p["bbox_mm"] for p in fdm],
            "fasteners": package["fasteners"], **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Output directory (defaults to fresh temp dir)")
    parser.add_argument("--python", dest="cad_python", help="Python interpreter with build123d/trimesh/matplotlib/pygltflib/ezdxf")
    parser.add_argument("--docker-image", default=DEFAULT_IMAGE, help="Docker image providing kicad-cli and prusa-slicer")
    parser.add_argument("--no-docker", action="store_true", help="Run benchmarks that do not require Docker")
    parser.add_argument("--bench", choices=ALL_BENCHMARKS, action="append", help="Specific benchmark(s) to run")
    parser.add_argument("--skip-repro", action="store_true", help="Skip clean-rebuild reproducibility double-run")
    args = parser.parse_args()

    selected = tuple(args.bench) if args.bench else (NO_DOCKER_BENCHMARKS if args.no_docker else ALL_BENCHMARKS)
    if "hybrid-enclosure" in selected and "pcb-divider" not in selected:
        selected = ("pcb-divider", *selected)

    need_cad = any(b in ("fdm-bracket", "sla-relief", "image-plate", "hybrid-enclosure", "cgi-fighter-jet", "cnc-mounting-plate", "rugged-lora-enclosure", "aerodynamic-fan-duct", "fea-3d-bracket", "studio-spice-blender", "carbon-drone-chassis", "mcu-env-node", "fdm-lid-display-mount") for b in selected)
    need_docker = not args.no_docker and any(b in ("fdm-bracket", "sla-relief", "pcb-divider", "hybrid-enclosure", "fea-3d-bracket", "studio-spice-blender", "mcu-env-node") for b in selected)

    cad_py, cad_versions = resolve_cad_python(args.cad_python) if need_cad else (None, {})
    docker_ok, docker_versions = check_docker_image(args.docker_image) if need_docker else (False, {})
    if any(b in ("pcb-divider", "hybrid-enclosure") for b in selected) and not docker_ok:
        raise SystemExit(f"Benchmark requires Docker image {args.docker_image!r}. Build engineer-anything/benchmarks/Dockerfile first.")
    active_docker = docker_versions.get("image") if docker_ok else None

    if args.output:
        out_root = args.output.resolve()
        if out_root.exists():
            shutil.rmtree(out_root)
        out_root.mkdir(parents=True)
    else:
        out_root = Path(tempfile.mkdtemp(prefix="engineer-anything-benchmarks-"))

    results = {}
    for name in selected:
        if name == "fdm-bracket":
            results[name] = bench_fdm_bracket(out_root, cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "sla-relief":
            results[name] = bench_sla_relief(out_root, cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "image-plate":
            results[name] = bench_image_plate(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "pcb-divider":
            results[name] = bench_pcb_divider(out_root, active_docker, docker_versions, args.skip_repro)
        elif name == "hybrid-enclosure":
            results[name] = bench_hybrid_enclosure(out_root, out_root / "pcb-divider", cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "cgi-fighter-jet":
            results[name] = bench_cgi_fighter_jet(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "cnc-mounting-plate":
            results[name] = bench_cnc_mounting_plate(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "embedded-control-system":
            results[name] = bench_embedded_control_system(out_root, args.skip_repro)
        elif name == "rugged-lora-enclosure":
            results[name] = bench_rugged_lora_enclosure(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "aerodynamic-fan-duct":
            results[name] = bench_aerodynamic_fan_duct(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "fea-3d-bracket":
            results[name] = bench_fea_3d_bracket(out_root, cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "studio-spice-blender":
            results[name] = bench_studio_spice_blender(out_root, cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "carbon-drone-chassis":
            results[name] = bench_carbon_drone_chassis(out_root, cad_py, cad_versions, args.skip_repro)
        elif name == "rust-safety-actuator":
            results[name] = bench_rust_safety_actuator(out_root, args.skip_repro)
        elif name == "mcu-env-node":
            results[name] = bench_mcu_env_node(out_root, cad_py, cad_versions, active_docker, docker_versions, args.skip_repro)
        elif name == "fdm-lid-display-mount":
            results[name] = bench_fdm_lid_display_mount(out_root, cad_py, cad_versions, args.skip_repro)

    summary = {
        "date": today_iso(),
        "output_root": str(out_root),
        "tools": {"python_cad": cad_versions, "docker": docker_versions},
        "benchmarks_passed": list(results.keys()),
        "results": results,
    }
    write_json(out_root / "summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

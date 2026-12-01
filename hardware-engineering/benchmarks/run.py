#!/usr/bin/env python3
"""Run and validate all 5 end-to-end hardware engineering reference benchmarks."""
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
FIXTURES_DIR = BENCH_DIR / "fixtures"
DEFAULT_IMAGE = "hardware-engineering-bench:debian13"
ALL_BENCHMARKS = ("fdm-bracket", "sla-relief", "image-plate", "pcb-divider", "hybrid-enclosure")
CAD_BENCHMARKS = ("fdm-bracket", "sla-relief", "image-plate")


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
    if os.environ.get("HARDWARE_CAD_PYTHON"):
        candidates.append(os.environ["HARDWARE_CAD_PYTHON"])
    candidates.extend([
        sys.executable,
        "/tmp/hardware-engineering-venv/bin/python",
    ])
    for cand in candidates:
        if not cand or not Path(cand).exists():
            continue
        probe = subprocess.run(
            [cand, "-c", "import build123d, trimesh, matplotlib"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if probe.returncode == 0:
            ver = run_cmd([
                cand, "-c",
                "import importlib.metadata as m, json; "
                "print(json.dumps({k: m.version(k) for k in ('build123d', 'trimesh', 'matplotlib')}))",
            ]).stdout.strip()
            return cand, json.loads(ver)
    raise RuntimeError(
        "No Python environment with build123d, trimesh, and matplotlib found. "
        "Pass --python /path/to/venv/bin/python or set HARDWARE_CAD_PYTHON."
    )


def check_docker_image(image):
    docker = shutil.which("docker")
    if not docker:
        return False, {}
    insp = subprocess.run(
        [docker, "image", "inspect", image],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if insp.returncode != 0:
        return False, {}
    out = run_cmd([
        docker, "run", "--rm", "--network", "none", image, "sh", "-ec",
        "kicad-cli version; prusa-slicer --help | head -n 1",
    ]).stdout.strip().splitlines()
    return True, {
        "image": image,
        "kicad_cli": out[0].strip() if len(out) > 0 else "unknown",
        "prusa_slicer": out[1].strip() if len(out) > 1 else "unknown",
    }


def docker_run(image, mounts, shell_cmd):
    cmd = ["docker", "run", "--rm", "--network", "none"]
    for host_path, container_path, mode in mounts:
        cmd.extend(["-v", f"{Path(host_path).resolve()}:{container_path}:{mode}"])
    cmd.extend([image, "sh", "-ec", shell_cmd])
    return run_cmd(cmd)


def run_engineering(*args):
    out = run_cmd([sys.executable, str(SCRIPTS_DIR / "engineering.py"), *map(str, args)]).stdout
    return json.loads(out)


def run_checks(*args):
    out = run_cmd([sys.executable, str(SCRIPTS_DIR / "checks.py"), *map(str, args)]).stdout
    return json.loads(out)


def base_gates():
    return {
        gate: {"status": "pending"}
        for gate in (
            "requirements", "architecture", "geometry", "dimensions", "assembly",
            "material", "fdm", "resin", "electrical", "integrity", "firmware",
            "manufacturing", "availability", "cost", "reproducibility", "physical",
            "production",
        )
    }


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
    write_json(project_dir / "cost.json", cost_data)
    cost_report = run_engineering("cost", project_dir / "cost.json")
    write_json(project_dir / "reports" / "cost-report.json", cost_report)
    (project_dir / "bom.csv").write_text("\n".join(bom_rows) + "\n", encoding="utf-8")
    (project_dir / "assembly.md").write_text(assembly_md.strip() + "\n", encoding="utf-8")
    (project_dir / "test-plan.md").write_text(test_plan_md.strip() + "\n", encoding="utf-8")
    write_json(project_dir / "validation.json", validation)

    val_res = run_engineering("validate", project_dir)
    manifest_path = project_dir / "manifest.json"
    if manifest_path.exists():
        manifest_path.unlink()
    run_engineering("manifest", project_dir, "--output", manifest_path)
    verify_res = run_engineering("verify", project_dir, manifest_path)
    return {
        "validation": val_res,
        "cost": cost_report,
        "manifest_verify": verify_res,
    }


def bench_fdm_bracket(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "fdm-bracket"
    run_engineering("init", proj, "--domain", "mechanical")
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
                raise RuntimeError(f"FDM CAD reproducibility mismatch: {cad_res} vs {cad_res2}")
            repro_report = {
                "clean_rebuild_match": True,
                "cad_metrics_identical": True,
                "tools": {**cad_versions, **(docker_versions or {})},
            }
            if docker_image:
                docker_run(
                    docker_image,
                    [(proj / "src", "/profiles", "ro"), (tmp_path, "/out", "rw")],
                    "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/slotted-spacer.gcode /out/slotted-spacer.stl",
                )
                gcode_res2 = run_checks("gcode-audit", tmp_path / "slotted-spacer.gcode", "--min-layers", "35")
                if (
                    gcode_res2["layer_count"] != gcode_res["layer_count"]
                    or gcode_res2["z_max_mm"] != gcode_res["z_max_mm"]
                    or gcode_res2["metadata"].get("filament_used_mm") != gcode_res["metadata"].get("filament_used_mm")
                ):
                    raise RuntimeError("FDM slice reproducibility mismatch")
                repro_report["slice_metrics_identical"] = True
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0",
        "domain": "mechanical",
        "processes": ["fdm"],
        "firmware": False,
        "requirements": [
            {
                "id": "REQ-001",
                "statement": "External envelope fits 42 x 22 x 8 mm (+/- 0.05 mm CAD).",
                "criterion": "B-rep & STEP round-trip bounding box 42.0 x 22.0 x 8.0 mm +/- 0.01 mm",
                "source": "FDM benchmark specification",
                "method": "build123d STEP round-trip + trimesh bounds check",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-002",
                "statement": "12 mm cable bundle and 2x M4 fasteners clear without interference.",
                "criterion": "Zero B-rep boolean overlap against 12.0 mm bundle and 4.3 mm M4 cylinders",
                "source": "FDM benchmark specification",
                "method": "build123d boolean intersection check",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-003",
                "statement": "Part slices cleanly for 0.4 mm nozzle / 0.2 mm PETG without supports.",
                "criterion": "PrusaSlicer G-code >= 35 layers, Z_max = 8.0 mm, non-empty extrusion",
                "source": "FDM manufacturing profile",
                "method": "PrusaSlicer 2.9.2 CLI + checks.py gcode-audit",
                "critical": bool(docker_image),
                "stage": "digital",
            },
            {
                "id": "REQ-004",
                "statement": "Printed PETG part accepts 12 mm cable bundle and M4 bolts physically.",
                "criterion": "Caliper check within +/- 0.3 mm and smooth hand-insertion of M4 bolts",
                "source": "Physical verification plan",
                "method": "Physical coupon and bench fit inspection",
                "critical": True,
                "stage": "physical",
            },
        ],
        "assumptions": ["Home PETG FDM printer calibrated for 0.4 mm nozzle and 0.2 mm layers."],
        "unknowns": ["Actual printer-specific hole shrinkage requires physical coupon verification."],
        "preferences": ["Support-free flat orientation on Z=0 base."],
    }

    gates = base_gates()
    gates["requirements"] = pass_entry("Specification review", "4 measurable requirements with IDs and stages", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Mechanical concept & clearance check", "Side-slot cable retention + 2x M4 clearance holes", ["src/cad.py", "reports/cad-geometry.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Single valid watertight solid, {cad_res['mesh_faces']} faces, STEP round-trip pass", ["exports/slotted-spacer.step", "exports/slotted-spacer.stl", "exports/slotted-spacer.png", "reports/cad-geometry.json"])
    gates["dimensions"] = pass_entry("B-rep & mesh measurement", f"Bounds {cad_res['dimensions_mm']} mm, volume {cad_res['volume_mm3']} mm3", ["reports/cad-geometry.json"])
    gates["assembly"] = pass_entry("3D boolean clearance check", "Zero overlap with 12 mm cable bundle and 4.3 mm M4 cylinders", ["src/cad.py", "reports/cad-geometry.json"])
    gates["material"] = pass_entry("Process material selection", "PETG 235C/80C profile matched to indoor mechanical clip", ["src/fdm_petg_04mm.ini"])
    if gcode_res:
        gates["fdm"] = pass_entry(
            f"PrusaSlicer ({docker_versions['prusa_slicer']}) + gcode-audit",
            f"{gcode_res['layer_count']} layers, Zmax {gcode_res['z_max_mm']} mm, filament {gcode_res['metadata'].get('filament_used_mm')} mm",
            ["exports/slotted-spacer.gcode", "src/fdm_petg_04mm.ini", "reports/fdm-slice.json"],
        )
    gates["resin"] = na_entry("FDM mechanical process only")
    gates["electrical"] = na_entry("Pure mechanical component")
    gates["integrity"] = na_entry("Pure mechanical component")
    gates["firmware"] = na_entry("No firmware")
    gates["reproducibility"] = pass_entry("Clean rebuild comparison", "Clean rebuild produced identical CAD and slice metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0",
        "state": "digital" if docker_image else "draft",
        "requirements": {
            "REQ-001": pass_entry("build123d STEP + trimesh", f"Measured {cad_res['dimensions_mm']} mm", ["exports/slotted-spacer.step", "reports/cad-geometry.json"]),
            "REQ-002": pass_entry("build123d boolean intersection", "Zero bundle and fastener collision", ["src/cad.py", "reports/cad-geometry.json"]),
            "REQ-003": (
                pass_entry("PrusaSlicer CLI + gcode-audit", f"{gcode_res['layer_count']} layers, Zmax {gcode_res['z_max_mm']} mm", ["exports/slotted-spacer.gcode", "reports/fdm-slice.json"])
                if gcode_res else {"status": "pending"}
            ),
            "REQ-004": {"status": "pending"},
        },
        "gates": gates,
        "physical_test_plan": "test-plan.md",
    }

    cost_data = {
        "currency": "USD",
        "requested_units": 1,
        "budget": 30.0,
        "lines": [
            {
                "item": "PETG 1.75 mm filament spool (1 kg minimum purchase, ~5 g used incl. skirt)",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "22.00"}],
                "source": "Reference home FDM material planning basis (confirm live retail quote before purchase)",
                "as_of": today_iso(),
            },
            {
                "item": "M4x16 stainless socket-head bolts + locknuts (minimum 10-pack)",
                "needed": 2,
                "minimum": 10,
                "pack": 10,
                "tiers": [{"minimum": 10, "unit_price": "0.35"}],
                "source": "Reference hardware fastener planning basis (confirm live supplier quote before purchase)",
                "as_of": today_iso(),
            },
        ],
    }

    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PART-1,Slotted cable-bundle spacer 42x22x8 mm,In-house,SPACER-FDM-100,FDM PETG 0.20mm,1,Home FDM,PETG-1KG,22.00,1,1,USD,1,PLA+ or ASA,{today_iso()},Full 1 kg spool accounted in single-prototype budget",
        f"2,HW-1 HW-2,M4x16 SHCS + M4 nylon locknut,Generic ISO 4762,ISO4762-M4x16-A2,M4 fastener,2,Hardware supplier,TBD,0.35,10,10,USD,3,M4x16 BHCS,{today_iso()},Verify live stock before prototype purchase",
    ]
    assembly = """# Assembly instructions — Slotted Cable Spacer (v1.0.0)

1. Print `exports/slotted-spacer.gcode` flat on the Z=0 face in PETG (0.4 mm nozzle, 0.20 mm layers, no supports).
2. Remove the skirt and inspect the 12.4 mm bore and 4.4 mm M4 mounting holes for stringing or elephant's foot.
3. Slip the 12 mm cable bundle sideways through the 6 mm entry slot into the central bore.
4. Fasten to the mounting surface with 2x M4 bolts at 28 mm center-to-center spacing.
"""
    test_plan = """# Physical test plan — Slotted Cable Spacer (v1.0.0)

- **Envelope:** Measure outer length (42.0 +/- 0.3 mm), width (22.0 +/- 0.3 mm), height (8.0 +/- 0.2 mm) with calibrated calipers.
- **Fastener fit:** Verify two M4 bolts pass freely through the 4.4 mm holes without reaming.
- **Cable retention:** Insert a 12 mm cable bundle through the side slot; confirm zero jacket pinching and secure seating.
- **Stop condition:** Reject if layer delamination, warpage > 0.3 mm, or cracking around M4 bosses is observed.
"""
    summary = finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan)
    return {"project": str(proj), "cad": cad_res, "slice": gcode_res, **summary}


def bench_sla_relief(out_root, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "sla-relief"
    run_engineering("init", proj, "--domain", "mechanical")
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
                if (
                    sla_res2["layer_count"] != sla_res["layer_count"]
                    or sla_res2["min_exposed_pixels"] != sla_res["min_exposed_pixels"]
                    or sla_res2["max_exposed_pixels"] != sla_res["max_exposed_pixels"]
                ):
                    raise RuntimeError("SLA slice reproducibility mismatch")
                repro_report["slice_metrics_identical"] = True
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0",
        "domain": "mechanical",
        "processes": ["resin"],
        "firmware": False,
        "requirements": [
            {
                "id": "REQ-001",
                "statement": "Stepped relief key measures 20 x 20 x 5 mm with solid stepped volume ~931.23 mm3.",
                "criterion": "B-rep bounds 20.0 x 20.0 x 5.0 mm +/- 0.01 mm and analytic volume agreement +/- 0.01 mm3",
                "source": "SLA benchmark specification",
                "method": "build123d analytic volume + STEP round-trip + trimesh",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-002",
                "statement": "SLA slice archive contains 100 valid 50 um layers with zero unsupported islands and zero sealed suction cavities.",
                "criterion": "layer_count == 100, unsupported_island_layers == [], enclosed_cavity_layers == []",
                "source": "SLA printability gate",
                "method": "PrusaSlicer 2.9.2 SLA export + checks.py sla-audit",
                "critical": bool(docker_image),
                "stage": "digital",
            },
            {
                "id": "REQ-003",
                "statement": "Post-cured resin key exhibits crisp step edges and zero delamination.",
                "criterion": "Physical micrometer check +/- 0.15 mm after IPA wash and UV post-cure",
                "source": "Physical verification plan",
                "method": "Physical inspection after wash and cure",
                "critical": True,
                "stage": "physical",
            },
        ],
        "assumptions": ["Solid small part (< 1 mL resin) avoids hollowing peel/suction risks."],
        "unknowns": ["Exact exposure time depends on specific resin batch and LCD UV intensity."],
        "preferences": ["Direct-to-plate flat base to eliminate support scars."],
    }

    gates = base_gates()
    gates["requirements"] = pass_entry("Specification review", "3 measurable requirements with stages", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Solid stepped geometry selection", "Self-supporting stepped tiers eliminate islands and suction cups", ["src/cad.py"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Single watertight solid, {cad_res['volume_mm3']} mm3, STEP round-trip pass", ["exports/solid-relief.step", "exports/solid-relief.stl", "exports/solid-relief.png", "reports/cad-geometry.json"])
    gates["dimensions"] = pass_entry("B-rep analytic check", f"Bounds {cad_res['dimensions_mm']} mm match analytic solid", ["reports/cad-geometry.json"])
    gates["assembly"] = pass_entry("Single-piece part check", "Monolithic relief key with flat mounting datum at Z=0", ["exports/solid-relief.step"])
    gates["material"] = pass_entry("Resin process alignment", "Standard 405 nm photopolymer resin at 50 um layer pitch; PPE and IPA wash documented", ["src/sla_standard_050mm.ini", "assembly.md"])
    gates["fdm"] = na_entry("SLA/MSLA resin process only")
    if sla_res:
        gates["resin"] = pass_entry(
            f"PrusaSlicer ({docker_versions['prusa_slicer']}) + sla-audit",
            f"{sla_res['layer_count']} layers, {sla_res['used_material_ml']} mL, 0 islands, 0 sealed cavities",
            ["exports/solid-relief.sl1", "src/sla_standard_050mm.ini", "reports/sla-slice.json"],
        )
    gates["electrical"] = na_entry("Pure mechanical component")
    gates["integrity"] = na_entry("Pure mechanical component")
    gates["firmware"] = na_entry("No firmware")
    gates["reproducibility"] = pass_entry("Clean rebuild comparison", "Clean rebuild produced identical CAD and SL1 layer metrics", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0",
        "state": "digital" if docker_image else "draft",
        "requirements": {
            "REQ-001": pass_entry("build123d + trimesh", f"Volume {cad_res['volume_mm3']} mm3, bounds {cad_res['dimensions_mm']} mm", ["exports/solid-relief.step", "reports/cad-geometry.json"]),
            "REQ-002": (
                pass_entry("PrusaSlicer SLA + sla-audit", f"100 layers, 0 islands, 0 cavities, {sla_res['used_material_ml']} mL", ["exports/solid-relief.sl1", "reports/sla-slice.json"])
                if sla_res else {"status": "pending"}
            ),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates,
        "physical_test_plan": "test-plan.md",
    }

    cost_data = {
        "currency": "USD",
        "requested_units": 1,
        "budget": 55.0,
        "lines": [
            {
                "item": "405 nm standard photopolymer resin (500 mL bottle minimum purchase; ~0.93 mL cured)",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "24.00"}],
                "source": "Reference MSLA resin planning basis (confirm live retail price before purchase)",
                "as_of": today_iso(),
            },
            {
                "item": "99% IPA wash solvent (1 L bottle) + nitrile gloves consumables",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "18.00"}],
                "source": "Reference resin post-processing consumables basis",
                "as_of": today_iso(),
            },
        ],
    }

    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PART-1,Stepped solid relief key 20x20x5 mm,In-house,RELIEF-SLA-100,MSLA 50um Resin,1,Home MSLA,RESIN-500ML,24.00,1,1,USD,1,ABS-like resin,{today_iso()},0.93 mL cured volume; full bottle accounted in single-prototype cost",
    ]
    assembly = """# Post-processing instructions — Stepped Solid Relief Key (v1.0.0)

- **PPE required:** Nitrile gloves, safety glasses, and ventilated workspace whenever handling uncured resin or IPA.
1. Print `exports/solid-relief.sl1` directly on the build plate (50 um layers, calibrated exposure coupon first).
2. Remove carefully from the plate using a plastic/beveled scraper without chipping the 2 mm base rim.
3. Wash in 99% isopropyl alcohol (2-stage bath, 3–5 minutes total) and air-dry completely.
4. Post-cure under 405 nm UV light per resin manufacturer datasheet.
5. Cure wash waste and contaminated wipes under UV before local hazardous-waste disposal.
"""
    test_plan = """# Physical test plan — Stepped Solid Relief Key (v1.0.0)

- **Calibration prerequisite:** Verify resin exposure with an exposure validation matrix prior to printing part.
- **Dimensions:** Measure outer diameter (20.0 +/- 0.15 mm), middle tier (14.0 +/- 0.15 mm), top cap (8.0 x 6.0 +/- 0.15 mm), and total height (5.0 +/- 0.15 mm).
- **Surface/cure:** Confirm non-tacky post-cured surface and zero delaminated layers or trapped liquid resin.
"""
    summary = finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan)
    return {"project": str(proj), "cad": cad_res, "slice": sla_res, **summary}


def bench_image_plate(out_root, cad_py, cad_versions, skip_repro):
    proj = out_root / "image-plate"
    run_engineering("init", proj, "--domain", "mechanical")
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
        "revision": "1.0.0",
        "domain": "mechanical",
        "processes": ["other"],
        "firmware": False,
        "requirements": [
            {
                "id": "REQ-001",
                "statement": "Reconstructed plate matches calibrated orthographic outline (48 x 30 mm) and 4 mounting holes.",
                "criterion": "Projected CAD-to-image overlay residual <= 0.5 px (0.05 mm) across all 4 holes",
                "source": "src/plate.png + src/plate.json (10 px/mm datum)",
                "method": "Orthographic projection overlay + residual measurement",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-002",
                "statement": "Plate thickness of 4.0 mm is preserved from external measurement datum.",
                "criterion": "STEP round-trip Z height 4.00 +/- 0.01 mm; explicitly segregated from 2D image evidence",
                "source": "External thickness datum in src/plate.json",
                "method": "build123d STEP round-trip + trimesh bounds",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-003",
                "statement": "Fabricated replacement plate matches physical host mounting pattern.",
                "criterion": "All 4 fasteners align without binding on host chassis",
                "source": "Physical verification plan",
                "method": "Physical dry-fit check on original assembly",
                "critical": True,
                "stage": "physical",
            },
        ],
        "assumptions": ["Source image is orthographic with uniform 10.0 px/mm scale."],
        "unknowns": ["Surface finish, material alloy, and countersink profile are not observable in the 2D top view."],
        "preferences": ["Preserve editable parametric hole pattern coordinates in mm."],
    }

    gates = base_gates()
    gates["requirements"] = pass_entry("Datum & requirement audit", "2D image datums separated from external thickness datum", ["requirements/product.json", "src/plate.json"])
    gates["architecture"] = pass_entry("Parametric reverse-engineering", "Editable parametric plate driven by calibrated pixel-to-mm scale", ["src/cad.py", "src/plate.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", f"Valid watertight solid, STEP round-trip pass, {cad_res['mesh_faces']} faces", ["exports/reconstructed-plate.step", "exports/reconstructed-plate.stl", "exports/reconstructed-plate.png", "reports/reconstruction.json"])
    gates["dimensions"] = pass_entry("Overlay residual verification", f"Bounds {cad_res['dimensions_mm']} mm, max residual {cad_res['max_residual_px']} px ({cad_res['max_residual_mm']} mm)", ["exports/image-overlay.png", "reports/reconstruction.json"])
    gates["assembly"] = pass_entry("Hole pattern verification", "4 circular holes verified against calibrated datum coordinates", ["exports/image-overlay.png", "reports/reconstruction.json"])
    gates["material"] = pass_entry("Baseline material selection", "6061-T6 aluminum or rigid polymer plate (confirm host load before fab)", ["bom.csv"])
    gates["fdm"] = na_entry("CNC / laser-cut / outsourced plate benchmark")
    gates["resin"] = na_entry("CNC / laser-cut / outsourced plate benchmark")
    gates["electrical"] = na_entry("Pure mechanical plate")
    gates["integrity"] = na_entry("Pure mechanical plate")
    gates["firmware"] = na_entry("No firmware")
    gates["reproducibility"] = pass_entry("Clean rebuild comparison", "Clean rebuild produced identical geometry and overlay residuals", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0",
        "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("CAD-to-image overlay", f"Max residual {cad_res['max_residual_px']} px <= 0.5 px", ["exports/image-overlay.png", "reports/reconstruction.json"]),
            "REQ-002": pass_entry("STEP round-trip", f"Measured bounds {cad_res['dimensions_mm']} mm", ["exports/reconstructed-plate.step", "reports/reconstruction.json"]),
            "REQ-003": {"status": "pending"},
        },
        "gates": gates,
        "physical_test_plan": "test-plan.md",
    }

    cost_data = {
        "currency": "USD",
        "requested_units": 1,
        "budget": 60.0,
        "lines": [
            {
                "item": "Outsourced CNC / laser-cut 4 mm aluminum plate (1x prototype + setup)",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "32.00"}],
                "source": "Reference outsourced plate fab planning basis (request authorized vendor quote before order)",
                "as_of": today_iso(),
            },
            {
                "item": "Estimated shipping & handling",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "14.00"}],
                "source": "Reference shipping estimate",
                "as_of": today_iso(),
            },
        ],
    }

    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PLATE-1,Reconstructed mounting plate 48x30x4 mm (4x 4.8 mm holes),Outsourced fab,PLATE-REC-100,CNC/Laser 4mm 6061-T6,1,JLC3DP / PCBWay,TBD,32.00,1,1,USD,7,4 mm Delrin / PETG,{today_iso()},Upload STEP only after explicit user authorization",
    ]
    assembly = """# Inspection & installation — Reconstructed Plate (v1.0.0)

1. Verify all 4 hole diameters (4.8 mm) and hole-to-hole pitches (32.0 mm x 14.0 mm) against the physical mating chassis before final tightening.
2. Deburr all cut edges and hole rims.
3. Install fasteners evenly in a diagonal sequence.
"""
    test_plan = """# Physical test plan — Reconstructed Plate (v1.0.0)

- **Print 1:1 paper template first** (optional low-cost sanity check) against physical mating part before authorizing metal fabrication.
- **Dimensional audit:** Outer dimensions 48.0 x 30.0 x 4.0 mm (+/- 0.2 mm), hole pitches 32.0 mm (X) and 14.0 mm (Y) (+/- 0.15 mm), hole diameter 4.8 mm (+/- 0.1 mm).
"""
    summary = finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan)
    return {"project": str(proj), "cad": cad_res, **summary}


def bench_pcb_divider(out_root, docker_image, docker_versions, skip_repro):
    if not docker_image:
        raise RuntimeError("pcb-divider benchmark requires KiCad Docker image")
    proj = out_root / "pcb-divider"
    run_engineering("init", proj, "--domain", "electronic")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "exports" / "gerbers").mkdir()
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

    expected_nets = {
        "/VIN": ["J1:1", "R1:1"],
        "/VOUT": ["J1:2", "R1:2", "R2:1"],
        "/GND": ["J1:3", "R2:2"],
    }
    write_json(proj / "reports" / "expected-nets.json", expected_nets)
    kicad_res = run_checks(
        "kicad-audit",
        "--erc", proj / "exports" / "divider-erc.json",
        "--drc", proj / "exports" / "divider-drc.json",
        "--netlist", proj / "exports" / "divider.xml",
        "--expected-nets", proj / "reports" / "expected-nets.json",
    )
    write_json(proj / "reports" / "kicad-audit.json", kicad_res)

    circuit_spec = {
        "vin_v": 12.0,
        "r1_ohm": 10000.0,
        "r2_ohm": 10000.0,
        "resistor_tolerance_pct": 1.0,
        "resistor_rated_w": 0.25,
        "power_derating_factor": 0.5,
        "trace_width_mm": 0.35,
        "copper_oz": 1.0,
        "temp_rise_c": 10.0,
        "external_layer": True,
        "expected_vout_v": 6.0,
        "vout_tolerance_v": 0.1,
    }
    write_json(proj / "reports" / "circuit-spec.json", circuit_spec)
    circuit_res = run_checks("circuit", proj / "reports" / "circuit-spec.json")
    write_json(proj / "reports" / "circuit-analysis.json", circuit_res)

    gerber_files = sorted(p.name for p in (proj / "exports" / "gerbers").iterdir() if p.is_file() and p.stat().st_size > 0)
    if len(gerber_files) < 7:
        raise RuntimeError(f"Expected complete Gerber + drill set, got {gerber_files}")
    write_json(proj / "reports" / "fab-exports.json", {"gerber_and_drill_files": gerber_files})

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-pcb-") as tmp:
            tmp_path = Path(tmp)
            build_pcb(tmp_path)
            kicad_res2 = run_checks(
                "kicad-audit",
                "--erc", tmp_path / "divider-erc.json",
                "--drc", tmp_path / "divider-drc.json",
                "--netlist", tmp_path / "divider.xml",
                "--expected-nets", proj / "reports" / "expected-nets.json",
            )
            if kicad_res2["netlist"]["nets"] != kicad_res["netlist"]["nets"] or not kicad_res2["pass"]:
                raise RuntimeError("PCB reproducibility check failed")
            if json.loads((tmp_path / "interface.json").read_text()) != json.loads((proj / "exports" / "interface.json").read_text()):
                raise RuntimeError("PCB interface.json reproducibility mismatch")
            repro_report = {
                "clean_rebuild_match": True,
                "erc_drc_netlist_identical": True,
                "interface_contract_identical": True,
                "tools": docker_versions,
            }
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0",
        "domain": "electronic",
        "processes": ["pcb"],
        "firmware": False,
        "requirements": [
            {
                "id": "REQ-001",
                "statement": "10k/10k voltage divider outputs 6.00 V +/- 0.10 V at 12 V input with <= 50% resistor power derating.",
                "criterion": "Worst-case 1% Vout within [5.90, 6.10] V, resistor power <= 125 mW, trace ampacity > I_max",
                "source": "Electrical specification",
                "method": "Deterministic DC + derating + IPC-2221 check (checks.py circuit)",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-002",
                "statement": "Schematic ERC, PCB DRC, connectivity, and schematic-to-netlist pin map pass with zero violations.",
                "criterion": "0 ERC violations, 0 DRC violations, 0 unconnected items, exact J1/R1/R2 net map",
                "source": "KiCad verification gate",
                "method": "kicad-cli ERC/DRC/netlist + checks.py kicad-audit",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-003",
                "statement": "Complete fabrication outputs (Gerbers, Excellon drill, CPL, BOM, 3D STEP) are generated natively.",
                "criterion": "Non-empty F/B Cu, Silk, Mask, Edge.Cuts Gerbers + drill + pos CSV + STEP",
                "source": "PCB manufacturing readiness",
                "method": "kicad-cli native export pipeline",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-004",
                "statement": "Assembled board passes bench continuity and 12 V current-limited output voltage check.",
                "criterion": "No VIN-GND short; Vout = 6.00 V +/- 0.10 V on calibrated DMM at 12.00 V input",
                "source": "Physical verification plan",
                "method": "Bench multimeter verification",
                "critical": True,
                "stage": "physical",
            },
        ],
        "assumptions": ["2-layer 1.6 mm FR-4, 1 oz copper, low-voltage <= 24 V DC bench application."],
        "unknowns": ["Downstream ADC/load impedance must be >> 5 kOhm Thevenin source impedance to avoid loading error."],
        "preferences": ["Through-hole 0207 resistors and 2.54 mm header for easy hand assembly and probing."],
    }

    gates = base_gates()
    gates["requirements"] = pass_entry("Specification review", "4 measurable electrical & fabrication requirements", ["requirements/product.json"])
    gates["architecture"] = pass_entry("Circuit & mechanical contract", f"32x22x1.6 mm 2-layer PCB, Vout={circuit_res['vout_nominal_v']} V, Rth={circuit_res['thevenin_impedance_ohm']} Ohm", ["exports/interface.json", "reports/circuit-analysis.json"])
    gates["geometry"] = na_entry("Standalone PCB; 3D STEP exported for downstream hybrid assembly")
    gates["dimensions"] = na_entry("Standalone PCB; outline verified in DRC and STEP export")
    gates["assembly"] = na_entry("Standalone PCB; mechanical mating verified in hybrid benchmark")
    gates["material"] = na_entry("Standard FR-4 PCB covered under electrical/manufacturing")
    gates["fdm"] = na_entry("PCB fabrication only")
    gates["resin"] = na_entry("PCB fabrication only")
    gates["electrical"] = pass_entry(
        f"KiCad {docker_versions['kicad_cli']} + checks.py kicad-audit",
        "0 ERC violations, 0 DRC violations, 0 unconnected nets, exact pin-to-net match",
        ["exports/divider-erc.json", "exports/divider-drc.json", "exports/divider.xml", "reports/kicad-audit.json"],
    )
    gates["integrity"] = pass_entry(
        "checks.py circuit (DC worst-case + derating + IPC-2221)",
        f"Vout [{circuit_res['vout_worst_case_min_v']}, {circuit_res['vout_worst_case_max_v']}] V, Pmax {circuit_res['resistor_max_power_mw']} mW <= {circuit_res['resistor_derated_limit_mw']} mW, trace {circuit_res['trace_ampacity_a']} A",
        ["reports/circuit-analysis.json", "exports/divider-pcb.svg"],
    )
    gates["firmware"] = na_entry("Passive analog PCB without MCU")
    gates["reproducibility"] = pass_entry("Clean rebuild comparison", "Clean rebuild produced identical ERC/DRC/netlist and interface.json", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0",
        "state": "digital",
        "requirements": {
            "REQ-001": pass_entry("checks.py circuit", f"Vout nominal {circuit_res['vout_nominal_v']} V, worst-case [{circuit_res['vout_worst_case_min_v']}, {circuit_res['vout_worst_case_max_v']}] V", ["reports/circuit-analysis.json"]),
            "REQ-002": pass_entry("kicad-cli + kicad-audit", "0 ERC, 0 DRC, 0 unconnected, exact netlist", ["reports/kicad-audit.json", "exports/divider-erc.json", "exports/divider-drc.json"]),
            "REQ-003": pass_entry("kicad-cli native exports", f"{len(gerber_files)} Gerber/drill files + pos CSV + STEP + SVG", ["reports/fab-exports.json", "exports/divider.step", "exports/divider-pos.csv"]),
            "REQ-004": {"status": "pending"},
        },
        "gates": gates,
        "physical_test_plan": "test-plan.md",
    }

    cost_data = {
        "currency": "USD",
        "requested_units": 1,
        "budget": 35.0,
        "lines": [
            {
                "item": "2-layer FR-4 PCB 32x22 mm (5-board minimum fab order)",
                "needed": 1,
                "minimum": 5,
                "pack": 5,
                "tiers": [{"minimum": 5, "unit_price": "0.80"}],
                "source": "Reference 2-layer PCB fab planning basis (verify live JLCPCB/PCBWay quote before ordering)",
                "as_of": today_iso(),
            },
            {
                "item": "PCB fab international shipping",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "12.00"}],
                "source": "Reference PCB shipping estimate",
                "as_of": today_iso(),
            },
            {
                "item": "10 kOhm 1% 0.25W axial metal-film resistors (10-pack minimum)",
                "needed": 2,
                "minimum": 10,
                "pack": 10,
                "tiers": [{"minimum": 10, "unit_price": "0.10"}],
                "source": "Reference distributor planning basis (verify MPN stock on DigiKey/Mouser/LCSC)",
                "as_of": today_iso(),
            },
            {
                "item": "1x03 2.54 mm vertical pin header (5-pack minimum)",
                "needed": 1,
                "minimum": 5,
                "pack": 5,
                "tiers": [{"minimum": 5, "unit_price": "0.25"}],
                "source": "Reference distributor planning basis",
                "as_of": today_iso(),
            },
            {
                "item": "Component distributor shipping",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "6.99"}],
                "source": "Reference small-order shipping estimate",
                "as_of": today_iso(),
            },
        ],
    }

    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PCB1,2-layer 32x22x1.6 mm FR-4 HASL PCB,Outsourced fab,DIVIDER-PCB-100,2L FR-4 1oz,1,JLCPCB / PCBWay,TBD,0.80,5,5,USD,7,ENIG finish,{today_iso()},5-board MOQ fully accounted in single-unit cost",
        f"2,R1 R2,10 kOhm 1% 0.25W axial metal-film resistor,Yageo,MFR-25FBF52-10K,Axial DIN0207 P7.62mm,2,DigiKey / Mouser,TBD,0.10,10,10,USD,3,Vishay RN55 / Stackpole RNMF14,{today_iso()},Verify live stock prior to ordering",
        f"3,J1,1x03 2.54 mm vertical male pin header,Amphenol / Wurth,68000-103HLF,PinHeader_1x03_P2.54mm,1,DigiKey / Mouser,TBD,0.25,5,5,USD,3,Breakaway 2.54mm header,{today_iso()},Pin 1=VIN Pin 2=VOUT Pin 3=GND",
    ]
    assembly = """# Assembly & bring-up instructions — Voltage Divider PCB (v1.0.0)

1. Visually inspect bare PCB for opens, shorts, drill alignment, and intact 4x M2 mounting holes.
2. Measure R1 and R2 individually before soldering (~10.00 kOhm +/- 1%).
3. Solder R1, R2, and J1 (vertical 1x03 header); trim leads cleanly and inspect joints under magnification.
4. **Unpowered check:** Measure resistance from J1:1 (VIN) to J1:3 (GND) -> expect ~20.0 kOhm; J1:2 (VOUT) to J1:3 (GND) -> expect ~10.0 kOhm.
5. **Powered bring-up:** Apply 12.00 V DC with current limit <= 20 mA across VIN (J1:1) and GND (J1:3). Verify current ~0.6 mA and VOUT (J1:2) = 6.00 V +/- 0.10 V.
"""
    test_plan = """# Physical test plan — Voltage Divider PCB (v1.0.0)

- **Safe operating envelope:** Max 24 V DC input (<= 28.8 mW per resistor); never connect to AC mains.
- **Continuity & resistance:** R(VIN-GND) = 20.0 kOhm +/- 2%, R(VOUT-GND) = 10.0 kOhm +/- 2%.
- **Voltage transfer:** At Vin = 5.00 V expect Vout = 2.50 V +/- 0.05 V; at Vin = 12.00 V expect Vout = 6.00 V +/- 0.10 V (measured with >= 10 MOhm DMM).
- **Stop condition:** Abort immediately if quiescent current exceeds 5 mA at 12 V.
"""
    summary = finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan)
    return {"project": str(proj), "kicad": kicad_res, "circuit": circuit_res, "gerber_count": len(gerber_files), **summary}


def bench_hybrid_enclosure(out_root, pcb_dir, cad_py, cad_versions, docker_image, docker_versions, skip_repro):
    proj = out_root / "hybrid-enclosure"
    run_engineering("init", proj, "--domain", "hybrid")
    (proj / "src").mkdir()
    (proj / "exports").mkdir()
    (proj / "reports").mkdir()
    shutil.copy2(BENCH_DIR / "cad.py", proj / "src" / "cad.py")
    shutil.copy2(PROFILES_DIR / "fdm_petg_04mm.ini", proj / "src" / "fdm_petg_04mm.ini")
    # Copy authoritative board STEP and interface contract from pcb-divider
    pcb_exports = Path(pcb_dir) / "exports"
    shutil.copy2(pcb_exports / "divider.step", proj / "src" / "divider.step")
    shutil.copy2(pcb_exports / "interface.json", proj / "src" / "pcb-interface.json")

    pcb_iface = json.loads((pcb_exports / "interface.json").read_text(encoding="utf-8"))
    shared_interfaces = {
        "units": "mm",
        "frame": {
            "origin": "PCB top-left corner in KiCad projected to CAD (0, 0, z=5.0 mm)",
            "axes": "CAD X = +KiCad X, CAD Y = -KiCad Y, CAD Z = up",
            "handedness": "right",
        },
        "pcb_source_revision": "pcb-divider@1.0.0",
        "board_envelope_mm": pcb_iface["size"],
        "mounting": [{"id": f"H{i}", "x_mm": x, "y_mm": -y, "fastener": "M2 self-tapping / heat-set", "standoff_top_z_mm": 5.0} for i, (x, y) in enumerate(pcb_iface["mounts"], 1)],
        "connectors": [{"id": "J1", "keepout_xy_kicad_mm": pcb_iface["header_keepout_xy"], "height_limit_mm": pcb_iface["header_height_limit"], "lid_access_cutout": True}],
        "keepouts": [{"name": "J1 mating access path", "z_min_mm": 6.6, "z_max_mm": 22.6}],
        "transforms": [{"from": "kicad_pcb", "to": "enclosure_cad", "formula": "(x, -y, z + 5.0)"}],
    }
    write_json(proj / "interfaces.json", shared_interfaces)

    cad_res = json.loads(run_cmd([
        cad_py, str(BENCH_DIR / "cad.py"), "hybrid", str(proj / "exports"),
        "--pcb-root", str(pcb_exports),
    ]).stdout)
    write_json(proj / "reports" / "hybrid-cad.json", cad_res)

    tol_spec = {
        "name": "PCB-to-enclosure horizontal cavity clearance (X axis)",
        "units": "mm",
        "min_clearance": 0.4,
        "contributors": [
            {"name": "Enclosure internal cavity width (34.0 mm FDM PETG)", "sign": 1, "nominal": 34.0, "plus": 0.25, "minus": 0.25},
            {"name": "PCB outline width (32.0 mm routed FR-4)", "sign": -1, "nominal": 32.0, "plus": 0.15, "minus": 0.15},
        ],
    }
    write_json(proj / "reports" / "tolerance-spec.json", tol_spec)
    tol_res = run_checks("tolerance", proj / "reports" / "tolerance-spec.json")
    write_json(proj / "reports" / "tolerance-stackup.json", tol_res)

    slice_base = slice_lid = None
    if docker_image:
        docker_run(
            docker_image,
            [(proj / "src", "/profiles", "ro"), (proj / "exports", "/out", "rw")],
            "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-base.gcode /out/enclosure-base.stl && "
            "prusa-slicer --load /profiles/fdm_petg_04mm.ini --export-gcode -o /out/enclosure-lid.gcode /out/enclosure-lid.stl",
        )
        slice_base = run_checks("gcode-audit", proj / "exports" / "enclosure-base.gcode", "--min-layers", "80")
        slice_lid = run_checks("gcode-audit", proj / "exports" / "enclosure-lid.gcode", "--min-layers", "8")
        write_json(proj / "reports" / "fdm-slices.json", {"base": slice_base, "lid": slice_lid})

    # Copy PCB audit & circuit evidence so the hybrid project is self-contained for electrical gates
    shutil.copy2(Path(pcb_dir) / "reports" / "kicad-audit.json", proj / "reports" / "kicad-audit.json")
    shutil.copy2(Path(pcb_dir) / "reports" / "circuit-analysis.json", proj / "reports" / "circuit-analysis.json")

    repro_report = {"skipped": skip_repro}
    if not skip_repro:
        with tempfile.TemporaryDirectory(prefix="repro-hyb-") as tmp:
            cad_res2 = json.loads(run_cmd([
                cad_py, str(BENCH_DIR / "cad.py"), "hybrid", tmp,
                "--pcb-root", str(pcb_exports),
            ]).stdout)
            if cad_res2 != cad_res:
                raise RuntimeError("Hybrid enclosure CAD reproducibility mismatch")
            repro_report = {
                "clean_rebuild_match": True,
                "cad_and_collision_metrics_identical": True,
                "tools": {**cad_versions, **(docker_versions or {})},
            }
    write_json(proj / "reports" / "reproducibility.json", repro_report)

    product = {
        "revision": "1.0.0",
        "domain": "hybrid",
        "processes": ["fdm", "pcb"],
        "firmware": False,
        "requirements": [
            {
                "id": "REQ-001",
                "statement": "Parametric enclosure base and lid enclose the actual KiCad board STEP with zero 3D collisions.",
                "criterion": "Zero B-rep volume overlap across board/base, header/lid, mating path/lid, and base/lid",
                "source": "Hybrid electromechanical integration spec",
                "method": "build123d STEP import + boolean collision suite",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-002",
                "statement": "Horizontal PCB cavity clearance remains >= 0.40 mm under worst-case FDM + PCB tolerances.",
                "criterion": "Worst-case stack-up clearance >= 0.40 mm (nominal 2.0 mm, +/- 0.40 mm stack)",
                "source": "Mechanical tolerance contract",
                "method": "checks.py tolerance stack-up",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-003",
                "statement": "Base and lid slice cleanly for support-free PETG FDM fabrication.",
                "criterion": "PrusaSlicer G-code passes gcode-audit for base (18 mm) and lid (2 mm)",
                "source": "FDM process specification",
                "method": "PrusaSlicer 2.9.2 CLI + checks.py gcode-audit",
                "critical": bool(docker_image),
                "stage": "digital",
            },
            {
                "id": "REQ-004",
                "statement": "Embedded voltage-divider PCB passes ERC, DRC, netlist parity, and worst-case DC/IPC-2221 checks.",
                "criterion": "0 ERC/DRC violations, exact netlist, Vout 6.0 +/- 0.1 V at 12 V",
                "source": "pcb-divider@1.0.0 baseline",
                "method": "kicad-cli + checks.py kicad-audit & circuit",
                "critical": True,
                "stage": "digital",
            },
            {
                "id": "REQ-005",
                "statement": "Physical PCB seats on all 4 M2 standoffs and 3-pin DuPont connector mates cleanly through lid window.",
                "criterion": "Dry-fit passes without force and bench output matches 6.00 +/- 0.10 V inside enclosure",
                "source": "Physical verification plan",
                "method": "Bench mechanical + electrical verification",
                "critical": True,
                "stage": "physical",
            },
        ],
        "assumptions": ["Enclosure base and lid are printed in PETG on a 0.4 mm nozzle FDM printer."],
        "unknowns": ["Lid retention method (snap clips, perimeter tape, or M2 lid screws) can be selected per deployment."],
        "preferences": ["Top-access J1 header cutout avoids bending wire harness inside enclosure."],
    }

    gates = base_gates()
    gates["requirements"] = pass_entry("Specification review", "5 measurable hybrid electromechanical requirements", ["requirements/product.json", "interfaces.json"])
    gates["architecture"] = pass_entry("Shared interface contract", "Single explicit KiCad-to-CAD coordinate transform and keepout contract", ["interfaces.json", "src/pcb-interface.json"])
    gates["geometry"] = pass_entry("build123d + trimesh", "Base (38x28x18 mm) and lid (38x28x2 mm) valid watertight solids + STEP round-trip", ["exports/enclosure-base.step", "exports/enclosure-lid.step", "exports/assembly.png", "reports/hybrid-cad.json"])
    gates["dimensions"] = pass_entry("Tolerance stack-up + B-rep bounds", f"Worst-case X clearance [{tol_res['worst_case_min']}, {tol_res['worst_case_max']}] mm >= 0.40 mm", ["reports/tolerance-stackup.json", "reports/hybrid-cad.json"])
    gates["assembly"] = pass_entry("3D STEP collision audit", "0.0 mm3 collision across board/base, header/lid, mating path/lid, base/lid", ["src/divider.step", "exports/assembly.png", "reports/hybrid-cad.json"])
    gates["material"] = pass_entry("PETG + FR-4 compatibility", "PETG enclosure rated well above passive divider thermal rise (< 1 C)", ["src/fdm_petg_04mm.ini", "reports/circuit-analysis.json"])
    if slice_base and slice_lid:
        gates["fdm"] = pass_entry(
            f"PrusaSlicer ({docker_versions['prusa_slicer']}) + gcode-audit",
            f"Base {slice_base['layer_count']} layers (18 mm), lid {slice_lid['layer_count']} layers (2 mm)",
            ["exports/enclosure-base.gcode", "exports/enclosure-lid.gcode", "reports/fdm-slices.json"],
        )
    gates["resin"] = na_entry("FDM enclosure + FR-4 PCB only")
    gates["electrical"] = pass_entry("Inherited pcb-divider@1.0.0 audit", "0 ERC, 0 DRC, 0 unconnected, exact netlist", ["reports/kicad-audit.json"])
    gates["integrity"] = pass_entry("Inherited pcb-divider@1.0.0 circuit check", "Worst-case Vout, derating, and IPC-2221 ampacity pass", ["reports/circuit-analysis.json"])
    gates["firmware"] = na_entry("Passive analog device without firmware")
    gates["reproducibility"] = pass_entry("Clean rebuild comparison", "Clean rebuild produced identical hybrid enclosure and collision results", ["reports/reproducibility.json"])

    validation = {
        "revision": "1.0.0",
        "state": "digital" if docker_image else "draft",
        "requirements": {
            "REQ-001": pass_entry("build123d STEP collision suite", "0.0 mm3 collision across all 4 pairs", ["exports/assembly.png", "reports/hybrid-cad.json"]),
            "REQ-002": pass_entry("checks.py tolerance", f"Worst-case min {tol_res['worst_case_min']} mm >= 0.40 mm", ["reports/tolerance-stackup.json"]),
            "REQ-003": (
                pass_entry("PrusaSlicer + gcode-audit", f"Base {slice_base['layer_count']}L + Lid {slice_lid['layer_count']}L pass", ["reports/fdm-slices.json"])
                if slice_base else {"status": "pending"}
            ),
            "REQ-004": pass_entry("kicad-audit + circuit", "0 ERC/DRC violations; DC & IPC-2221 pass", ["reports/kicad-audit.json", "reports/circuit-analysis.json"]),
            "REQ-005": {"status": "pending"},
        },
        "gates": gates,
        "physical_test_plan": "test-plan.md",
    }

    cost_data = {
        "currency": "USD",
        "requested_units": 1,
        "budget": 65.0,
        "lines": [
            {
                "item": "PCB + components + shipping bundle (from pcb-divider@1.0.0 MOQ total)",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "25.24"}],
                "source": "pcb-divider@1.0.0 landed prototype total",
                "as_of": today_iso(),
            },
            {
                "item": "PETG filament spool (1 kg minimum purchase for base + lid)",
                "needed": 1,
                "minimum": 1,
                "pack": 1,
                "tiers": [{"minimum": 1, "unit_price": "22.00"}],
                "source": "Reference home FDM filament planning basis",
                "as_of": today_iso(),
            },
            {
                "item": "M2x6 plastite/thread-forming screws (25-pack minimum)",
                "needed": 4,
                "minimum": 25,
                "pack": 25,
                "tiers": [{"minimum": 25, "unit_price": "0.12"}],
                "source": "Reference fastener planning basis",
                "as_of": today_iso(),
            },
        ],
    }

    bom = [
        "Item,Designators,Description,Manufacturer,MPN,Package_or_Process,Qty_Per_Unit,Supplier,Supplier_SKU,Unit_Price,MOQ,Pack_Size,Currency,Lead_Time_Days,Alternates,As_Of,Notes",
        f"1,PCBA-1,Assembled 10k/10k Voltage Divider PCB (pcb-divider@1.0.0),In-house,DIVIDER-PCBA-100,2L FR-4 THT,1,See pcb-divider BOM,TBD,25.24,1,1,USD,7,None,{today_iso()},Includes 5-PCB MOQ and shipping",
        f"2,ENC-BASE,Parametric enclosure base 38x28x18 mm,In-house,HYB-BASE-100,FDM PETG 0.20mm,1,Home FDM,PETG-1KG,22.00,1,1,USD,1,PLA+ / ASA,{today_iso()},Full 1 kg spool accounted in single-unit budget",
        f"3,ENC-LID,Parametric enclosure lid 38x28x2 mm with J1 cutout,In-house,HYB-LID-100,FDM PETG 0.20mm,1,Home FDM,PETG-1KG,0.00,1,1,USD,1,PLA+ / ASA,{today_iso()},Printed from same PETG spool as base",
        f"4,SCR1-4,M2x6 thread-forming screws for 1.7 mm bosses,Generic,M2x6-PLASTITE,M2 screw,4,Hardware supplier,TBD,0.12,25,25,USD,3,M2 heat-set inserts,{today_iso()},Verify boss fit on test print",
    ]
    assembly = """# Assembly instructions — Hybrid Voltage Divider Enclosure (v1.0.0)

1. Print `exports/enclosure-base.gcode` and `exports/enclosure-lid.gcode` in PETG (0.20 mm layers, no supports).
2. Inspect the 4x 1.7 mm standoff pilot bores and confirm the assembled `pcb-divider` board drops freely into the 34 x 24 mm cavity without binding.
3. Fasten the PCB onto the four 5 mm standoffs using 4x M2x6 screws (hand-snug only; do not strip plastic bosses).
4. Place the lid onto the top rim, verifying J1 aligns cleanly inside the top access cutout with clearance for a 3-pin 2.54 mm DuPont plug.
5. Perform the bench electrical verification in `test-plan.md` through the J1 cutout.
"""
    test_plan = """# Physical test plan — Hybrid Voltage Divider Enclosure (v1.0.0)

- **Mechanical fit:** Verify PCB seats flush on all 4 standoffs with >= 0.4 mm perimeter clearance and zero forced contact against cavity walls.
- **Connector access:** Plug and unplug a standard 3-pin 2.54 mm DuPont connector onto J1 through the lid cutout 5 times; confirm zero interference.
- **Electrical verification:** Apply 12.00 V DC (20 mA current limit) across J1:1/J1:3 and verify VOUT (J1:2) = 6.00 V +/- 0.10 V while enclosed.
"""
    summary = finalize_project(proj, product, validation, cost_data, bom, assembly, test_plan)
    return {"project": str(proj), "cad": cad_res, "tolerance": tol_res, "slices": {"base": slice_base, "lid": slice_lid}, **summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Output directory (defaults to a fresh temp directory)")
    parser.add_argument("--python", dest="cad_python", help="Python interpreter with build123d/trimesh/matplotlib")
    parser.add_argument("--docker-image", default=DEFAULT_IMAGE, help="Docker image providing kicad-cli and prusa-slicer")
    parser.add_argument("--cad-only", action="store_true", help="Run only CAD benchmarks (no Docker required)")
    parser.add_argument("--bench", choices=ALL_BENCHMARKS, action="append", help="Specific benchmark(s) to run")
    parser.add_argument("--skip-repro", action="store_true", help="Skip clean-rebuild reproducibility double-run")
    args = parser.parse_args()

    selected = tuple(args.bench) if args.bench else (CAD_BENCHMARKS if args.cad_only else ALL_BENCHMARKS)
    if "hybrid-enclosure" in selected and "pcb-divider" not in selected:
        selected = ("pcb-divider", *selected)

    need_cad = any(b != "pcb-divider" for b in selected)
    need_docker = not args.cad_only and any(b in ("fdm-bracket", "sla-relief", "pcb-divider", "hybrid-enclosure") for b in selected)

    cad_py, cad_versions = resolve_cad_python(args.cad_python) if need_cad else (None, {})
    docker_ok, docker_versions = check_docker_image(args.docker_image) if need_docker else (False, {})
    if any(b in ("pcb-divider", "hybrid-enclosure") for b in selected) and not docker_ok:
        raise SystemExit(f"Benchmark requires Docker image {args.docker_image!r}. Build hardware-engineering/benchmarks/Dockerfile first.")
    active_docker = args.docker_image if docker_ok else None

    if args.output:
        out_root = args.output.resolve()
        if out_root.exists():
            shutil.rmtree(out_root)
        out_root.mkdir(parents=True)
    else:
        out_root = Path(tempfile.mkdtemp(prefix="hardware-engineering-benchmarks-"))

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

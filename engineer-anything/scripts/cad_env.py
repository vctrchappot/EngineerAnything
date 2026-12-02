#!/usr/bin/env python3
"""Cross-platform resolution of the CAD/simulation Python interpreter (stdlib only).

The heavy stack (build123d/OCP, gmsh, trimesh, shapely, SciPy) usually lives in a dedicated virtual
environment, not in the interpreter that runs ``engineer.py``. Every tool that needs it calls
``resolve_cad_python()`` instead of hard-coding a path. Resolution order:

1. ``HARDWARE_CAD_PYTHON`` (explicit interpreter path)
2. ``~/.engineer-anything/venv`` (created by ``engineer.py setup --apply``)
3. legacy ``/tmp/hardware-engineering-venv`` (older docs and CI images)
4. ``sys.executable`` (the running interpreter)

Binary locations follow the platform: ``Scripts\\python.exe`` on Windows, ``bin/python`` elsewhere.
"""
import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

ENV_VAR = "HARDWARE_CAD_PYTHON"
CAD_PYTHON_VERSION = "3.12"
LEGACY_VENV = "/tmp/hardware-engineering-venv"
CAD_MODULES = ("build123d", "trimesh", "matplotlib", "pygltflib", "ezdxf")
RENDER_ENV_VAR = "EA_RENDER_PYTHON"
RENDER_PYTHON_VERSION = "3.11"          # bpy 4.5 wheels are built for CPython 3.11 only
RENDER_PACKAGES = ("bpy==4.5.*",)


def is_windows(platform=None):
    return (platform or sys.platform).startswith(("win", "cygwin"))


def _pure(platform):
    return PureWindowsPath if is_windows(platform) else PurePosixPath


def default_venv(home=None, platform=None):
    """Default environment directory managed by ``engineer.py setup``."""
    base = home if home is not None else Path.home()
    return _pure(platform)(str(base)) / ".engineer-anything" / "venv"


def default_render_venv(home=None, platform=None):
    """Render environment (bpy) managed by ``engineer.py setup --profile render``."""
    base = home if home is not None else Path.home()
    return _pure(platform)(str(base)) / ".engineer-anything" / "render-venv"


def venv_python(venv, platform=None):
    """Interpreter inside a virtual environment, using the platform's layout."""
    pure = _pure(platform)
    if is_windows(platform):
        return pure(str(venv)) / "Scripts" / "python.exe"
    return pure(str(venv)) / "bin" / "python"


def cad_python_candidates(environ=None, platform=None, home=None, executable=None):
    """Ordered ``[(source, path), ...]`` candidates; paths are strings in the platform's syntax."""
    environ = os.environ if environ is None else environ
    rows = []
    explicit = (environ.get(ENV_VAR) or "").strip()
    if explicit:
        rows.append(("env:" + ENV_VAR, explicit))
    rows.append(("default-venv", str(venv_python(default_venv(home, platform), platform))))
    rows.append(("legacy-venv", str(venv_python(LEGACY_VENV, platform))))
    rows.append(("sys.executable", executable or sys.executable))
    seen, unique = set(), []
    for source, path in rows:
        if path and path not in seen:
            seen.add(path)
            unique.append((source, path))
    return unique


def python_imports(python, modules, timeout=60):
    """True when ``python`` exists and can import every module in ``modules``."""
    if not python or not Path(python).exists():
        return False
    if not modules:
        return True
    try:
        proc = subprocess.run(
            [str(python), "-c", "import " + ", ".join(modules)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def resolve_cad_python(require=(), environ=None, platform=None, home=None, executable=None, exists=None, probe=None):
    """Return ``{"python", "source", "candidates"}`` for the first usable interpreter.

    With ``require`` (module names), the first existing candidate that imports all of them wins;
    otherwise the first existing candidate. ``HARDWARE_CAD_PYTHON`` is always honoured when it exists,
    so an explicit choice is never silently overridden. Falls back to ``sys.executable``.
    """
    exists = exists or (lambda p: Path(p).exists())
    probe = probe or python_imports
    candidates = cad_python_candidates(environ, platform, home, executable)
    report = []
    chosen = None
    for source, path in candidates:
        present = bool(exists(path))
        row = {"source": source, "python": path, "exists": present}
        if present and chosen is None:
            if source.startswith("env:") or not require or probe(path, tuple(require)):
                chosen = (source, path)
                row["selected"] = True
        report.append(row)
    if chosen is None:
        fallback = executable or sys.executable
        chosen = ("sys.executable", fallback)
    return {"python": chosen[1], "source": chosen[0], "candidates": report}


def resolve_render_python(environ=None, platform=None, home=None, exists=None, probe=None):
    """``{"python", "source", "candidates"}`` of the interpreter that imports ``bpy`` (python None if absent).

    Order: ``EA_RENDER_PYTHON`` -> default render venv -> the running interpreter (e.g. inside Blender).
    """
    environ = os.environ if environ is None else environ
    exists = exists or (lambda p: Path(p).exists())
    probe = probe or python_imports
    rows = []
    explicit = (environ.get(RENDER_ENV_VAR) or "").strip()
    if explicit:
        rows.append(("env:" + RENDER_ENV_VAR, explicit))
    rows.append(("render-venv", str(venv_python(default_render_venv(home, platform), platform))))
    rows.append(("sys.executable", sys.executable))
    report, chosen = [], None
    for source, path in rows:
        present = bool(exists(path))
        row = {"source": source, "python": path, "exists": present}
        if present and chosen is None and probe(path, ("bpy",)):
            chosen = (source, path)
            row["selected"] = True
        report.append(row)
    return {"python": chosen[1] if chosen else None, "source": chosen[0] if chosen else None, "candidates": report}


def cad_python(require=CAD_MODULES):
    """Convenience: interpreter path only."""
    return resolve_cad_python(require)["python"]


DIST_PROBE = (
    "import importlib.metadata as m, json, sys, platform\n"
    "out = {}\n"
    "for name in json.loads(sys.argv[1]):\n"
    "    try:\n"
    "        out[name] = m.version(name)\n"
    "    except m.PackageNotFoundError:\n"
    "        out[name] = None\n"
    "print(json.dumps({'python_version': platform.python_version(), 'versions': out}))\n"
)


def query_distributions(python, names, timeout=60):
    """Installed versions of ``names`` inside ``python`` (subprocess, so any interpreter works).

    Returns ``{"python_version": str|None, "versions": {name: version|None}, "error": str|None}``.
    """
    names = sorted(set(names))
    try:
        proc = subprocess.run(
            [str(python), "-c", DIST_PROBE, json.dumps(names)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip()[-400:] or f"exit {proc.returncode}")
        data = json.loads(proc.stdout)
        return {"python_version": data["python_version"], "versions": data["versions"], "error": None}
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {"python_version": None, "versions": {n: None for n in names}, "error": str(exc)}


def env_var_command(python, platform=None):
    """Shell command that persists ``HARDWARE_CAD_PYTHON`` for the user."""
    if is_windows(platform):
        return f'setx {ENV_VAR} "{python}"'
    return f'export {ENV_VAR}="{python}"  # add to ~/.bashrc or ~/.zshrc'


if __name__ == "__main__":
    print(json.dumps(resolve_cad_python(CAD_MODULES), indent=2))

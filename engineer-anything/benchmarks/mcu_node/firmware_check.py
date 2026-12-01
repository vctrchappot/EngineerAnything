#!/usr/bin/env python3
"""EA-ENV-01 firmware gate, run inside engineer-anything-firmware (offline):

    python3 firmware_check.py /src/firmware /out

1. PlatformIO build (-Werror) -> ELF/BIN + sha256 + flash/RAM use from arm-none-eabi-size
2. Host unit tests of the portable app library (gcc, then gcc with ASan + UBSan)
3. Renode 1.17 HIL suite (Robot Framework) against the built ELF
Writes /out/firmware-report.json; exits non-zero if any step fails. Nothing is flashed to hardware.
"""
import hashlib
import os
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

FLASH_KB, RAM_KB = 512, 128  # STM32F411CE


def sh(cmd, cwd=None, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env, shell=isinstance(cmd, str), capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"$ {cmd}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    return proc.stdout


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    work = Path("/tmp/fw")
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    out.mkdir(parents=True, exist_ok=True)
    rep = {}

    sh(["pio", "run"], cwd=work)
    core = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
    tc = core / "packages/toolchain-gccarmnoneeabi/bin"  # PlatformIO-pinned toolchain
    elf = work / ".pio/build/ea_env_01/firmware.elf"
    binf = elf.with_suffix(".bin")
    size_line = sh([str(tc / "arm-none-eabi-size"), "-B", str(elf)]).splitlines()[-1].split()
    text, data, bss = (int(v) for v in size_line[:3])
    shutil.copy2(elf, out / "ea-env-01.elf")
    shutil.copy2(binf, out / "ea-env-01.bin")
    rep["build"] = {
        "platformio": sh(["pio", "--version"]).strip(),
        "toolchain": sh([str(tc / "arm-none-eabi-gcc"), "--version"]).splitlines()[0],
        "flash_bytes": text + data, "ram_bytes": data + bss,
        "flash_pct": round(100 * (text + data) / (FLASH_KB * 1024), 2),
        "ram_pct": round(100 * (data + bss) / (RAM_KB * 1024), 2),
        "bin_sha256": hashlib.sha256(binf.read_bytes()).hexdigest(),
        "werror": True,
    }

    host = {}
    for name, flags in (("plain", []), ("asan_ubsan", ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"])):
        exe = f"/tmp/test_app_{name}"
        sh(["gcc", "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", *flags, "-Ilib/app",
            *map(str, sorted((work / "lib/app").glob("*.c"))), "test_host/test_app.c", "-o", exe], cwd=work)
        res = json.loads(sh([exe]).strip().splitlines()[-1])
        if res["failures"]:
            raise SystemExit(f"host tests {name}: {res}")
        host[name] = res
    rep["host_tests"] = {"compiler": sh(["gcc", "--version"]).splitlines()[0], **host}

    results = out / "renode"
    env = {**os.environ, "EA_FW_ELF": str(elf), "EA_SIM_DIR": str(work / "sim")}
    results.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(["renode-test", "-r", str(results), str(work / "sim/ea_env_01.robot")],
                          capture_output=True, text=True, env=env, cwd=results)
    xml = next(results.rglob("robot_output.xml"), None)
    if xml is None:
        raise SystemExit(f"renode-test produced no robot_output.xml\n{proc.stdout[-3000:]}\n{proc.stderr[-2000:]}")
    tests = [{"name": t.get("name"), "status": t.find("status").get("status")}
             for t in ET.parse(xml).getroot().iter("test")]
    renode_v = re.search(r"Renode v?([0-9.]+)", sh("renode --version || true") or "")
    rep["renode"] = {"version": renode_v.group(1) if renode_v else "unknown", "tests": tests,
                     "passed": sum(t["status"] == "PASS" for t in tests), "total": len(tests)}
    if proc.returncode != 0 or rep["renode"]["passed"] != len(tests) or not tests:
        raise SystemExit(f"Renode suite failed: {tests}\n{proc.stdout[-2000:]}")
    (out / "firmware-report.json").write_text(json.dumps(rep, indent=2) + "\n")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()

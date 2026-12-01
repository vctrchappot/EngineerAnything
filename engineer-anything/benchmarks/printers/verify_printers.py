#!/usr/bin/env python3
"""End-to-end verification of scripts/adapters/printer_link.py against REAL printer-host software:

    python3 verify_printers.py GCODE [--image engineer-anything-printers:debian13] [--out report.json]

Starts a throwaway engineer-anything-printers container (OctoPrint + bundled Virtual Printer,
Moonraker without Klipper), obtains API keys the way a user would (OctoPrint: login + CSRF +
per-user key; Moonraker: key read from the trusted loopback), then asserts:
  OctoPrint : status/files; upload without --authorize refused (exit 3, nothing stored);
              authorized upload+start -> virtual printer "Printing"; second start refused while busy;
              authorized cancel -> job leaves "Printing"; audit log never contains the API key.
  Moonraker : bad key -> 401; authorized upload; slicer metadata parsed by Moonraker;
              start refused because Klipper is not ready.
No physical machine is involved. Exit 0 only if every assertion holds.
"""
import argparse
import http.client
import http.cookiejar
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINK = ROOT / "scripts" / "adapters" / "printer_link.py"
TEST_USER, TEST_PASS = "ea", "ea-test-only"  # created by start.sh inside the throwaway container


def sh(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def link(host, url, env, *args, log):
    proc = subprocess.run([sys.executable, str(LINK), "--host", host, "--url", url, "--log", str(log), *args],
                          capture_output=True, text=True, env={**os.environ, **env})
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {"raw": proc.stdout, "stderr": proc.stderr}
    return proc.returncode, out


def wait_http(url, seconds=180, *, octoprint_startup=False):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3):
                return
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return
            raise
        except OSError:
            pass  # Includes RemoteDisconnected during the HTTP server handoff.
        except http.client.BadStatusLine as exc:
            # OctoPrint 2.0.2's intermediary server writes a bare body for unknown paths.
            if not octoprint_startup or exc.line != "Not found":
                raise
        time.sleep(2)
    raise SystemExit(f"timeout waiting for {url}")


def octoprint_key(base):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(base + "/", timeout=10).read()

    def csrf():
        return next(c.value for c in jar if c.name.startswith("csrf_token"))

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else b"",
                                     method="POST", headers={"Content-Type": "application/json", "X-CSRF-Token": csrf()})
        return json.loads(opener.open(req, timeout=10).read() or b"{}")

    post("/api/login", {"user": TEST_USER, "pass": TEST_PASS, "remember": False})
    return post(f"/api/access/users/{TEST_USER}/apikey", None)["apikey"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gcode", type=Path)
    ap.add_argument("--image", default="engineer-anything-printers:debian13")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--min-layers", type=int, default=1)
    args = ap.parse_args()
    gcode = args.gcode.resolve()
    checks = []

    def check(name, cond, detail=None):
        checks.append({"check": name, "pass": bool(cond), **({"detail": detail} if detail is not None else {})})

    cid = sh("docker", "run", "-d", "-p", "127.0.0.1::5000", "-p", "127.0.0.1::7125", args.image)
    try:
        op = "http://" + sh("docker", "port", cid, "5000/tcp").splitlines()[0]
        mr = "http://" + sh("docker", "port", cid, "7125/tcp").splitlines()[0]
        wait_http(op + "/api/version", octoprint_startup=True)
        wait_http(mr + "/server/info")
        op_env = {"OCTOPRINT_API_KEY": octoprint_key(op)}
        mr_env = {"MOONRAKER_API_KEY": json.loads(sh("docker", "exec", cid, "curl", "-s", "localhost:7125/access/api_key"))["result"]}
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "actions.jsonl"
            pf = ["--min-layers", str(args.min_layers)]
            # --- OctoPrint + Virtual Printer -----------------------------------------------------
            for _ in range(30):  # virtual printer autoconnect
                rc, st = link("octoprint", op, op_env, "status", log=log)
                if rc == 0 and st.get("ready"):
                    break
                time.sleep(2)
            check("octoprint status ready", rc == 0 and st.get("ready"), {k: st.get(k) for k in ("server", "state")})
            versions = {"octoprint": st.get("server")}
            rc, out = link("octoprint", op, op_env, "upload", str(gcode), "--start", *pf, log=log)
            rc_files, files = link("octoprint", op, op_env, "files", log=log)
            check("octoprint upload without --authorize refused, nothing stored",
                  rc == 3 and rc_files == 0 and not files["files"], out.get("refused"))
            rc, out = link("octoprint", op, op_env, "upload", str(gcode), "--start", *pf,
                           "--authorize", "verify_printers.py: virtual printer only", log=log)
            check("octoprint authorized upload+start", rc == 0 and out["result"]["started"], out.get("result"))
            state = None
            for _ in range(20):
                _, st = link("octoprint", op, op_env, "status", log=log)
                state = st.get("state")
                if st.get("printing"):
                    break
                time.sleep(1)
            check("virtual printer is printing the uploaded file", st.get("printing") and st["job"]["file"] == gcode.name,
                  {"state": state, "job": st.get("job")})
            rc, out = link("octoprint", op, op_env, "upload", str(gcode), "--start", *pf, "--authorize", "busy test", log=log)
            check("second start refused while printing", rc == 3, out.get("refused"))
            rc, out = link("octoprint", op, op_env, "cancel", "--authorize", "verify_printers.py: cancel", log=log)
            for _ in range(30):
                _, st = link("octoprint", op, op_env, "status", log=log)
                if not st.get("printing"):
                    break
                time.sleep(1)
            check("authorized cancel stops the job", rc == 0 and not st.get("printing"), {"state": st.get("state")})
            # --- Moonraker (no Klipper) ----------------------------------------------------------
            rc, out = link("moonraker", mr, {"MOONRAKER_API_KEY": "not-the-key"}, "status", log=log)
            check("moonraker rejects a wrong API key", rc == 1 and "401" in out.get("error", ""))
            rc, st = link("moonraker", mr, mr_env, "status", log=log)
            versions["moonraker"] = st.get("server")
            check("moonraker status", rc == 0 and st.get("api"), {k: st.get(k) for k in ("server", "api", "klippy_state")})
            rc, out = link("moonraker", mr, mr_env, "upload", str(gcode), *pf, "--authorize", "verify_printers.py: file API", log=log)
            check("moonraker authorized upload", rc == 0 and out["result"]["stored_as"] == gcode.name, out.get("result"))
            sys.path.insert(0, str(LINK.parent))
            import printer_link as pl
            md = pl.Moonraker(pl.Client(mr, mr_env["MOONRAKER_API_KEY"])).metadata(gcode.name)
            check("moonraker parsed slicer metadata", md.get("slicer") and md.get("layer_height"),
                  {k: md.get(k) for k in ("slicer", "slicer_version", "layer_height", "object_height", "estimated_time")})
            rc, out = link("moonraker", mr, mr_env, "upload", str(gcode), "--start", *pf, "--authorize", "no klippy", log=log)
            check("moonraker start refused while Klipper is not ready", rc == 3, out.get("refused"))
            log_text = log.read_text()
            check("audit log holds every write and no API key",
                  op_env["OCTOPRINT_API_KEY"] not in log_text and mr_env["MOONRAKER_API_KEY"] not in log_text
                  and len(log_text.splitlines()) >= 5, {"entries": len(log_text.splitlines())})
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True)
    report = {"image": args.image, "versions": versions, "gcode": str(gcode), "checks": checks,
              "pass": all(c["pass"] for c in checks)}
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

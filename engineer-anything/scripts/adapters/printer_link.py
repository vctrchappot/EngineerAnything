#!/usr/bin/env python3
"""Printer-host link for OctoPrint, Moonraker (Klipper) and PrusaLink, using the standard library only.

    printer_link.py --host octoprint --url http://octopi.local status
    printer_link.py --host moonraker --url http://voron.local:7125 files
    printer_link.py --host octoprint --url ... preflight part.gcode --bed-mm 220 220 250
    printer_link.py --host octoprint --url ... upload part.gcode [--start] --authorize "Alice, chat 2026-12-01: print bracket v3"
    printer_link.py --host octoprint --url ... cancel --authorize "Alice: stop the job"

Read actions (status, files, preflight) never change the machine. Write actions (upload, start,
cancel) require ALL of the following, otherwise nothing is sent (exit 3) and the plan is printed:
  * --authorize with the human authorization text (who approved, what job), recorded verbatim;
  * a passing G-code preflight (checks.py gcode-audit + optional bed envelope);
  * for --start: the host reports an idle/ready printer;
  * a host whose write path was verified (OctoPrint, Moonraker); PrusaLink needs --allow-unverified-host.
Every write is appended to --log (JSONL: time, host, url, action, file sha256, authorization, result).
API keys are read from an environment variable (--api-key-env), never from argv, and never logged.
Exit codes: 0 ok, 1 transport/host error, 2 preflight failed, 3 refused by a safety gate.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from checks import gcode_audit  # noqa: E402

DEFAULT_KEY_ENV = {"octoprint": "OCTOPRINT_API_KEY", "moonraker": "MOONRAKER_API_KEY", "prusalink": "PRUSALINK_API_KEY"}
WRITE_VERIFIED = {"octoprint": True, "moonraker": True, "prusalink": False}


class HostError(RuntimeError):
    pass


class Refused(RuntimeError):
    pass


class Client:
    def __init__(self, url, api_key=None, timeout=20.0):
        self.base = url.rstrip("/")
        self.key = api_key
        self.timeout = timeout

    def request(self, method, path, body=None, headers=None, ok=(200, 201, 202, 204)):
        hdrs = {"Accept": "application/json", **(headers or {})}
        if self.key:
            hdrs["X-Api-Key"] = self.key
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=body, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            with exc:
                status, raw = exc.code, exc.read()
        except (urllib.error.URLError, OSError) as exc:
            raise HostError(f"{method} {path}: {exc}") from None
        if status not in ok:
            raise HostError(f"{method} {path}: HTTP {status} {raw[:300].decode(errors='replace')}")
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            return {"raw": raw.decode(errors="replace")}

    def multipart(self, path, fields, file_field, file_path):
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        name = Path(file_path).name
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n".encode())
        parts.append(Path(file_path).read_bytes())
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        return self.request("POST", path, b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={boundary}"})


# ---------------------------------------------------------------------------------------------
# Host drivers: each returns plain dicts; "ready" means a new job may start now.

class OctoPrint:
    def __init__(self, c):
        self.c = c

    def status(self):
        ver = self.c.request("GET", "/api/version")
        conn = self.c.request("GET", "/api/connection")
        job = self.c.request("GET", "/api/job")
        state = conn.get("current", {}).get("state", "unknown")
        try:
            printer = self.c.request("GET", "/api/printer?exclude=sd")
        except HostError:
            printer = {}
        flags = printer.get("state", {}).get("flags", {})
        return {"host": "octoprint", "server": ver.get("server"), "api": ver.get("api"), "state": state,
                "ready": bool(flags.get("operational") and flags.get("ready") and not flags.get("printing")),
                "printing": bool(flags.get("printing")), "temperature": printer.get("temperature"),
                "job": {"file": (job.get("job", {}).get("file") or {}).get("name"),
                        "completion_pct": (job.get("progress") or {}).get("completion")}}

    def files(self):
        res = self.c.request("GET", "/api/files?recursive=true")
        return [{"name": f.get("name"), "size": f.get("size"), "path": f.get("path")}
                for f in res.get("files", []) if f.get("type") == "machinecode"]

    def upload(self, path, start):
        fields = {"select": "true", "print": "true"} if start else {}
        res = self.c.multipart("/api/files/local", fields, "file", path)
        return {"stored_as": (res.get("files", {}).get("local") or {}).get("name"), "started": bool(start),
                "done": res.get("done")}

    def cancel(self):
        self.c.request("POST", "/api/job", {"command": "cancel"})
        return {"cancel_requested": True}


class Moonraker:
    def __init__(self, c):
        self.c = c

    def status(self):
        info = self.c.request("GET", "/server/info").get("result", {})
        out = {"host": "moonraker", "server": info.get("moonraker_version"), "api": info.get("api_version_string"),
               "klippy_state": info.get("klippy_state"), "klippy_connected": info.get("klippy_connected"),
               "state": info.get("klippy_state"), "ready": False, "printing": False}
        if info.get("klippy_state") == "ready":
            q = self.c.request("GET", "/printer/objects/query?print_stats&virtual_sdcard").get("result", {})
            ps = q.get("status", {}).get("print_stats", {})
            out.update({"state": ps.get("state"), "printing": ps.get("state") in ("printing", "paused"),
                        "ready": ps.get("state") in ("standby", "complete", "cancelled", "error"),
                        "job": {"file": ps.get("filename"),
                                "completion_pct": round(100 * q.get("status", {}).get("virtual_sdcard", {}).get("progress", 0), 2)}})
        return out

    def files(self):
        res = self.c.request("GET", "/server/files/list?root=gcodes").get("result", [])
        return [{"name": f.get("path"), "size": f.get("size")} for f in res]

    def metadata(self, name):
        return self.c.request("GET", "/server/files/metadata?filename=" + urllib.parse.quote(name)).get("result", {})

    def upload(self, path, start):
        fields = {"root": "gcodes", **({"print": "true"} if start else {})}
        res = self.c.multipart("/server/files/upload", fields, "file", path)
        return {"stored_as": (res.get("item") or {}).get("path"), "started": bool(res.get("print_started")),
                "action": res.get("action")}

    def cancel(self):
        self.c.request("POST", "/printer/print/cancel")
        return {"cancel_requested": True}


class PrusaLink:
    """PrusaLink local API v1 (Prusa MK4/XL/MINI firmware). Read path documented; write path untested here."""

    def __init__(self, c):
        self.c = c

    def status(self):
        st = self.c.request("GET", "/api/v1/status")
        p = st.get("printer", {})
        state = str(p.get("state", "unknown")).upper()
        return {"host": "prusalink", "state": state, "ready": state in ("IDLE", "FINISHED", "STOPPED"),
                "printing": state in ("PRINTING", "PAUSED"), "job": st.get("job")}

    def files(self):
        res = self.c.request("GET", "/api/v1/files/usb")
        return [{"name": f.get("name"), "size": f.get("size")} for f in res.get("children", [])]

    def upload(self, path, start):
        name = urllib.parse.quote(Path(path).name)
        self.c.request("PUT", f"/api/v1/files/usb/{name}", Path(path).read_bytes(),
                       {"Content-Type": "application/octet-stream", "Overwrite-File": "?0",
                        "Print-After-Upload": "?1" if start else "?0"})
        return {"stored_as": Path(path).name, "started": bool(start)}

    def cancel(self):
        job = self.c.request("GET", "/api/v1/job")
        self.c.request("DELETE", f"/api/v1/job/{job['id']}")
        return {"cancel_requested": True}


DRIVERS = {"octoprint": OctoPrint, "moonraker": Moonraker, "prusalink": PrusaLink}


# ---------------------------------------------------------------------------------------------

_XY = re.compile(r"([XYZ])(-?\d+(?:\.\d+)?)")


def gcode_extents(path):
    """Absolute-mode G0/G1 extents of extruding and travel moves (mm). Relative-mode (G91) sections
    are rejected rather than guessed."""
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    absolute = True
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            code = line.split(";", 1)[0].strip()
            if not code:
                continue
            word = code.split()[0].upper()
            if word == "G91":
                absolute = False
            elif word == "G90":
                absolute = True
            elif word in ("G0", "G1") and absolute:
                for axis, val in _XY.findall(code.upper()):
                    i = "XYZ".index(axis)
                    v = float(val)
                    lo[i], hi[i] = min(lo[i], v), max(hi[i], v)
            elif word in ("G0", "G1") and not absolute and _XY.search(code.upper().replace("E", "")):
                raise ValueError("relative-mode (G91) XYZ moves present; extents cannot be bounded statically")
    return [None if lo[i] == float("inf") else [round(lo[i], 3), round(hi[i], 3)] for i in range(3)]


def preflight(path, bed=None, min_layers=1):
    path = Path(path)
    findings = []
    if path.suffix.lower() not in (".gcode", ".gco", ".g", ".bgcode"):
        findings.append(f"not a G-code file: {path.name}")
    if path.suffix.lower() == ".bgcode":
        findings.append("binary G-code cannot be audited by this preflight; export ASCII G-code")
        return {"file": str(path), "pass": False, "findings": findings}
    audit = gcode_audit(path, min_layers=min_layers)
    if not audit.get("pass"):
        findings.append(f"gcode-audit failed: layers={audit.get('layer_count')} (min {min_layers}), "
                        f"extrusion_moves={audit.get('extrusion_moves')}, z_max={audit.get('z_max_mm')}")
    try:
        ext = gcode_extents(path)
    except ValueError as exc:
        ext, findings = None, findings + [str(exc)]
    if bed and ext:
        for axis, (rng, limit) in zip("XYZ", zip(ext, bed)):
            if rng and (rng[0] < -1e-6 or rng[1] > limit + 1e-6):
                findings.append(f"{axis} travel {rng} outside bed 0..{limit} mm")
    return {"file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "layers": audit.get("layer_count"), "z_max_mm": audit.get("z_max_mm"),
            "extents_mm": ext, "bed_mm": bed, "pass": not findings, "findings": findings}


def log_action(log_path, entry):
    entry = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **entry}
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", choices=sorted(DRIVERS), required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--api-key-env", help="environment variable holding the API key (default per host)")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--log", type=Path, default=Path("printer-actions.jsonl"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("files")
    for name in ("preflight", "upload"):
        p = sub.add_parser(name)
        p.add_argument("gcode", type=Path)
        p.add_argument("--bed-mm", type=float, nargs=3, metavar=("X", "Y", "Z"))
        p.add_argument("--min-layers", type=int, default=1)
        if name == "upload":
            p.add_argument("--start", action="store_true", help="start printing after upload")
    sub.choices["upload"].add_argument("--authorize", default="", help="human authorization text (required)")
    sub.choices["upload"].add_argument("--allow-unverified-host", action="store_true")
    c = sub.add_parser("cancel")
    c.add_argument("--authorize", default="")
    c.add_argument("--allow-unverified-host", action="store_true")
    args = ap.parse_args(argv)

    key = os.environ.get(args.api_key_env or DEFAULT_KEY_ENV[args.host]) or None
    driver = DRIVERS[args.host](Client(args.url, key, args.timeout))
    try:
        if args.cmd == "status":
            out = driver.status()
        elif args.cmd == "files":
            out = {"files": driver.files()}
        elif args.cmd == "preflight":
            out = preflight(args.gcode, args.bed_mm, args.min_layers)
            print(json.dumps(out, indent=2))
            return 0 if out["pass"] else 2
        else:
            plan = {"host": args.host, "url": args.url, "action": args.cmd}
            if args.cmd == "upload":
                pf = preflight(args.gcode, args.bed_mm, args.min_layers)
                plan.update({"file": pf["file"], "sha256": pf.get("sha256"), "start": args.start})
                if not pf["pass"]:
                    print(json.dumps({"refused": "preflight failed", "preflight": pf}, indent=2))
                    return 2
            gates = []
            if not args.authorize.strip():
                gates.append("missing --authorize (explicit human authorization is required for machine actions)")
            if not WRITE_VERIFIED[args.host] and not args.allow_unverified_host:
                gates.append(f"{args.host} write path is not verified in this project; pass --allow-unverified-host to accept")
            if gates:
                print(json.dumps({"refused": gates, "dry_run_plan": plan}, indent=2))
                return 3
            if args.cmd == "upload" and args.start:
                st = driver.status()
                if not st.get("ready"):
                    log_action(args.log, {**plan, "authorization": args.authorize, "result": "refused: printer not ready",
                                          "printer_state": st.get("state")})
                    raise Refused(f"printer not ready to start (state={st.get('state')!r})")
            result = driver.upload(args.gcode, args.start) if args.cmd == "upload" else driver.cancel()
            log_action(args.log, {**plan, "authorization": args.authorize, "result": result})
            out = {"plan": plan, "result": result, "logged_to": str(args.log)}
    except Refused as exc:
        print(json.dumps({"refused": str(exc)}, indent=2))
        return 3
    except HostError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

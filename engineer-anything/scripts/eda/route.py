#!/usr/bin/env python3
"""Autoroute a KiCad board with Freerouting (Specctra DSN/SES) and add ground pours.

    python3 route.py board.kicad_pcb [--passes 40] [--gnd GND] [--freerouting freerouting]

Steps (each pcbnew step in its own process): export DSN -> Freerouting JAR headless -> import SES ->
widen router neck-downs to the board minimum -> GND pours on F.Cu/B.Cu + fill -> remove DRC-reported
dangling vias/stubs by UUID (text level) and refill. Freerouting is not run-to-run deterministic, so the
whole sequence is repeated from the unrouted board up to --attempts times and the result with the
fewest DRC unconnected items / violations is kept. Freerouting (one thread) is deterministic for a
given DSN, so attempt N>0 re-exports with a seeded permutation of component/net order; board UUIDs are
renumbered deterministically, so the same inputs give the same board. The JSON summary reports every attempt.
Routing completeness is NOT asserted here; `kicad-cli pcb drc --schematic-parity` is the authority.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pcbnew as pcb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcb_text  # noqa: E402


def add_zone(board, net_name, layer, margin_mm=0.4, clearance_mm=0.25, min_width_mm=0.25):
    net = board.FindNet(net_name)
    if net is None:
        raise SystemExit(f"net {net_name} not on board")
    bb = board.GetBoardEdgesBoundingBox()
    m = pcb.FromMM(margin_mm)
    zone = pcb.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net)
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in ((bb.GetLeft() - m, bb.GetTop() - m), (bb.GetRight() + m, bb.GetTop() - m),
                 (bb.GetRight() + m, bb.GetBottom() + m), (bb.GetLeft() - m, bb.GetBottom() + m)):
        outline.Append(int(x), int(y))
    zone.SetLocalClearance(pcb.FromMM(clearance_mm))
    zone.SetMinThickness(pcb.FromMM(min_width_mm))
    # Reflowed SMD pads connect solid (no starved 1-spoke reliefs on 0402/0603 passives); THT pads
    # keep thermal reliefs so headers/connectors stay hand-solderable.
    zone.SetPadConnection(pcb.ZONE_CONNECTION_THT_THERMAL)
    zone.SetThermalReliefGap(pcb.FromMM(0.3))
    zone.SetThermalReliefSpokeWidth(pcb.FromMM(0.3))
    zone.SetIslandRemovalMode(pcb.ISLAND_REMOVAL_MODE_ALWAYS)
    board.Add(zone)
    return zone


def stage_route(args):
    """Process 1: DSN export -> Freerouting -> SES import into a fresh copy of the board -> save."""
    board = pcb.LoadBoard(str(args.board))
    # The DSN exporter writes every rule area as a routing keepout; pour-only areas must not block
    # the router, so they are left out of the DSN (the saved board keeps them).
    for z in [z for z in board.Zones() if z.GetIsRuleArea() and not z.GetDoNotAllowTracks() and not z.GetDoNotAllowVias()]:
        board.Remove(z)
    dsn, ses = args.board.with_suffix(".dsn"), args.board.with_suffix(".ses")
    if not pcb.ExportSpecctraDSN(board, str(dsn)):
        raise SystemExit("DSN export failed")
    if args.attempt:
        # Retry = same design, different (seeded) item order: Freerouting is deterministic for a
        # given DSN, but its result depends on component/net order.
        dsn.write_text(pcb_text.permute_dsn(dsn.read_text(), args.attempt))
    t0 = time.time()
    # Freerouting 2.5 ignores the legacy -mt for its optimizer (logs optimizer.max_threads=<cores-1>),
    # and a multithreaded optimizer makes the routed board differ run to run. Use the settings paths.
    proc = subprocess.run([args.freerouting, "-de", str(dsn), "-do", str(ses),
                           f"--router.autorouter.max_passes={args.passes}",
                           f"--router.optimizer.max_threads={args.threads}"], capture_output=True, text=True)
    log = (proc.stdout + proc.stderr).splitlines()
    if proc.returncode != 0 or not ses.exists():
        raise SystemExit("freerouting failed:\n" + "\n".join(log[-30:]))
    fresh = pcb.LoadBoard(str(args.board))
    if not pcb.ImportSpecctraSES(fresh, str(ses)):
        raise SystemExit("SES import failed")
    pcb.SaveBoard(str(args.board), fresh)
    keep = [line.split(" INFO ")[-1].strip() for line in log
            if "Auto-routing stage completed" in line or "unrouted connection" in line]
    done = [line for line in log if "Auto-routing stage completed" in line]
    m = re.search(r"\((\d+) unrouted", done[-1]) if done else None
    return {"freerouting_seconds": round(time.time() - t0, 1), "freerouting_summary": keep[-4:],
            "freerouting_unrouted": int(m.group(1)) if m else None}


def stage_pour(args):
    """Fresh process: add GND pours on F.Cu/B.Cu (if absent), fill all zones, save. No track edits."""
    board = pcb.LoadBoard(str(args.board))
    have = {(z.GetLayer(), z.GetNetname()) for z in board.Zones() if not z.GetIsRuleArea()}
    for layer in (pcb.F_Cu, pcb.B_Cu):
        if (layer, args.gnd) not in have:
            add_zone(board, args.gnd, layer)
    pcb.ZONE_FILLER(board).Fill(board.Zones())
    pcb.SaveBoard(str(args.board), board)
    return {}


def pcb_text_min_width(board_path):
    """Board-setup minimum track width (mm) from the saved .kicad_pcb/.kicad_pro, or None."""
    pro = Path(board_path).with_suffix(".kicad_pro")
    if pro.exists():
        rules = json.loads(pro.read_text()).get("board", {}).get("design_settings", {}).get("rules", {})
        if "min_track_width" in rules:
            return float(rules["min_track_width"])
    return None


def drc_json(board_path, out_json):
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", str(out_json),
                    str(board_path)], capture_output=True, text=True)
    return json.loads(Path(out_json).read_text())


def run_stage(args, stage, attempt=0):
    common = [str(args.board), "--gnd", args.gnd, "--passes", str(args.passes),
              "--freerouting", args.freerouting, "--threads", str(args.threads), "--attempt", str(attempt)]
    proc = subprocess.run([sys.executable, __file__, *common, "--stage", stage], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"stage {stage} failed:\n{proc.stderr[-3000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def route_once(args, attempt):
    """route -> widen neck-downs -> pour -> DRC-driven debris removal. Returns stats incl. DRC score."""
    out = run_stage(args, "route", attempt)
    # Freerouting necks tracks down at some pads (seen: 0.12 mm against a 0.15 mm board minimum).
    # Restore the board minimum width at text level; the DRC below re-checks clearance.
    min_w = pcb_text_min_width(args.board)
    out["necked_tracks_widened"] = pcb_text.widen_tracks(args.board, min_w) if min_w else 0
    run_stage(args, "pour")
    # Router debris (vias touched on one layer, dead-end stubs) as judged by KiCad's own DRC, removed
    # by UUID at text level, then zones are refilled; repeat until DRC reports none.
    removed = 0
    tmp_json = args.board.with_suffix(".cleanup-drc.json")
    for _ in range(10):
        report = drc_json(args.board, tmp_json)
        debris = {i["uuid"] for v in report["violations"] if v["type"] in ("via_dangling", "track_dangling")
                  for i in v["items"] if "uuid" in i}
        if not debris:
            break
        removed += pcb_text.remove_by_uuid(args.board, debris)
        run_stage(args, "pour")
    report = drc_json(args.board, tmp_json)
    tmp_json.unlink(missing_ok=True)
    counts = pcb_text.count(args.board)
    out.update({"debris_removed": removed, "segments": counts["segment"], "vias": counts["via"],
                "unconnected": len(report.get("unconnected_items", [])),
                "drc_violations": len(report.get("violations", []))})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", type=Path)
    ap.add_argument("--passes", type=int, default=40)
    ap.add_argument("--gnd", default="GND")
    ap.add_argument("--freerouting", default=shutil.which("freerouting") or "freerouting")
    ap.add_argument("--threads", type=int, default=1,
                    help="Freerouting threads; >1 is faster but makes results run-to-run nondeterministic")
    ap.add_argument("--attempts", type=int, default=5, help="re-route from scratch until 0 unrouted, at most N times")
    ap.add_argument("--attempt", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--stage", choices=("all", "route", "pour"), default="all")
    args = ap.parse_args()
    if args.stage != "all":
        print(json.dumps({"route": stage_route, "pour": stage_pour}[args.stage](args)))
        return

    # The first DSN can leave connections unrouted for a given item order. Each attempt runs the whole
    # pipeline from a pristine copy and is scored by KiCad's DRC (unconnected items, then violations);
    # the best board is kept and the first clean one ends the search.
    pristine = args.board.with_suffix(".unrouted.kicad_pcb")
    best_path = args.board.with_suffix(".best.kicad_pcb")
    shutil.copyfile(args.board, pristine)
    best, history = None, []
    for attempt in range(args.attempts):
        shutil.copyfile(pristine, args.board)
        res = route_once(args, attempt)
        history.append({"unconnected": res["unconnected"], "drc_violations": res["drc_violations"]})
        if best is None or (res["unconnected"], res["drc_violations"]) < (best["unconnected"], best["drc_violations"]):
            best = res
            shutil.copyfile(args.board, best_path)
        if res["unconnected"] == 0 and res["drc_violations"] == 0:
            break
    shutil.move(best_path, args.board)
    pristine.unlink()
    pcb_text.canonicalize(args.board)
    out = {"board": str(args.board), **best, "attempts": history}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

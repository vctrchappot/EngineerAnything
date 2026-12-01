"""Phase-4B tests: text-level KiCad/Specctra helpers, design/layout contracts and firmware host tests.

All fixtures are synthetic with known ground truth; nothing here needs KiCad, Docker or Renode
(those paths are exercised by benchmark #15, `benchmarks/run.py --bench mcu-env-node`).
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts" / "eda"))
import pcb_text  # noqa: E402
import sexpr  # noqa: E402

NODE = SKILL_DIR / "benchmarks" / "mcu_node"


def U(tag):
    """Hex UUID derived from a readable tag (KiCad UUIDs are hex; the regexes rely on that)."""
    import uuid
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, tag))


def _fp(ref, uuid, x):
    return (f'\t(footprint "R:R_0603"\n\t\t(layer "F.Cu")\n\t\t(uuid "{U(uuid)}")\n\t\t(at {x} 5)\n'
            f'\t\t(property "Reference" "{ref}"\n\t\t\t(at 0 0 0)\n\t\t\t(uuid "{U(uuid + "-p")}")\n\t\t)\n\t)\n')


def _seg(uuid, x0, width=0.2):
    return (f'\t(segment\n\t\t(start {x0} 1)\n\t\t(end {x0 + 1} 1)\n\t\t(width {width})\n\t\t(layer "F.Cu")\n'
            f'\t\t(net 1)\n\t\t(uuid "{U(uuid)}")\n\t)\n')


def _board(fps, segs):
    return '(kicad_pcb\n\t(version 20241229)\n\t(generator "pcbnew")\n' + "".join(fps) + "".join(segs) + ")\n"


DSN = """(pcb x.dsn
  (parser
    (string_quote ")
    (space_in_quoted_tokens on)
  )
  (placement
    (component "R:R_0603"
      (place R1 1000 -1000 front 0 (PN "10k"))
    )
    (component "C:C_0603"
      (place C1 2000 -1000 front 0 (PN "100n"))
    )
    (component "U:QFN"
      (place U1 3000 -1000 front 0 (PN "MCU (x)"))
    )
  )
  (network
    (net GND (pins R1-2 C1-2 U1-1))
    (net "/SDA" (pins U1-2 R1-1))
    (net +3V3 (pins C1-1 U1-3))
    (class kicad_default "" GND "/SDA" +3V3 (circuit (use_via Via[0-1]_600:300_um)))
  )
)
"""


class PcbTextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_canonicalize_is_independent_of_random_uuids_and_save_order(self):
        a = _board([_fp("R2", "aaaa", 2), _fp("R1", "bbbb", 1)], [_seg("s-9", 5), _seg("s-1", 3)])
        b = _board([_fp("R1", "1111", 1), _fp("R2", "2222", 2)], [_seg("zz", 3), _seg("yy", 5)])
        pa, pb = self.tmp / "a.kicad_pcb", self.tmp / "b.kicad_pcb"
        pa.write_text(a)
        pb.write_text(b)
        pcb_text.canonicalize(pa)
        pcb_text.canonicalize(pb)
        self.assertEqual(pa.read_text(), pb.read_text())
        text = pa.read_text()
        self.assertLess(text.index('"Reference" "R1"'), text.index('"Reference" "R2"'))
        uuids = re.findall(r'\(uuid "([^"]+)"\)', text)
        self.assertEqual(len(uuids), 6)
        self.assertEqual(len(set(uuids)), 6)

    def test_remove_by_uuid_only_removes_named_tracks(self):
        p = self.tmp / "r.kicad_pcb"
        p.write_text(_board([_fp("R1", "f1", 1)], [_seg("keep", 1), _seg("drop", 2), _seg("drop2", 3)]))
        self.assertEqual(pcb_text.remove_by_uuid(p, {U("drop"), U("drop2"), U("f1")}), 2)  # footprints are not track kinds
        self.assertEqual(pcb_text.count(p), {"segment": 1, "via": 0, "arc": 0})
        self.assertIn(U("keep"), p.read_text())
        self.assertIn(U("f1"), p.read_text())

    def test_widen_tracks_raises_only_necked_segments(self):
        p = self.tmp / "w.kicad_pcb"
        p.write_text(_board([], [_seg("a", 1, 0.12), _seg("b", 2, 0.2), _seg("c", 3, 0.149)]))
        self.assertEqual(pcb_text.widen_tracks(p, 0.15), 2)
        widths = sorted(float(w) for w in re.findall(r"\(width ([0-9.]+)\)", p.read_text()))
        self.assertEqual(widths, [0.15, 0.15, 0.2])

    def test_permute_dsn_keeps_entries_and_is_seeded(self):
        def blocks(text, head):
            return sorted(re.findall(rf"\({head} .*?\n    \)" if head == "component" else rf"\(net [^\n]*\)\)", text, re.S))
        p1, p1b, p2 = (pcb_text.permute_dsn(DSN, s) for s in (1, 1, 2))
        self.assertEqual(p1, p1b)
        for out in (p1, p2):
            self.assertEqual(blocks(out, "component"), blocks(DSN, "component"))
            self.assertEqual(blocks(out, "net"), blocks(DSN, "net"))
            self.assertTrue(out.rstrip().endswith(")"))
            self.assertLess(out.index("(net "), out.index("(class "))  # classes stay after nets
            self.assertIn('(string_quote ")', out)
        orders = {tuple(re.findall(r"\(place (\w+)", t)) for t in (DSN, *(pcb_text.permute_dsn(DSN, s) for s in range(1, 8)))}
        self.assertGreater(len(orders), 1)


class SexprTest(unittest.TestCase):
    def test_round_trip_and_lookup(self):
        text = '(kicad_sch (version 20250114) (lib_symbols (symbol "Device:R" (pin passive line (number "1")))))'
        tree = sexpr.parse(text)
        self.assertEqual(sexpr.parse(sexpr.dump(tree)), tree)
        sym = sexpr.child(sexpr.child(tree, "lib_symbols"), "symbol")
        self.assertEqual(sexpr.unq(sym[1]), "Device:R")


class McuNodeContractTest(unittest.TestCase):
    """design.json and layout.json must agree before any tool runs."""

    @classmethod
    def setUpClass(cls):
        cls.design = json.loads((NODE / "design.json").read_text())
        cls.layout = json.loads((NODE / "layout.json").read_text())
        cls.refs = {c["ref"] for c in cls.design["components"]}

    def test_every_component_is_placed_once(self):
        self.assertEqual(set(self.layout["placements"]), self.refs)

    def test_layout_references_exist(self):
        env = {k for k in self.layout["height_envelopes_mm"] if not k.startswith("_") and k != "default"}
        ui = self.layout["user_interface"]
        named = set(self.layout["escapes"]) | set(self.layout["edge_parts"]) | env | set(ui["light_windows"]) \
            | set(ui["button_access"]) | set(ui["service_headers"]) | {ui["usb"]["ref"], ui["sensor_vent"]["ref"]}
        self.assertLessEqual(named, self.refs)

    def test_parts_inside_outline_and_sensor_on_island(self):
        w, h = self.layout["outline"]["w"], self.layout["outline"]["h"]
        for ref, p in self.layout["placements"].items():
            self.assertTrue(0 <= p["x"] <= w and 0 <= p["y"] <= h, ref)
        x0, y0, x1, y1 = next(k["rect"] for k in self.layout["keepouts"] if k["name"] == "sensor-thermal-island")
        island = {r for r, p in self.layout["placements"].items() if x0 <= p["x"] <= x1 and y0 <= p["y"] <= y1}
        self.assertEqual(island, {"U3", "C10"})  # only the sensor and its decoupling cap

    def test_no_invented_distributor_codes(self):
        for c in self.design["components"]:
            self.assertNotIn("LCSC", c.get("fields", {}), f"{c['ref']}: supplier codes come from a live quote")


@unittest.skipUnless(shutil.which("gcc"), "gcc not installed")
class FirmwareHostTest(unittest.TestCase):
    def test_app_library_host_suite(self):
        fw = NODE / "firmware"
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test_app"
            srcs = [str(p) for p in sorted((fw / "lib" / "app").glob("*.c"))]
            subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", f"-I{fw / 'lib' / 'app'}",
                            *srcs, str(fw / "test_host" / "test_app.c"), "-o", str(exe)], check=True)
            out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            res = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(res["failures"], 0, out.stdout)
            self.assertGreaterEqual(res["checks"], 24)


if __name__ == "__main__":
    unittest.main()

"""Generate a small editable schematic with embedded passive symbols."""
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid5

root = Path(sys.argv[1])
def uid(name):
    return uuid5(NAMESPACE_URL, "hardware-engineering/divider/" + name)

def prop(name, value, x, y, hidden=False):
    hide = "(hide yes)" if hidden else ""
    return f'(property "{name}" "{value}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) {hide}))'

def pin(number, x, y, angle):
    return (f'(pin passive line (at {x} {y} {angle}) (length 2.54)'
            f' (name "~" (effects (font (size 1 1))))'
            f' (number "{number}" (effects (font (size 1 1)))))')

def symbol(name, ref, fp, pins, right):
    properties = prop("Reference", ref, 0, 2) + prop("Value", name, 0, -2) + prop("Footprint", fp, 0, 0, True)
    rectangle = f'(rectangle (start -2.54 1.27) (end {right} -6.35) (stroke (width 0.254) (type default)) (fill (type none)))'
    return (f'(symbol "Benchmark:{name}" (pin_names (offset 0) (hide yes))'
            f' (in_bom yes) (on_board yes) {properties}'
            f' (symbol "{name}_0_1" {rectangle})'
            f' (symbol "{name}_1_1" {" ".join(pin(*item) for item in pins)}))')

header = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
resistor = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"
library = symbol("Header", "J", header, [(1, -5.08, 0, 0), (2, -5.08, -2.54, 0), (3, -5.08, -5.08, 0)], 2.54)
library += symbol("Resistor", "R", resistor, [(1, -5.08, 0, 0), (2, 5.08, 0, 180)], 2.54)

def instance(name, reference, value, x, y, fp):
    fields = prop("Reference", reference, x, y - 4) + prop("Value", value, x, y - 2) + prop("Footprint", fp, x, y, True)
    return (f'(symbol (lib_id "Benchmark:{name}") (at {x} {y} 0) (unit 1)'
            f' (in_bom yes) (on_board yes) (dnp no) (uuid "{uid(reference)}") {fields}'
            f' (instances (project "divider" (path "/{uid("root")}" (reference "{reference}") (unit 1)))))')

def connection(key, name, x, y, end):
    return (f'(wire (pts (xy {x} {y}) (xy {end} {y})) (stroke (width 0) (type default)) (uuid "{uid(key)}"))'
            f'(label "{name}" (at {end} {y} 0) (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid(key+"label")}"))')

sheet = f'(kicad_sch (version 20250114) (generator "hardware-engineering") (uuid "{uid("root")}") (paper "A4") (lib_symbols {library})\n'
sheet += instance("Header", "J1", "1x03", 50.8, 50.8, header)
sheet += instance("Resistor", "R1", "10k", 101.6, 50.8, resistor)
sheet += instance("Resistor", "R2", "10k", 101.6, 76.2, resistor)
for key, name, x, y, end in [
    ("j1", "VIN", 45.72, 50.8, 33.02), ("j2", "VOUT", 45.72, 53.34, 33.02),
    ("j3", "GND", 45.72, 55.88, 33.02), ("r11", "VIN", 96.52, 50.8, 83.82),
    ("r12", "VOUT", 106.68, 50.8, 119.38), ("r21", "VOUT", 96.52, 76.2, 83.82),
    ("r22", "GND", 106.68, 76.2, 119.38),
]:
    sheet += "\n" + connection(key, name, x, y, end)
(root / "divider.kicad_sch").write_text(sheet + ")\n")

(root / "benchmark.kicad_sym").write_text(
    '(kicad_symbol_lib (version 20231120) (generator "hardware-engineering")' +
    library.replace('"Benchmark:', '"') + ')\n'
)
(root / "sym-lib-table").write_text(
    '(sym_lib_table (version 7) (lib (name "Benchmark") (type "KiCad")'
    ' (uri "${KIPRJMOD}/benchmark.kicad_sym") (options "") (descr "Benchmark passives")))\n'
)

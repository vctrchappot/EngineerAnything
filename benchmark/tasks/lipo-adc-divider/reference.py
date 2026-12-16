"""Reference (and broken) solution to validate the grader. usage: reference.py OUTDIR [--broken]"""
import json
import sys
from pathlib import Path

out = Path(sys.argv[1]) / "out"
out.mkdir(parents=True, exist_ok=True)
broken = "--broken" in sys.argv
rt, rb, c = (100e3, 220e3, 0) if broken else (470e3, 750e3, 100e-9)
v = 4.25 * rb / (rt + rb)
vwc = 4.25 * rb * 1.01 / (rt * 0.99 + rb * 1.01)
(out / "result.json").write_text(json.dumps({
    "r_top_ohm": rt, "r_bottom_ohm": rb, "c_adc_farad": c, "adc_voltage_at_4v25": round(v, 4),
    "divider_current_ua_at_4v25": round(4.25 / (rt + rb) * 1e6, 3), "worst_case_error_mv": round((vwc - v) * 1000, 2),
}))
(out / "circuit.cir").write_text(f"* LiPo sense\nVBAT bat 0 4.25\nR1 bat adc {rt:g}\nR2 adc 0 {rb:g}\nC1 adc 0 {c or 1e-15:g}\n.op\n.end\n")
(out / "README.md").write_text("Hochohmiger Teiler, 100 nF als Ladungsreservoir fuer den SAR-ADC.\n")

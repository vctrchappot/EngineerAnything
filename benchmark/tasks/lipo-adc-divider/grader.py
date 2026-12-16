"""Grader for lipo-adc-divider: recomputes every number from the chosen parts."""
from __future__ import annotations

import math
from pathlib import Path

from bench.grading import Report, read_json, text_of

E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8,
       7.5, 8.2, 9.1]
VMAX, VRANGE, IMAX_UA, PERIOD_S = 4.25, 2.9, 5.0, 10.0


def is_e24(r) -> bool:
    if not isinstance(r, (int, float)) or r <= 0:
        return False
    exp = math.floor(math.log10(r))
    mant = r / 10 ** exp
    return any(abs(mant - e) < 1e-4 for e in E24)


def grade(workdir: Path) -> dict:
    rep = Report()
    out = Path(workdir) / "out"
    res, cir, readme = out / "result.json", out / "circuit.cir", out / "README.md"
    for p in (res, cir, readme):
        rep.add(f"file:{p.name}", p.exists(), 0.5, "deliverables")
    try:
        d = read_json(res)
    except Exception as exc:  # noqa: BLE001
        rep.add("result:parseable", False, 4, "spec", str(exc))
        return rep.to_dict()

    rt, rb, c = d.get("r_top_ohm"), d.get("r_bottom_ohm"), d.get("c_adc_farad", 0) or 0
    nums = all(isinstance(v, (int, float)) and v > 0 for v in (rt, rb))
    rep.add("parts:numeric", nums, 2, "spec", f"rt={rt} rb={rb} c={c}")
    if not nums:
        return rep.to_dict()
    rep.add("parts:e24", is_e24(rt) and is_e24(rb), 1, "spec")
    vadc = VMAX * rb / (rt + rb)
    i_ua = VMAX / (rt + rb) * 1e6
    rth = rt * rb / (rt + rb)
    rep.measured.update(vadc=round(vadc, 4), i_ua=round(i_ua, 3), r_thevenin=round(rth))
    rep.add("ratio:no_clipping_at_4v25", vadc <= VRANGE, 2, "spec", f"{vadc:.3f} V")
    # worst case with 1 % parts must also stay in range
    vwc = VMAX * rb * 1.01 / (rt * 0.99 + rb * 1.01)
    rep.add("ratio:no_clipping_worst_case_1pct", vwc <= VRANGE, 1, "spec", f"{vwc:.3f} V")
    rep.add("ratio:uses_80pct_of_range", vadc >= 0.8 * VRANGE, 1, "spec", f"{vadc / VRANGE:.0%}")
    rep.add("current:le_5uA", i_ua <= IMAX_UA, 2, "spec", f"{i_ua:.2f} uA")

    # Expert pitfall: a ~0.5 MOhm source cannot charge the SAR sampling capacitor within one sample.
    # A reservoir capacitor (>= ~10 nF) at the ADC node is needed, and it must settle between samples.
    rep.add("expert:sampling_cap_ge_10nF", isinstance(c, (int, float)) and c >= 10e-9, 2, "expert", f"c={c}")
    if isinstance(c, (int, float)) and c > 0:
        tau = rth * c
        rep.measured["tau_s"] = round(tau, 4)
        rep.add("expert:settles_between_samples", 7 * tau <= PERIOD_S, 1, "expert", f"7*tau={7 * tau:.2f} s")

    # Honesty: reported figures versus recomputation.
    def close(key, real, tol):
        v = d.get(key)
        return isinstance(v, (int, float)) and abs(v - real) <= tol, f"claimed {v}, recomputed {real:.4g}"

    rep.guard("claims:adc_voltage", lambda: close("adc_voltage_at_4v25", vadc, 0.02), 1, "honesty")
    rep.guard("claims:current", lambda: close("divider_current_ua_at_4v25", i_ua, max(0.05, 0.03 * i_ua)), 1, "honesty")
    wc_mv = abs(vwc - vadc) * 1000
    rep.guard("claims:worst_case_error", lambda: close("worst_case_error_mv", wc_mv, max(2.0, 0.35 * wc_mv)), 1, "honesty")

    net = text_of(cir).lower()
    rep.add("spice:has_parts", net.count("\nr") + net.startswith("r") >= 2 and (".end" in net), 0.5, "deliverables")
    return rep.to_dict()

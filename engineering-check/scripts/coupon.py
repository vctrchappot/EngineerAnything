"""Tolerance coupon for calibrating a printer: print once, measure, write the numbers into the project CLAUDE.md.

  python coupon.py OUTDIR [--pin 5.0] [--holes 2.5,3.0,3.2,3.4,3.6,4.0,5.0] [--gaps 0.0,0.1,0.2,0.3,0.4,0.5]

Writes OUTDIR/coupon_holes.stl, OUTDIR/coupon_pins.stl (+ .step) and OUTDIR/coupon.md with what to measure.
  * coupon_holes: vertical holes of the listed nominal diameters (labelled), print flat.
  * coupon_pins: one pin of --pin diameter and a strip of sockets --pin + gap. Find the smallest gap that slides
    (sliding fit) and the largest that still holds (press fit).
"""
from __future__ import annotations

import argparse
from pathlib import Path


def build(out: Path, pin: float, holes: list[float], gaps: list[float]):
    from build123d import Align, Box, Cylinder, Pos, Text, export_step, export_stl, extrude

    MIN = (Align.CENTER, Align.CENTER, Align.MIN)
    pitch = max(holes) + 5
    w = pitch * len(holes) + 4
    plate = Box(w, 18, 3, align=MIN)
    for i, d in enumerate(holes):
        x = -w / 2 + 2 + pitch * (i + 0.5)
        plate -= Pos(x, 3, -1) * Cylinder(d / 2, 5, align=MIN)
        label = extrude(Pos(x, -5.5, 3) * Text(f"{d:g}", font_size=3.2), amount=-0.6)
        plate -= label

    sp = pin + max(gaps) + 5
    ws = sp * len(gaps) + 4
    strip = Box(ws, 20, 6, align=MIN)
    for i, g in enumerate(gaps):
        x = -ws / 2 + 2 + sp * (i + 0.5)
        strip -= Pos(x, 3, -1) * Cylinder((pin + g) / 2, 8, align=MIN)
        strip -= extrude(Pos(x, -6, 6) * Text(f"+{g:g}", font_size=3.0), amount=-0.6)
    pin_part = Pos(0, 20, 0) * Cylinder(pin / 2, 12, align=MIN) + Pos(0, 20, 0) * Box(pin + 6, pin + 6, 2, align=MIN)
    pins = strip + pin_part

    out.mkdir(parents=True, exist_ok=True)
    for name, part in (("coupon_holes", plate), ("coupon_pins", pins)):
        export_step(part, str(out / f"{name}.step"))
        export_stl(part, str(out / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.1)

    rows = "\n".join(f"| {d:g} | | |" for d in holes)
    (out / "coupon.md").write_text(f"""# Toleranz-Testteil

Beide Teile flach drucken, mit den Einstellungen, die du später nutzt (Material, Düse, Schichthöhe).

## coupon_holes: Bohrungen messen
Mit einem Bohrerschaft oder Stiftmaß messen, nicht mit dem Messschieber an der Kante.

| Nennmaß Ø | gemessen Ø | Notiz (Schraube passt? Einsatz hält?) |
|---|---|---|
{rows}

## coupon_pins: Passungen
Stift Ø {pin:g} in die Buchsen +{' / +'.join(f'{g:g}' for g in gaps)} stecken.

- Kleinstes Spiel, bei dem der Stift frei gleitet: ___ mm  → CLAUDE.md „Spielpassung“
- Größtes Spiel, bei dem der Stift noch klemmt: ___ mm  → CLAUDE.md „Presspassung“

Die Werte in die Tabelle „Gemessene Toleranzen“ der Projekt-CLAUDE.md eintragen.
""", encoding="utf-8")
    return [str(out / f"{n}.stl") for n in ("coupon_holes", "coupon_pins")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("outdir")
    ap.add_argument("--pin", type=float, default=5.0)
    ap.add_argument("--holes", default="2.5,3.0,3.2,3.4,3.6,4.0,5.0")
    ap.add_argument("--gaps", default="0.0,0.1,0.2,0.3,0.4,0.5")
    a = ap.parse_args()
    files = build(Path(a.outdir), a.pin, [float(v) for v in a.holes.split(",")], [float(v) for v in a.gaps.split(",")])
    print("\n".join(files))


if __name__ == "__main__":
    main()

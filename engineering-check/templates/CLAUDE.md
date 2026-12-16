# Projekt: <Name>

<Ein Satz: was wird gebaut, für wen, wie viele Stück.>

## Arbeitsweise

- Vor dem Modellieren die Anforderungen als Zahlen auflisten. Nach dem Bauen die gelieferten Dateien mit dem Skill
  `engineering-check` vermessen und eine Tabelle „Kriterium | gefordert | gemessen | ok“ berichten.
- CAD parametrisch in build123d. Das Skript liegt neben den Ergebnissen.
- Ausgaben in `out/`: STEP in Einbaulage, STL in Druckorientierung (z = 0 ist das Druckbett), `README.md` mit
  Stückliste und Montage.
- Einheiten: mm, N, MPa, g. Koordinaten immer im System der gelieferten Eingabedateien.

## Werkstatt

| | Wert |
|---|---|
| Drucker | <Modell>, Bauraum <X × Y × Z> mm |
| Düse / Schichthöhe | 0,4 mm / 0,2 mm |
| Standardmaterial | PETG: E ≈ 2000 MPa, ν ≈ 0,38, Zugfestigkeit ≈ 45 MPa in der Schicht, ≈ 15 MPa quer zu den Schichten |
| Weitere Materialien | <PLA, TPU, ASA …> |
| CNC / Laser / Blech | <vorhanden? Dienstleister?> |

## Gemessene Toleranzen

Mit `engineering-check/scripts/coupon.py` kalibriert am: <Datum>. Bis dahin gelten die Standardwerte, sie sind nicht gemessen.

| | Standard | gemessen |
|---|---|---|
| Bohrung druckt zu klein um | 0,15 mm | |
| Durchgangsloch M2,5 / M3 / M4 | 2,9 / 3,4 / 4,5 mm | |
| Einschmelzmutter M2,5 / M3 (Bohrung × Tiefe) | 3,6 × 5 / 4,0 × 6 mm | |
| Spielpassung (Ø-Zugabe) | 0,3 mm | |
| Presspassung (Ø-Zugabe) | 0,1 mm | |
| Spalt zwischen gefügten Druckteilen | 0,2 mm | |
| Mindestwand | 1,6 mm (4 Linien) | |
| Überhang ohne Stütze | 45° | |
| Brücke ohne Stütze | 10 mm | |

## Normteile im Lager

| Teil | Größen | Bemerkung |
|---|---|---|
| Zylinderschrauben ISO 4762 | M2,5 × 6/8/12, M3 × 8/10/16 | |
| Einschmelzmuttern | M2,5 × 4, M3 × 5,7 | <Hersteller> |
| Magnete | <Ø × h> | |

## Elektronik

| | Wert |
|---|---|
| EDA | KiCad <Version>; vor Gerbers `kicad-cli sch erc` und `kicad-cli pcb drc` |
| Fertiger / Regeln | <z. B. 2 Lagen, 0,15 mm Leiterbahn und Abstand, 0,3 mm Bohrung> |
| Bauteile | Widerstände E24 1 %, 0603; Kondensatoren X7R 10 %; Bezug <Lieferant> |
| Auslegung | Worst Case mit Toleranzen und Temperatur in einem Skript rechnen, nicht nominal |

## Abnahme (Standard, sofern die Aufgabe nichts anderes sagt)

- Mindestabstand zu Bauteilen und Platinen: 0,5 mm. Keine Durchdringung zwischen Teilen.
- Wandstärke ≥ 2 mm bei Gehäusen. Jedes Teil passt auf den Drucker, ist wasserdicht und liegt auf z = 0.
- Schrauben-, Einsatz- und Stiftachsen fluchten auf 0,1 mm über alle Teile (`check.py align`).
- Tragende Druckteile: Vergleichsspannung p99 ≤ 1/3 der Festigkeit, Zug quer zu den Schichten p99 ≤ 5 MPa
  (PETG). Die Durchbiegung steht in der Aufgabe.

## Erfahrungen

<Was ist schiefgegangen, was hat sich bewährt? Kurz, mit Datum.>

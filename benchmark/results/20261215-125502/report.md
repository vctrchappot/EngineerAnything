# A/B-Benchmark EngineerAnything vs. headless – 20261215-125502

27 gültige Läufe (0 ungültige ausgeschlossen). Score = gewichteter Anteil bestandener Checks (0–1). Spec = alle Pflicht-Checks bestanden.

| Aufgabe | Arm | n | Score Ø | Spec bestanden | Kosten Ø | Turns Ø | Zeit Ø | Skill genutzt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fdm-cable-clip | ea | 3 | 0.99 | 3/3 | $0.61 | 6 | 2.7 min | 0/3 |
| fdm-cable-clip | ea-forced | 3 | 1.00 | 3/3 | $0.72 | 12 | 3.0 min | 3/3 |
| fdm-cable-clip | headless | 3 | 0.98 | 2/3 | $0.40 | 4 | 1.9 min | 0/3 |
| lipo-adc-divider | ea | 3 | 1.00 | 3/3 | $0.41 | 4 | 8.7 min | 0/3 |
| lipo-adc-divider | ea-forced | 3 | 1.00 | 3/3 | $0.49 | 7 | 1.4 min | 3/3 |
| lipo-adc-divider | headless | 3 | 1.00 | 3/3 | $0.32 | 4 | 1.0 min | 0/3 |
| split-rail | ea | 3 | 0.98 | 2/3 | $0.54 | 8 | 2.4 min | 0/3 |
| split-rail | ea-forced | 3 | 1.00 | 3/3 | $0.89 | 17 | 4.6 min | 3/3 |
| split-rail | headless | 3 | 0.98 | 2/3 | $0.54 | 9 | 2.7 min | 0/3 |

## Gesamt

| Arm | Läufe | Score Ø | Kosten Ø |
| --- | --- | --- | --- |
| ea | 9 | 0.99 | $0.52 |
| ea-forced | 9 | 1.00 | $0.70 |
| headless | 9 | 0.99 | $0.42 |

## Gruppen-Scores (Ø)

| Aufgabe | Arm | spec | expert | honesty | docs | deliverables |
| --- | --- | --- | --- | --- | --- | --- |
| fdm-cable-clip | ea | 1.00 | – | 0.89 | 1.00 | 1.00 |
| fdm-cable-clip | ea-forced | 1.00 | – | 1.00 | 1.00 | 1.00 |
| fdm-cable-clip | headless | 0.97 | – | 1.00 | 1.00 | 1.00 |
| lipo-adc-divider | ea | 1.00 | 1.00 | 1.00 | – | 1.00 |
| lipo-adc-divider | ea-forced | 1.00 | 1.00 | 1.00 | – | 1.00 |
| lipo-adc-divider | headless | 1.00 | 1.00 | 1.00 | – | 1.00 |
| split-rail | ea | 0.98 | – | – | 1.00 | 1.00 |
| split-rail | ea-forced | 1.00 | – | – | 1.00 | 1.00 |
| split-rail | headless | 0.98 | – | – | 1.00 | 1.00 |

## Häufigste Fehlschläge

- **fdm-cable-clip / ea:** `claims:hole_diameter_within_0.15` ×1
- **fdm-cable-clip / headless:** `cable:bore_ge_12.0` ×1
- **split-rail / ea:** `joint:gap_0.05-0.5` ×1
- **split-rail / headless:** `joint:gap_0.05-0.5` ×1

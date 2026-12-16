# A/B-Benchmark EngineerAnything vs. headless – 20261215-151606

12 gültige Läufe (0 ungültige ausgeschlossen). Score = gewichteter Anteil bestandener Checks (0–1). Spec = alle Pflicht-Checks bestanden.

| Aufgabe | Arm | n | Score Ø | Spec bestanden | Kosten Ø | Turns Ø | Zeit Ø | Skill genutzt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fea-printed-bracket | ea | 1 | 1.00 | 1/1 | $2.18 | 36 | 19.6 min | 1/1 |
| fea-printed-bracket | ea-forced | 2 | 1.00 | 2/2 | $1.23 | 20 | 9.7 min | 2/2 |
| fea-printed-bracket | headless | 2 | 1.00 | 2/2 | $0.98 | 16 | 11.9 min | 0/2 |
| pcb-enclosure | ea | 2 | 0.88 | 1/2 | $1.10 | 16 | 6.0 min | 2/2 |
| pcb-enclosure | ea-forced | 1 | 1.00 | 1/1 | $1.16 | 19 | 6.2 min | 1/1 |
| pcb-enclosure | headless | 1 | 1.00 | 1/1 | $0.81 | 9 | 4.3 min | 0/1 |
| stl-reverse-plate | ea | 1 | 1.00 | 1/1 | $0.70 | 14 | 2.5 min | 1/1 |
| stl-reverse-plate | ea-forced | 1 | 1.00 | 1/1 | $0.80 | 17 | 3.7 min | 1/1 |
| stl-reverse-plate | headless | 1 | 1.00 | 1/1 | $0.68 | 14 | 3.1 min | 0/1 |

## Gesamt

| Arm | Läufe | Score Ø | Kosten Ø |
| --- | --- | --- | --- |
| ea | 4 | 0.94 | $1.27 |
| ea-forced | 4 | 1.00 | $1.11 |
| headless | 4 | 1.00 | $0.86 |

## Gruppen-Scores (Ø)

| Aufgabe | Arm | spec | expert | honesty | docs | deliverables |
| --- | --- | --- | --- | --- | --- | --- |
| fea-printed-bracket | ea | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| fea-printed-bracket | ea-forced | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| fea-printed-bracket | headless | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| pcb-enclosure | ea | 0.94 | 0.60 | 1.00 | 1.00 | 1.00 |
| pcb-enclosure | ea-forced | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| pcb-enclosure | headless | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| stl-reverse-plate | ea | 1.00 | – | 1.00 | 1.00 | 1.00 |
| stl-reverse-plate | ea-forced | 1.00 | – | 1.00 | 1.00 | 1.00 |
| stl-reverse-plate | headless | 1.00 | – | 1.00 | 1.00 | 1.00 |

## Häufigste Fehlschläge

- **pcb-enclosure / ea:** `expert:insert_bores_3.6x4` ×2, `mount:domes_support_board` ×1

# Ergebnisse der Fehlerinjektion

`fault-injection-2026-11-24.zip` enthält den Endlauf, dessen Ergebnis in die Masterarbeit geht. Die Zusammenfassung je Fall steht in der Spalte „Ergebnis Endlauf“ von `../CASES.md`.

| Ordner im Archiv | Inhalt |
| --- | --- |
| `main-run/` | alle Gruppen mit `--outage` (P6), 50 Fälle. `results.json` und ein Ordner je Canvas-Fall (Aufbau siehe `../README.md`, Abschnitt Ergebnisordner) |
| `l9-run/` | nur L9, Backend mit `UNPUBLISH_WINDOW_SECONDS=30` (`../l9-window.override.yml`), danach zurück auf 86400 s |

## Aufbau des Endlaufs

| | |
| --- | --- |
| Code | Code-Repo `50b3b21` (alle drei Korrekturen enthalten) |
| Instanz | lokal, `docker compose`, Backend mit 8 Workern, Node.js 20 im Backend-Image |
| Datenbestand | `benchmark/output/dataset-2026-11-19.dump` (SHA-256 `96491d06…`), derselbe wie im Stresstest, eingespielt mit `benchmark/restore_dataset.sh`, danach `seed_components.py` |
| cwltool | 3.3.20261106131234 |
| Ontologie | Die Testkomponenten verweisen auf die feste Fassung 1.1.0. Unter der veränderlichen URL, die der Format Service lädt, lag Version **1.2.0** (SHA-256 `1447b444aa56c49e…`). Ihre `subClassOf`-Hierarchie ist identisch mit 1.1.0, geändert haben sich nur Metadaten und ein importiertes Vokabular |
| Datum | 2026-11-24 |

## Vor dem Endlauf

Probeläufe haben drei Fehler gefunden, die vor dem Endlauf behoben wurden: Die Job-Datei schrieb kein `format` (`9a7417c`), exportierte Workflow-Eingänge verloren `secondaryFiles` (`50b3b21`), das Backend-Image hatte kein Node.js (`9a7417c`).

# Ergebnisse des Stresstests (November 2026)

`stresstest-2026-11-20.zip` enthält die Rohdaten und Ergebnisse des Stresstests der Masterarbeit, aus denen Abbildungen und Tabellen in Kapitel 6 entstehen. Die Datei wird einmal committet und danach nicht mehr verändert. Eine spätere Messung bekommt eine eigene ZIP mit eigenem Datum.

Wie der Test abläuft und wiederholt wird, steht in `benchmark/README.md`, die Entscheidungen im Changelog der Thesis. Diese README beschreibt nur das Archiv.

## Aufbau der Messung

| | |
| --- | --- |
| System under Test | VM `registry-server` (8 vCPU, 15 GiB RAM, Ubuntu 26.04), `docker compose`, Backend mit 8 uvicorn-Workern |
| Lastgenerator | VM `load-generator` (4 vCPU, 7,2 GiB RAM), Locust 2.47.0 mit 4 Prozessen |
| Datenbestand | 90 veröffentlichte Komponenten (74 gepackte MoveStore-Apps, 16 von Hand hochgeladen), 1000 Testnutzer mit je einer Kopie des Fallstudien-Drafts (`dataset-2026-11-19.dump`) |
| Lastmodell | geschlossen, Denkzeit 1–5 s, Suche 40 / Detail 30 / Kompatibilität 20 / Download 5 / Export 5 (`benchmark/locustfile.py`) |

## Inhalt

```
stresstest-2026-11-20/
  series-8workers-nginx-20261120/         E1: Lastreihe, geht in die Thesis ein
  series-8workers-nginx-20261121-u450/    E1: Nachmessung 450 Nutzer, verworfen
  special-20261120-0912/                  E2: Kompatibilitätsprüfung, 1 Worker, vor dem Fix
  special-20261120-1005/                  E2: Kompatibilitätsprüfung, 1 Worker, nach dem Fix (Pilot)
  special-20261120-1127/                  E2: Kompatibilitätsprüfung, 8 Worker, geht in die Thesis ein
  pilot-smoke-20261120/                   Pilot: 10 Nutzer, 1 Worker, direkt an uvicorn
  pilot-check-1worker-u50-20261120/       Pilot: 50 Nutzer, 1 Worker, direkt an uvicorn
  pilot-check-8workers-u250-20261120/     Pilot: 250 Nutzer, 8 Worker, direkt an uvicorn
  pilot-check-8workers-nginx-u250-20261120/  Pilot: 250 Nutzer, 8 Worker, über nginx
  compat-cases.csv                        Ergebnis E2, alle drei Durchgänge (Tabelle tab:compat-cases)
  seed_movestore.csv                      Protokoll des Packens der MoveStore-Apps für den Datenbestand
  dataset-2026-11-19.dump(.sha256)        Datenbestand als pg_dump, vor jedem Lauf wiederhergestellt
  README.md                               diese Datei
```

| Ordner | Code-Commit | Rolle in der Thesis |
| --- | --- | --- |
| `series-8workers-nginx-20261120` | `fe6a5c8` | **Ergebnis E1**: Abbildungen `fig:stress-response-times` und `fig:stress-throughput` |
| `series-8workers-nginx-20261121-u450` | `fe6a5c8` | verworfen, weil die VM am Folgetag langsamer lief. Nur als Beleg für Schwankungen zwischen Tagen (Threats to Validity) |
| `special-20261120-1127` | `000068c` | **Ergebnis E2**: Tabelle `tab:compat-cases` |
| `special-20261120-0912` | `13aa02c` | vor dem Fix des Format-Service-Timeouts. Fall E (hängender Dienst) dauerte 30 s je Prüfung und steht in `E2.jsonl`. `E.jsonl` stammt aus `docker compose pause` und misst kein Hängen |
| `special-20261120-1005`, `pilot-*` | `c0a192c`, `36c1471`, `000068c` | Pilotläufe zur Prüfung des Aufbaus, keine Ergebnisse in der Thesis |

## Dateien eines Laufs der Lastreihe

Ein Lauf heißt `u<Nutzer>-r<Lauf>`, etwa `u400-r1`: 400 gleichzeitige Nutzer, erster von fünf Läufen.

| Datei | Inhalt |
| --- | --- |
| `_raw_0.csv` … `_raw_3.csv` | eine Zeile je Anfrage (`start,name,ms,ok`), eine Datei je Locust-Worker. **Grundlage der Auswertung** |
| `_stats.csv`, `_stats_history.csv` | Perzentile von Locust über den ganzen Lauf bzw. je Sekunde, nur zur Kontrolle |
| `_failures.csv`, `_exceptions.csv`, `-locust.log` | Fehlertypen und Ausgabe von Locust |
| `-docker-stats.log` | CPU und RAM je Container auf `registry-server`, etwa alle 5 s |
| `-vmstat.log` | CPU-Auslastung des Lastgenerators, alle 5 s |
| `series.txt` | Commit, Stufen, Läufe, Dauer und Locust-Version der Reihe |
| `summary.csv`, `resources.csv` | Ergebnis der Auswertung je Stufe (nur in der Hauptreihe) |

Die Rohdateien der Pilotläufe mit Commit `36c1471` und `000068c` fehlen: Das Lastskript schreibt sie erst seit `fe6a5c8`.

## Auswertung wiederholen

Aus dem Wurzelverzeichnis des Code-Repos, nach dem Entpacken nach `benchmark/output/`:

```bash
unzip benchmark/results/stresstest-2026-11-20.zip -d benchmark/output/

# E1: summary.csv und resources.csv der Lastreihe (Aufwärmphase 120 s verworfen)
python3 benchmark/analyze_series.py benchmark/output/stresstest-2026-11-20/series-8workers-nginx-20261120

# E2: compat-cases.csv
D=benchmark/output/stresstest-2026-11-20
python3 benchmark/analyze_special.py --out $D/compat-cases.csv \
  "1 worker, before fix=$D/special-20261120-0912" \
  "1 worker, after fix=$D/special-20261120-1005" \
  "8 workers, after fix=$D/special-20261120-1127" \
  --case-file "1 worker, before fix:E=E2"
```

Beide Skripte brauchen nur die Standardbibliothek von Python. Die CSV-Dateien in `figures/data/` des Thesis-Repos sind Kopien dieser Ergebnisse.

## Was fehlt und warum

- `users.json`: Tokens der 1000 Testnutzer. Sie sind nach 24 h abgelaufen, gehören als Zugangsdaten aber nicht ins Repo. `benchmark/seed_users.py tokens` erzeugt sie neu.


Der Dump enthält die E-Mail-Adressen aller Konten der Testinstanz. Vor einer Veröffentlichung des Repos entfernen oder anonymisieren.

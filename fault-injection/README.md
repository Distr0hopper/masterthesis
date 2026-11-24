# Fehlerinjektion

Dieser Ordner enthält alles, um die Fehlerinjektion der Masterarbeit zu wiederholen. Sie spielt absichtlich fehlerhafte Workflows über die API ein und hält fest, **wann** das Repository den Fehler abfängt (connect, sync, export, publish …) und **wie** (*block*, *mark*, *warn*). Zum Vergleich prüft sie denselben Workflow mit `cwltool`: Fällt der Fehler bei `--validate` auf, erst beim Ausführen oder gar nicht?

Die Fälle und die vorab festgelegten Erwartungen stehen in `CASES.md`. Grundlage ist der Fehlerkatalog der Thesis (`tab:error-catalog`, Section 4.8), ergänzt um Fälle außerhalb des Katalogs.

## Aufbau

```
inject.py              Einstieg: führt die Fälle aus, schreibt results/<Lauf>/
lib/api.py             Repository: Konto, Testkomponenten, Canvas, connect/validate/export/sync, Import
lib/cwl.py             cwltool: Referenz-Workflow bauen, prüfen, ausführen
cases/<gruppe>.py      die Fälle einer Gruppe aus CASES.md (port, canvas, graph, ingestion, lifecycle, outside)
components/*.cwl       Testkomponenten
seed_components.py     lädt die Testkomponenten hoch
ipv4/sitecustomize.py  lässt cwltool nur IPv4 nutzen (siehe Hinweise)
l9-window.override.yml kurzes Zeitfenster zum Zurückziehen, nur für L9
```

Alle Gruppen laufen über einen Einstieg, damit ein Lauf ein Datenbestand und eine `results.json` ist. Die Reihenfolge steht in `GROUPS` in `inject.py`. Sie ist nicht beliebig, weil spätere Gruppen Komponenten veröffentlichen und deprecaten. Nur Standardbibliothek. Der Login läuft über Mailhog wie in `benchmark/seed_users.py`.

## Die Skripte

| Skript | Zweck |
| --- | --- |
| `seed_components.py` | lädt die Testkomponenten als Tools des Kontos `fault-injection@example.org` hoch (Domain `earth_observation`, als Draft) und gibt aus, welche Ports und Formate das Repository gelesen hat. `--only <name>` lädt eine einzelne, `--publish` veröffentlicht sie |
| `inject.py` | führt die Fälle aus, als Konto A (`fault-injection@example.org`). Fälle, die etwas Fremdes brauchen (z. B. C3c, Draft eines anderen Nutzers), melden zusätzlich Konto B (`fault-injection-b@example.org`) an. Beide Konten entstehen beim ersten Login. `--group <gruppe>` und `--case <id>` wählen aus (beides mehrfach möglich), ohne Angabe läuft alles. `--outage` nimmt P6 dazu und stoppt dafür kurz den lokalen Format Service. `--window <s>` nimmt L9 dazu und muss dem `UNPUBLISH_WINDOW_SECONDS` der Instanz entsprechen (siehe Hinweise) |

Je Canvas-Fall macht `inject.py`, alles über die API:

| Schritt | Aufruf | hält fest |
| --- | --- | --- |
| Draft anlegen | `POST /workflow-drafts` | Canvas im JSON-Format des Builders (lässt sich dort öffnen) |
| connect | `POST /compatibility` | *compatible* / *incompatible* / *unverified* und Grund, wie beim Ziehen einer Kante |
| validate | `GET /workflow-drafts/{id}/validation` | Probleme, blockierend oder Warnung |
| export | `GET /workflow-drafts/{id}/export` | 200 mit Archiv oder 400 mit Meldung |
| sync | `POST /workflow-drafts/{id}/sync` | 201 oder 400 mit Meldung |
| cwltool | `lib/cwl.py` | derselbe Workflow in reinem CWL (`reference/`) und, wenn exportiert, das Archiv (`exported/`): `--validate`, dann Ausführung |

Die beiden cwltool-Seiten haben verschiedene Rollen:

- **`reference/`** ist der Workflow, wie ihn jemand korrekt von Hand schreibt und aufruft: Workflow-Eingänge mit Typ und `secondaryFiles` wie am Port, Job-Datei `job.json` mit Platzhalter-Dateien samt `format` und Begleitdateien. Scheitert die Referenz, liegt es am Fall, nicht am Aufruf.
- **`exported/`** ist das Archiv des Systems. Seine Job-Datei wird nur so ausgefüllt, wie ihr Kommentar es sagt (`job-filled.yaml`: Platzhalter-Pfade ersetzen, Einstellungen setzen, sonst nichts). Neben jede Platzhalter-Datei kommen die Begleitdateien, die die Komponente deklariert, wie bei echten Daten. Ob der Runner sie aufnimmt, entscheidet der exportierte Workflow. So zeigt der Lauf, was Job-Datei und Workflow vergessen.

Fälle ohne Canvas (z. B. P7, Zuweisen) importieren einen Workflow (`POST /workflows`) und rufen den jeweiligen Befehl auf. Die Lifecycle-Fälle schicken Folgen von Befehlen (`POST /components/{id}/commands`, Zuweisen, Löschen) und halten jeden einzeln in `steps` fest, auch die vorbereitenden. Scheitert ein vorbereitender Schritt, ist der Fall ungültig, kein Befund. Was ein Fall genau tut, steht im Docstring seiner Funktion in `cases/`.

## Testkomponenten

21 Tools in `components/`. Sie verarbeiten nichts, sondern deklarieren nur den Port und das Format, das ein Fall braucht, und laufen ohne Container (`sh`, `echo`, `wc`, `cp`).

| Komponente | Ports | Fälle |
| --- | --- | --- |
| `produce-geotiff`, `produce-cog`, `produce-vector`, `produce-geojson` | ein Ausgang `File` mit `eo:GeoTIFF`, `eo:COG`, `eo:Vector`, `eo:GeoJSON` | Port |
| `produce-geotiff-list` | ein Ausgang `File[]`, `eo:GeoTIFF` | P1 |
| `consume-raster`, `consume-shapefile`, `consume-geopackage`, `consume-geojson` | ein Eingang `File` mit `eo:Raster`, `eo:Shapefile`, `eo:GeoPackage`, `eo:GeoJSON` | Port |
| `consume-any` | ein Eingang `File` ohne Format | P4 |
| `consume-bam` | ein Eingang `File` mit `edam:format_2572` (andere Ontologie) | P5 |
| `pass-geotiff` | Eingang und Ausgang `eo:GeoTIFF` | C2 (Zyklus) |
| `produce-shapefile-as-geotiff` | Ausgang namens `geotiff`, aber `eo:Shapefile` | P7: Beim Zuweisen vergleicht das Backend über die Port-Namen mit der bisherigen Komponente des Steps |
| `produce-string`, `consume-int` | ein Ausgang `string` bzw. Eingang `int`, keine Datenports | X1 |
| `produce-optional-geotiff` | ein Ausgang `File?`, `eo:GeoTIFF`, schreibt nie etwas | X2 |
| `produce-dotted` | ein Ausgang namens `loc.err`, `eo:GeoTIFF` | X4 |
| `consume-raster-threshold` | Eingang `raster` (`eo:Raster`) und `threshold` (`int`, kein Default) | X5 |
| `produce-geotiff-v10` | wie `produce-geotiff`, aber `cwlVersion: v1.0` | X7 |
| `consume-geotiff-aux` | ein Eingang `eo:GeoTIFF` mit `secondaryFiles: [.aux.xml]` | X9 |
| `produce-string-js` | wie `produce-string`, mit JavaScript in `outputEval` | X10: Der Fall lädt sie selbst hoch, `inject.py` erwartet sie deshalb nicht im Konto. Braucht Node.js im Backend-Image |

Die EO-Komponenten verweisen in `$schemas` auf die feste Fassung **1.1.0** der SOS EO formats ontology (`https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl`). Das Backend ordnet sie derselben Ontologie zu wie die veränderliche URL (`format_service/ontology.py`). Der Format Service fragt immer die veränderliche URL ab.

## Ablauf

Voraussetzung: laufende Instanz (`docker compose up`), Backend auf `:8000`, Mailhog auf `:8025`, cwltool in `backend-python/.venv`.

```bash
# 1. frischer Datenbestand, dann die Testkomponenten hochladen
python3 fault-injection/seed_components.py

# 2. alle Fälle, mit P6 (stoppt kurz den lokalen Format Service)
python3 fault-injection/inject.py --outage

# einzeln, z. B. zum Ausprobieren
python3 fault-injection/inject.py --group port --case P2
```

Eine andere Instanz wählt man mit `--api` und `--mailhog`. `--outage` geht nur lokal, weil es den Container über `docker compose` stoppt.

## Ergebnisordner

```
results/<JJJJMMTT-hhmmss>/          ein Ordner je Lauf (nicht versioniert)
├── results.json                    je Fall alle Antworten: Quelle der Auswertung
└── <Fall>/                         je Canvas-Fall
    ├── reference/                  der Fall in reinem CWL, mit Kopien der Komponenten
    │   ├── workflow.cwl            relative Pfade, für sich lauffähig
    │   ├── job.json, inputs/       korrekte Job-Datei mit Platzhalter-Dateien, falls der Workflow Eingänge hat
    │   ├── validate.log, run.log   Ausgabe von cwltool (run nur, wenn validate gültig)
    │   └── out/
    ├── export.zip                  nur, wenn der Export durchging
    └── exported/                   das entpackte Archiv, mit job-filled.yaml, inputs/, validate.log, run.log, out/
```

`results.json` enthält je Fall `connect` (Status, Grund, Dauer), `validation.problems` (Typ, `blocking`), HTTP-Status und Meldung von `export`, `sync`, `import` oder `assign` sowie Exit-Code und letzte Meldung von cwltool (0 = gültig bzw. lief durch). Beim Export stehen zusätzlich die erzeugte Job-Datei (`inputsYaml`) und die ausgefüllte (`filledJob`) in `results.json`. Die `.log`-Dateien sind die Belege zum Zitieren. `out/` und die entpackten Archive dienen nur zum Nachvollziehen.

## Hinweise zum Wiederholen

- **Frischer Datenbestand.** Jeder Lauf legt Drafts, Workflows und Importe an. Bleiben sie liegen, beeinflussen sie spätere Läufe, etwa über Namenskonflikte oder schon veröffentlichte Versionen.
- **P6 braucht ein eigenes Formatpaar.** Das Backend speichert jede Antwort des Format Service pro Prozess und ohne Ablaufzeit (`compatibility_service.py`, `_cache`). Ein Paar, das schon gefragt wurde, erreicht den gestoppten Format Service gar nicht. P6 nutzt deshalb GeoTIFF → GeoPackage, ein Paar, das kein anderer Fall fragt.
- **IPv4.** cwltool lädt die `$schemas` (eo-formats, EDAM) mehrmals je Aufruf. In einem Netz mit kaputtem IPv6 wartet Python jedes Mal etwa 75 s auf den Timeout. `inject.py` legt deshalb `ipv4/` auf den `PYTHONPATH` von cwltool. Am Ergebnis ändert das nichts.
- **L9 braucht ein kurzes Zeitfenster.** Standard sind 86400 s, und `docker-compose.yml` reicht die Variable nicht durch. Für L9 das Backend mit `l9-window.override.yml` neu starten, L9 laufen lassen, dann zurück auf den Standard. Nach jedem Neustart des Backends auch das Frontend neu starten, sonst hält nginx die alte IP des Backends:

  ```bash
  docker compose -f docker-compose.yml -f fault-injection/l9-window.override.yml up -d backend
  docker compose restart frontend
  python3 fault-injection/inject.py --group lifecycle --case L9 --window 30
  docker compose up -d backend && docker compose restart frontend   # zurück auf 86400 s
  ```

  Das ist eine Abweichung von der Produktionskonfiguration und gehört zum Ergebnis. Ein Neustart leert auch den Cache der Formatantworten, deshalb L9 im Endlauf nach den anderen Gruppen.
- **Ontologie festhalten.** Der Format Service fragt die veränderliche URL ab. Zu jedem Lauf gehört deshalb, welche Fassung dort lag.

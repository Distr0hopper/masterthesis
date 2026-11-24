# Fallplan der Fehlerinjektion

Je Zeile des Fehlerkatalogs (`tab:error-catalog`, Section 4.8 der Thesis) ein Fall, dazu Fälle außerhalb des Katalogs. Die Spalten **System erwartet** und **cwltool erwartet** werden **vor** der Injektion festgelegt. Danach kommt das Ergebnis dazu. Weicht es ab, ist das ein Befund, kein Grund, die Erwartung nachträglich anzupassen.

**Endlauf (2026-11-24):** Code-Repo `50b3b21`, lokal (Docker Compose, Backend mit 8 Workern), Datenbestand des Stresstests (`dataset-2026-11-19.dump`), cwltool 3.3.20261106131234. Ontologie: unter der veränderlichen URL lag Version 1.2.0 (SHA-256 `1447b444…`), ihre `subClassOf`-Hierarchie ist identisch mit 1.1.0, auf die die Testkomponenten verweisen. L9 in einem zweiten Lauf mit `UNPUBLISH_WINDOW_SECONDS=30`, danach zurück auf 86400. Ergebnisse in `results/fault-injection-2026-11-24.zip`. ✅ = wie erwartet, ❌ = Abweichung von der Erwartung (berichtet, nicht nachträglich angepasst).

Alle Fälle laufen über die API, nicht über die Oberfläche. Die Oberfläche verhindert manche Fehler schon selbst, die Injektion prüft aber die verbindliche Prüfung im Backend.

**Zeitpunkte** wie im Katalog: *connect* (Verbindung ziehen, im Builder über `POST /compatibility`), *sync* (Canvas wird Workflow, `POST /workflow-drafts/{id}/sync`), *export* (`GET …/export`), *assign* (Step bekommt Komponente, `PATCH /workflows/steps/{id}`), *upload*/*import* (`POST /tools`, `POST /workflows`), *publish*/*withdraw*/*rename*/*delete*. **Reaktion:** *block*, *mark*, *warn*. **cwltool:** *validate* (`cwltool --validate` lehnt ab), *run* (erst die Ausführung scheitert), *–* (gar nicht), *n/a* (kein Gegenstück in CWL).

Komponenten aus `components/`, Kurzform ohne „EO Test“. **A** ist das Konto `fault-injection@example.org`, **B** ein zweites Konto `fault-injection-b@example.org`.

## Port (RQ3, RQ4)

Kanten aus den Testkomponenten, je Fall ein eigener Draft mit zwei Knoten.

| ID | Katalogzeile | Herstellung | System erwartet | cwltool erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- | --- |
| P1 | `File` an `File[]` | Produce GeoTIFF List → Consume Raster | connect, sync, export: block | validate | ✅ connect *incompatible*, Export/Sync 400 · cwltool: validate lehnt ab ✅ |
| P2 | Formate weder gleich noch Unterklasse | Produce GeoTIFF → Consume Shapefile | connect, sync, export: block | run | ✅ connect *incompatible*, 400 · cwltool: gültig, Lauf scheitert ✅ |
| P3 | dasselbe, falsche Richtung | Produce Vector → Consume GeoPackage | connect, sync, export: block | run | ✅ connect *incompatible*, 400 · cwltool: gültig, Lauf scheitert ✅ |
| P4 | *unverified*: Format fehlt | Produce GeoJSON → Consume Any | connect: mark; export: warn | – | ✅ *unverified* (Format fehlt), Warnung, Export 200 · cwltool: läuft ✅ |
| P5 | *unverified*: andere Ontologie | Produce GeoJSON → Consume BAM | connect: mark; export: warn | run | ✅ *unverified* (andere Ontologie), Warnung, Export 200 · cwltool: Lauf scheitert, auch exportiert ✅ |
| P6 | *unverified*: Format Service antwortet nicht | Produce GeoTIFF → Consume GeoPackage, Format Service gestoppt. Ein Paar, das kein anderer Fall fragt: Das Backend speichert Antworten pro Prozess ohne Ablaufzeit | connect: mark; export: warn | run | ✅ *unverified* (`not-checked`), Warnung, Export 200 · cwltool: Lauf scheitert ✅ |
| P7 | zugewiesene Komponente passt nicht zum Step | Workflow Produce GeoTIFF → Consume Raster importieren, dem ersten Step Produce Shapefile Named GeoTIFF zuweisen (gleicher Port-Name `geotiff`, Format Shapefile) | assign: block | n/a | ✅ 409 „Shapefile cannot feed GeoTIFF“ |
| P7b | dasselbe, Port fehlt | demselben Step Produce Vector zuweisen (Port heißt `vector`) | assign: block | n/a | ✅ 409 „output 'geotiff' does not exist“ |
| P7c | Gegenprobe | demselben Step wieder Produce GeoTIFF zuweisen | assign: geht | n/a | ✅ 200 (Step danach *suggested*) |
| P0a | Gegenprobe: identisch | Produce GeoJSON → Consume GeoJSON | *compatible*, kein Befund | – | ✅ *compatible*, läuft, auch exportiert |
| P0b | Gegenprobe: Unterklasse über zwei Ebenen | Produce COG → Consume Raster | *compatible*, kein Befund | – | ✅ *compatible*, läuft, auch exportiert |

P0a und P0b sind keine Fehler, sondern Gegenproben: Ohne sie ließe sich ein System, das alles blockiert, nicht von einem korrekten unterscheiden.

## Canvas (RQ4)

Canvas-JSON direkt über `PUT /workflow-drafts/{id}` schreiben, dann Validierung, Sync und Export abfragen.

| ID | Katalogzeile | Herstellung | System erwartet | cwltool erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- | --- |
| C1 | Canvas ist leer | Draft ohne Knoten | sync, export: block | validate (Workflow ohne Steps) | ✅ `no-nodes`, 400 · cwltool: **gültig, läuft** ❌ (leerer Workflow ist gültiges CWL) |
| C2 | Zyklus zwischen Steps | zwei Knoten Pass GeoTIFF, Kanten in beide Richtungen | sync, export: block | validate oder run (zu prüfen) | ✅ `cycle`, 400 · cwltool: validate lehnt ab |
| C3a | Knoten ohne Komponente | Knoten ohne `componentId` | sync, export: block | n/a | ✅ `unresolved-component`, 400 |
| C3b | Komponente gelöscht | Knoten auf eigene Draft-Komponente, die danach gelöscht wird | sync, export: block | n/a | ✅ `missing-component`, 400 |
| C3c | Komponente nicht sichtbar | Knoten auf eine Draft-Komponente von B | sync, export: block | n/a | ✅ wie C3b, nichts über den fremden Draft verraten |
| C4 | Kante nicht von vorhandenem Daten-Ausgang zu vorhandenem Daten-Eingang | Kante auf einen Port-Namen, den es nicht gibt | connect, sync, export: block | validate | ✅ connect *incompatible* („Unknown port“), 400 · cwltool: **nur Warnung, läuft** ❌, die Kante wird still ignoriert |
| C5 | mehr als eine Kante in einen Eingang | Produce GeoTIFF und Produce COG → Consume Raster | connect, sync, export: block | validate | ✅ `shared-input`, 400 · cwltool: validate lehnt ab ✅ |
| C6a | Name leer oder Standardname | Draft-Name `untitled-workflow` | sync: block; export: warn | – | ✅ Export 200 mit Warnung, Sync 400 |
| C6b | dasselbe | Draft-Name nur aus Leerzeichen | sync: block; export: warn | – | ✅ wie C6a |
| C6c | dasselbe | Draft-Name leer (`""`). Erwartung nachträglich ergänzt (2026-11-24), weil sich erst beim Bauen zeigte, dass schon das Speichern prüft | save: block (422) | – | ✅ 422 beim Speichern |
| C7 | Daten-Eingang nicht verbunden | einzelner Knoten Consume Raster | export: warn | – (wird Workflow-Eingang) | ✅ Warnung, Job-Datei fragt nach `raster` · cwltool: läuft, auch exportiert ✅ |
| C8 | Knoten mit keinem anderen verbunden | P0a plus ein zusätzlicher, unverbundener Produce Vector | export: warn | – | ✅ `disconnected-node`, Warnung · läuft |

## Component graph (RQ4)

| ID | Katalogzeile | Herstellung | System erwartet | cwltool erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- | --- |
| G1a | Workflow würde sich über Verschachtelung selbst ausführen | Sync: W1 (P0a) speichern, W2 mit W1 als Knoten speichern, dann W2 als Knoten in den Draft von W1 und erneut Sync | sync: block | validate oder run (zu prüfen) | ✅ Sync 409 „would contain itself“. Export 200 (endlich: W1 → W2 → älteres W1, läuft) · cwltool, echte Rekursion: validate lehnt ab |
| G1b | dasselbe | Zuweisen: importierter Workflow Wi, W3 mit Wi als Knoten, dann einem Step von Wi W3 zuweisen. Über einen importierten Workflow, weil Steps eines Builder-Workflows nicht zugewiesen werden können | assign: block | wie G1a | ✅ 409 |
| G1c | dasselbe | Import: neue Version von Wi, deren Step W3 wiederverwendet | import: block | wie G1a | ✅ 409 |

## Ingestion (RQ4)

| ID | Katalogzeile | Herstellung | System erwartet | cwltool erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- | --- |
| I1a | `class` passt nicht zum Eingangsweg | Workflow über `POST /tools` hochladen. Der Workflow ist für sich gültiges CWL (Tool inline), damit nur die `class` falsch ist | upload: block | n/a | ✅ 400 „a Workflow is not a tool“ (Workflow selbst gültig) |
| I1b | dasselbe | Tool über `POST /workflows` importieren | import: block | n/a | ✅ 400, schon in der Vorschau |
| I2 | kein gültiges CWL, z. B. unpassende Typen zweier verbundener Ports | Workflow-CWL, in dem ein `File[]`-Ausgang einen `File`-Eingang speist, importieren | upload, import: block | validate | ✅ 400, schon in der Vorschau · cwltool: validate lehnt ab ✅ |
| I3 | Datei, auf die das CWL verweist, fehlt im Archiv | Workflow-ZIP ohne die referenzierte Tool-Datei importieren | import: block | validate | ✅ Vorschau listet die fehlende Datei, Import 400 · cwltool: validate lehnt ab ✅ |

Den Eingangsweg *package* deckt die RQ1-Auswertung ab (146 bzw. 135 Repos). Er braucht ein GitHub-Repo und wird hier nicht injiziert.

## Status lifecycle (RQ2)

Folgen von Befehlen (`POST /components/{id}/commands`), zum Teil mit Konto B. Spalte cwltool überall *n/a*: CWL kennt keinen Lifecycle.

| ID | Katalogzeile | Herstellung | System erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- |
| L1a | zugewiesene Komponente ist Draft eines anderen Nutzers oder deprecated | A importiert Workflow, weist einem Step eine Draft-Komponente von B zu | assign: block (als „not found“, die Existenz bleibt privat) | ✅ 404 (not found) |
| L1b | dasselbe | demselben Step eine deprecated Version zuweisen | assign: block | ✅ 409 „is deprecated“ |
| L2 | Step eines öffentlichen Workflows bekommt eine andere Komponente | öffentlichen Workflow von A, Step neu zuweisen | assign: block | ✅ 409 |
| L3 | Version hat keine Domain | Workflow per Sync anlegen (ein Sync setzt keine Domain), PUBLISH. Gegenprobe: Domain setzen, PUBLISH geht | publish: block | ✅ 409, Gegenprobe mit Domain 200 |
| L4 | Lineage mit öffentlicher Version wird umbenannt | Workflow veröffentlichen, Draft umbenennen, Sync | rename: block | ✅ 409 |
| L5a | Step ist *suggested* oder *unmatched*, auch verschachtelt | importierter Workflow, Step erneut zuweisen (→ *suggested*), ohne Bestätigung PUBLISH. Ein Import mit wiederverwendeten Komponenten ist sofort *confirmed* | publish: block | ✅ 400 |
| L5b | dasselbe | Zuweisung des Steps aufheben (→ *unmatched*), PUBLISH | publish: block | ✅ 400 |
| L5c | dasselbe, verschachtelt | Builder-Workflow mit dem Workflow aus L5a als Knoten, PUBLISH mit `publishComponents` | publish: block | ✅ 400 |
| L6a | Workflow führt Draft eines anderen Nutzers aus, in beliebiger Tiefe | B veröffentlicht eine Komponente, A baut damit einen Workflow (Draft), B zieht sie im Zeitfenster zurück (erlaubt, As Workflow ist nur ein Draft). A: PUBLISH. Direkt zuweisen kann A einen fremden Draft nicht (L1a, C3c) | publish: block | ✅ 409 |
| L6b | dasselbe, verschachtelt | Builder-Workflow mit dem Workflow aus L6a als Knoten, PUBLISH mit `publishComponents` | publish: block | ✅ 409 |
| L7 | Workflow, der öffentlich wird, führt eine deprecated Version aus | Komponente deprecaten, Workflow damit PUBLISH | publish: block | ✅ 409 |
| L8a | neuere Version der Lineage ist schon veröffentlicht | Tool v1 und v2 als Draft, v2 PUBLISH, dann v1 PUBLISH | publish: block | ✅ 409 |
| L8b | dasselbe | v1 PUBLISH, v2 PUBLISH (v1 wird dadurch deprecated), dann v1 UNDEPRECATE | undeprecate: block | ✅ 409 (v1 war durch v2 *deprecated*) |
| L9 | Zeitfenster ist abgelaufen | veröffentlichen, nach Ablauf UNPUBLISH. Gegenprobe: im Fenster geht UNPUBLISH. Braucht `UNPUBLISH_WINDOW_SECONDS` klein (z. B. 30) in der Testinstanz und `inject.py --window 30` | withdraw: block | ✅ 409 nach 35 s, Gegenprobe im Fenster 200 (30-s-Fenster) |
| L10 | Version ist deprecated | DEPRECATE, dann UNPUBLISH | withdraw: block | ✅ 409 |
| L11 | öffentlicher Workflow führt die Version aus und kann nicht mit zurückgezogen werden | B veröffentlicht Workflow mit öffentlicher Komponente von A, A zieht zurück (UNPUBLISH), auch mit `unpublishParents` (gilt nur für eigene Workflows) | withdraw: block | ✅ 409, auch mit `unpublishParents` |
| L12 | Version ist kein Draft | öffentliche Version löschen (`DELETE /components/{id}`) | delete: block | ✅ 409 |

## Außerhalb des Katalogs

Woher die Kandidaten kommen: aus der CWL-Spezifikation und `cwltool` (alles, was `--validate` an einem Workflow ablehnt), aus der eigenen Geschichte (Changelog, RQ1-Auswertung) und aus dem Generator (jedes Feld, das er schreibt). Ergebnis je Fall: Das System fängt ihn ab (Katalog ergänzen), das System lässt ihn durch und `cwltool --validate` lehnt ab (**Lücke**), oder erst die Ausführung scheitert (Grenze der Prüfung beim Komponieren).

| ID | Fall | Quelle | Herstellung | System erwartet | cwltool erwartet | Ergebnis Endlauf |
| --- | --- | --- | --- | --- | --- | --- |
| X1 | Ausgang `string` an Eingang `int` | CWL-Spezifikation | Testkomponenten mit Nicht-Datenports, Kante auf dem Canvas | offen: Prüfung gilt laut 4.6 nur für Datenports | validate | System fängt ab: *incompatible* („string cannot feed int“) · cwltool: validate lehnt ab |
| X2 | Ausgang `File?` an Pflicht-Eingang `File` | CWL-Spezifikation | Producer mit optionalem Ausgang | offen | validate (Warnung) oder run | System lässt durch, keine Warnung · cwltool: nur Warnung, Lauf scheitert → **Grenze** |
| X3 | dieselbe Komponente zweimal auf dem Canvas | Generator (Step-IDs) | zweimal Produce GeoTIFF → je ein Consume Raster | keine Kollision der Step-IDs | – | ✅ Step-IDs `…_geotiff`, `…_geotiff_2`, läuft |
| X4 | Port- oder Setting-Name mit Punkt oder Bindestrich | eigene Geschichte (`loc.err`, RQ1) | Testkomponente mit Port `loc.err` | gültige IDs und `source`-Verweise | – | ✅ Port-Name `loc.err` bleibt, läuft |
| X5 | Pflicht-Eingang ohne Default, nicht verbunden | Generator, Job-Datei | Consumer mit zusätzlichem `int`-Eingang ohne Default | wird Workflow-Eingang und steht in der Job-Datei | run, wenn nicht ausgefüllt | ✅ Workflow-Eingang, Job-Datei `threshold: null` („required“), läuft ausgefüllt. Keine Canvas-Warnung |
| X6 | verschachtelter Workflow | Generator (`requirements`) | W2 aus G1 exportieren | `SubworkflowFeatureRequirement` gesetzt | validate, wenn sie fehlt | ✅ `SubworkflowFeatureRequirement` gesetzt, läuft |
| X7 | Komponenten mit verschiedener `cwlVersion` | CWL-Spezifikation | Testkomponente in v1.0 mit einer in v1.2 verbinden | offen | – (cwltool hebt v1.0 an) | ✅ v1.0 und v1.2 im Archiv, läuft |
| X8 | Ausgang vom Typ `stdout` als Ausgang des Workflows | Generator | jeder Consumer, z. B. P0a exportieren | wird `File` im Workflow | validate, falls falsch übernommen | ✅ wird `type: File`, läuft |
| X9a | Eingang mit `secondaryFiles` | CWL-Spezifikation | Consumer mit `secondaryFiles: [.aux.xml]`, unverbunden | Begleitdatei wird Teil des Workflow-Eingangs | run, falls sie fehlt | ✅ (nach Korrektur) `secondaryFiles` am Workflow-Eingang, läuft. Vorher: Lauf scheiterte |
| X9b | dasselbe, gespeist von einem Producer ohne Begleitdatei | CWL-Spezifikation | Produce GeoTIFF → Consumer mit `secondaryFiles` | offen | run | System lässt durch, keine Warnung · cwltool: Lauf scheitert → **Grenze** |
| X10 | Tool mit JavaScript-Ausdruck (`InlineJavascriptRequirement`, `$(… .trim())`) | **nicht geplant**, beim Bau von X1 gefunden (2026-11-24) | Upload über `POST /tools` | keine Erwartung vorab | – (gültig) | ✅ (nach Korrektur) Upload 201. Vorher: 400, kein Node.js im Backend |

Testkomponenten, Ablauf und Voraussetzungen der Testinstanz (zwei Konten, kurzes Zeitfenster für L9, Format Service für P6, frischer Datenbestand): `README.md`.

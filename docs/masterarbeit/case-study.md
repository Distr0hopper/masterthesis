# Case Study: Cross-Domain-Workflow „Längste Flugstrecke“

Ziel ist ein Workflow, der die Domänengrenze zwischen Movement Ecology (MoveApps) und Earth Observation (SOS/Fishnet) überquert. Vorschlag des Betreuers:

1. ein MoveApps-Schritt, z. B. Ausreißer entfernen,
2. GPS-Strecke pro Vogel → LineString in einer Vektordatei (`.shp`, `.gpkg`, …),
3. längste Strecke in km (`double`).

Stand der Recherche: 31.10.2026. Durchsucht wurden `github.com/movestore`, `github.com/dfg-sos` und `github.com/DescartesResearch`.

---

## 1. Ergebnis in Kürze

| Schritt | Kandidat | Repository | Zustand |
| --- | --- | --- | --- |
| 1 · Ausreißer entfernen | **RemoveOutliers** | `movestore/RemoveOutliers` | wird paketiert und läuft (Evaluation) |
| 2 · Track → LineString | **write-shapefile** (`lins`, `gpkg`) | `movestore/write-shapefile` | wird paketiert und läuft, seit der Packager `providedAppFiles` übernimmt (siehe 3.1) |
| 3 · max. Länge in km | **existiert nicht** | – | muss neu gebaut werden (siehe 3.3) |

In keinem der EO-Repositories gibt es ein Tool, das Linien verarbeitet oder Längen berechnet. Sympolis, SDA und Fishnet arbeiten alle auf Polygonen (Gebäudegrundrisse, Siedlungen). Schritt 3 ist deshalb in jedem Fall Eigenbau. Er sollte so gebaut werden, wie die EO-Tools beschrieben sind (`eo:`-Format, `sos:expectedGeometryType`), damit er als Teil der EO-Domäne gilt.

```mermaid
flowchart LR
    in[/"input1.rds<br/>move2, 28 Tracks"/] --> ro["RemoveOutliers<br/>(MoveApps, R)"]
    ro -- "output_rds<br/>format: rds" --> ws["write-shapefile<br/>lins=true, gpkg=true<br/>(MoveApps, R)"]
    ws -- "lines_gpkg<br/>eo:GeoPackage<br/>LineString" --> ml["MaxLineLength<br/>(neu, EO-Seite)"]
    ml --> out[/"maxLengthKm: double"/]
```

Die Domänengrenze liegt an der Kante `write-shapefile → MaxLineLength`. Genau dort greift zum ersten Mal die Ontologie-Prüfung des Format-Service (GeoPackage ⊑ Vector). Zwischen den MoveApps-Schritten gibt es nur das Format `rds`, das in keiner Ontologie steht.

---

## 2. Gesichtete Repositories

### 2.1 MoveApps (`movestore`)

| App | Relevanz | Befund |
| --- | --- | --- |
| **RemoveOutliers** | Schritt 1 | Settings `maxspeed`, `MBremove`, `FUTUREremove`, `accuracy_var`, `minaccuracy`. Mit Defaults werden nur Movebank-Outlier-Flags und Zeitstempel in der Zukunft entfernt. Für einen sichtbaren Effekt muss `maxspeed` (m/s) gesetzt werden. In der Evaluation: `success`. |
| **write-shapefile** | Schritt 2 | `lins=true` erzeugt mit `move2::mt_track_lines()` **einen LINESTRING pro Track**. Track-Attribute bleiben erhalten. `gpkg=true` schreibt zusätzlich `<file.name>_lines.gpkg`. Die Dateien landen als Artefakte in `APP_ARTIFACTS_DIR`. `output.rds` ist unverändert die Eingabe. In der Evaluation zunächst `run_failed`, seit Korrektur D `success` (3.1). |
| write-GPX | verworfen | Läuft, schreibt aber jede Ortung als GPX-**Waypoint**, nicht als Track. Es entstehen also Punkte statt Linien. |
| KML-output | verworfen | `appspec.json` ist kein gültiges JSON (`package_failed`). Außerdem ist KML eher für die Visualisierung gedacht. |
| DistanceMoved, Distance_BetweenLocations | Alternative für Schritt 3, rein MoveApps | Würden die Länge innerhalb von MoveApps berechnen. Das ist dann aber **kein** Cross-Domain-Workflow mehr. Beide scheitern zudem mit Defaults (`run_failed`). |

### 2.2 EO (`dfg-sos`, `DescartesResearch`)

| Repository | Tools (CWL) | Relevanz |
| --- | --- | --- |
| `DescartesResearch/fishnet` | `split_shapefile`, `filter_shapefile`, `merge_shapefile` | C++/GDAL. `VectorFileSplitter` und `VectorFilePreprocessor` sind fest auf `OGRPolygonAdapter` typisiert, nur `VectorFileMerger` arbeitet mit beliebigen Geometrien. Die Bibliothek hat Linien-Primitive und Distanzfunktionen, aber kein Binary, das Längen berechnet. Die CWLs haben noch keine `format`-Angaben (nur auskommentiert). |
| `dfg-sos/sympolis` | 15 Tools/Subworkflows (Split, Filter, Graph, Clustering, Outline, …) | Polygon-Workflow (urbane Cluster). **Vorbild für die Annotation:** `format: eo:GeoPackage` + `sos:expectedGeometryType: "Polygon"` an jedem Port, Konfiguration über CWL-Inputs statt JSON-Datei. |
| `dfg-sos/sda-workflow` | 7 Tools (split, filter, neighbours, components, contraction, analysis, merge) | Settlement Delineation, ebenfalls Polygone, ohne Formatangaben. |
| `dfg-sos/ontologies` | – | `eo-formats.owl` kennt `GeoPackage`, `Shapefile`, `GeoJSON`, `GPX`, `KML`, … unter `Vector`. `cwl.owl` definiert `sos:expectedCRS` und `sos:expectedGeometryType` (GeoJSON-Geometrietyp, Single/Multi gelten als kompatibel). |
| `dfg-sos/file-format-service` / `file-format-validator` | – | Statische Kompatibilität (nutzen wir schon) bzw. Validierung zur Laufzeit. Der Validator könnte `LineString` am Eingang von Schritt 3 prüfen. |

---

## 3. Lücken und was zu tun ist

### 3.1 write-shapefile lief nicht: `providedAppFiles` fehlte (behoben)

- **Fehler:** `read.csv(getAuxiliaryFilePath("vocab"))` bekommt `NULL`, weil der Packager die in `appspec.json` deklarierten `providedAppFiles` nicht ins Image kopiert. Die App liefert die Datei selbst mit: `data/auxiliary/user-files/provided-app-files/vocab/MovebankVocab_ShapefileNamesF.csv`. Die CSV kürzt Attributnamen auf die 10 Zeichen, die Shapefiles erlauben.
- **Lösung (umgesetzt, 31.10.):** Der Packager kopiert `providedAppFiles` beim Bauen an den Pfad, an dem das SDK sie erwartet. Die Korrektur ist allgemein: `providedAppFiles` ist laut `developer_README.md` des Templates Teil des App-Bundles, und 9 von 88 Apps deklarieren es. Damit erfüllt sie die Bedingung aus `evaluation-movestore.md`, Abschnitt 4. Neu gemessen wurden die 9 Apps, wirksam ist die Korrektur nur bei `write-shapefile` (`evaluation-movestore.md`, Korrektur D).
- **Geprüft mit der Konfiguration für Schritt 2** (`lins=true`, `gpkg=true`, Eingabe `input1.rds`): Der Lauf endet erfolgreich. `moveapps-shapefile_lines.gpkg` enthält 28 Features, alle `LINESTRING`, EPSG:4326.
- **Für Schritt 3 zu beachten:**
  - Die Längen liegen zwischen 0 und 14,8 km (Median 6,6 km). Der Datensatz ist räumlich klein, seine Bounding Box misst etwa 4 × 22 km, ungefähr am Bodensee. Direkt aus `input1.rds` mit `move2::mt_track_lines()` gerechnet kommen dieselben Werte heraus.
  - Ein Track hat nur eine Ortung und ergibt einen `LINESTRING` mit einem einzigen Punkt (0 km). `MaxLineLength` muss solche Linien verkraften.

### 3.2 Das GeoPackage ist kein eigener Output-Port

- Der Packager kennt nur `output_rds` und `artifacts: File[]` (`glob: artifacts/*`, ohne Format). Bis zum 02.11. gab es zusätzlich `error_log`. `appspec.json` sagt nichts darüber, welche Artefakte eine App erzeugt.
- Für die Verkettung braucht Schritt 2 einen Port wie:
  ```yaml
  lines_gpkg:
    type: File?   # optional: fehlt, wenn lins oder gpkg aus sind
    format: eo:GeoPackage
    sos:expectedGeometryType: "LineString"
    outputBinding: {glob: "artifacts/*_lines.gpkg"}
  ```
- `artifacts` (File[]) an einen File-Eingang zu hängen, lehnt `port_check.py` ab: File[] → File gilt als incompatible, weil der Export kein `scatter` erzeugt und ein Runner den Workflow ablehnen würde. Bis zum 12.11. galt die Verbindung als kompatibel (als Scatter gedacht). Fachlich wäre sie ohnehin falsch gewesen, weil dann auch die Punkte-ZIP verarbeitet würde.
- **Optionen:** (a) die generierte CWL von Hand ergänzen und als Tool hochladen, (b) ein Override im Packager („zusätzliche Outputs“ pro Repo), (c) ein `ExpressionTool`, das die Datei per Namen aus `artifacts` herausgreift. Für die Arbeit spricht viel für (a), weil man daran gut zeigen kann, wo automatisches Packaging an seine Grenze kommt: Die Semantik der Artefakte steht nirgends maschinenlesbar.
- **Entscheidung: (a), als eigenes Tool mit manuellem Upload.** Die ergänzte CWL wird nicht als neue Version von `write-shapefile` hochgeladen, sondern als eigene Lineage (z. B. `write-shapefile-lines`, Quelle `MANUAL_UPLOAD`). Grund dafür sind zwei Regeln des Backends:
  - Eine paketierte Lineage nimmt keinen Upload an. Ihre Versionen kommen nur aus dem GitHub-Repo (`ToolsService.add_uploaded_version` → `PackagedToolCannotTakeUploadError`).
  - Bei paketierten Tools verwirft das Backend alle Formate der CWL (`ComponentsService.parse_ports`). Es übernimmt nur Formate aus handgeschriebenen Dokumenten.
- **Umgesetzt (31.10.):** `automated-packaging/generated/write-shapefile-lines/write-shapefile-lines.cwl`, abgeleitet aus der paketierten v1. Gegenüber der Vorlage geändert sind nur `$namespaces`/`$schemas`, der Port `lines_gpkg` und die Defaults (`lins`/`gpkg` = true, `pts` = false). Ein Lauf mit `cwltool` auf `input1.rds` endet erfolgreich: `lines_gpkg` enthält 28 `LINESTRING`-Features in EPSG:4326, und cwltool setzt `format: eo:GeoPackage` an der Ausgabedatei.
- **Begründung der zweiten Regel:** Ein `format` ist eine Zusicherung über den Inhalt einer Datei, und auf dieser Zusicherung baut die Kompatibilitätsprüfung auf (GeoPackage ⊑ Vector → `compatible`). Der Packager kennt nur `appspec.json`, und darin steht nichts über Dateiformate. Er kann eine solche Zusicherung also nicht geben. Ein frühes Beispiel dafür war das pauschale `format: "rds"`, das der Generator an jeden Port schrieb, ohne es zu prüfen. Die Formate eines paketierten Tools kommen deshalb nur aus Quellen, die ein Mensch verantwortet:
  - im Review-Schritt als manuelles Format-Label (nur zur Anzeige, ohne Einfluss auf die Prüfung, z. B. „RDS“),
  - oder, wie hier, über einen manuellen Upload, dessen Autor für die Angaben einsteht.
- **Abgrenzung:** EO-Tools betrifft die Regel nicht. Der Packager verarbeitet nur MoveApps-R-Apps, Repos wie Sympolis lehnt er ab (`NotAMoveAppsRepoError`). EO-Tools kommen immer mit ihrer handgeschriebenen CWL als manueller Upload, und ihre `eo:`-Formate werden normal aufgelöst. `AUTOMATED_PACKAGING` heißt also „CWL vom Generator erzeugt“, nicht „Tool stammt aus GitHub“.
- **Konsequenz für Option (b):** Ein Packager-Override für zusätzliche Outputs würde mit der zweiten Regel kollidieren, denn das Backend würde die Formate wieder verwerfen. Option (b) setzt deshalb voraus, dass man diese Regel aufweicht. Formate aus einer von Menschen gepflegten Override-Datei müssten dann als vertrauenswürdig gelten. Das ist ein möglicher Ausblick, wird hier aber bewusst nicht umgesetzt.

### 3.3 Schritt 3 neu bauen: `MaxLineLength`

- **Eingabe:** `lines: File`, `format: eo:Vector` (oder `eo:GeoPackage`), `sos:expectedGeometryType: "LineString"`.
- **Ausgabe:** `maxLengthKm: double`, z. B. über `stdout` + `loadContents` + `outputEval: $(parseFloat(self[0].contents))`. Optional zusätzlich die ID des Tracks mit der längsten Strecke.
- **Achtung CRS:** `mt_track_lines` liefert EPSG:4326 (lon/lat). Die Länge muss **geodätisch** berechnet werden (pyproj `Geod`, sf/s2 oder SpatiaLite `ST_Length(geom, 1)`). Planare Fishnet-Geometrie wäre hier falsch. Alternativ deklariert man `sos:expectedCRS` und projiziert vorher.
- **Umsetzung:** (a) ein kleines Python-Tool (GeoPandas/pyproj) im eigenen Docker-Image: schnell gebaut und gut testbar. (b) ein neues Binary in Fishnet: passt besser ins EO-Ökosystem, ist aber mehr Aufwand (C++23, die Apps sind auf Polygone typisiert).
- **Umgesetzt (02.11.), Option (a), als Proof of Concept:** `eo-tools/max-line-length/max-line-length.cwl`.
  - Gemessen wird die Gesamtlänge der Linie pro Tier (offener Punkt 8 ist damit vorläufig entschieden), und zwar geodätisch mit `pyproj.Geod` auf WGS84. Andere CRS werden vorher nach EPSG:4326 projiziert.
  - Die CWL ist eigenständig: Das Python-Skript ist über `InitialWorkDirRequirement` eingebettet, das Image wird aus dem eingebetteten `dockerFile` gebaut (`python:3.12-slim` + `pyogrio`/`shapely`/`pyproj`). Wie bei `write-shapefile-lines` lässt sich so die einzelne Datei hochladen.
  - Eingang `lines`: `eo:Vector`, `sos:expectedGeometryType: "LineString"`, Shapefile-Nebendateien optional. Ausgänge `maxLengthKm` (`double`), `longestFeature` (`string`, Wert von `idField` oder Feature-ID) und `result.json`. Statt `stdout` wird eine JSON-Datei geschrieben, damit beide Werte aus einer Datei gelesen werden können.
- **Getestet mit `cwltool`:**
  - Auf der Ausgabe von `write-shapefile-lines` (aus `input1.rds`): **14,809 km**, Track „Paula white (deploy_id:1002816690)“. Das ist derselbe Wert, den R mit `st_length(mt_track_lines(...))` liefert. Der Track mit nur einer Ortung (0 km) bricht nichts ab.
  - Dieselben Linien als Shapefile und als GeoPackage in UTM 32N (EPSG:32632) ergeben ebenfalls 14,809 km.
  - Eine Datei, die als `eo:GeoTIFF` deklariert ist, lehnt cwltool ab, weil sie nicht zu `eo:Vector` passt. Auch zur Laufzeit wird also die Ontologie geprüft, nicht nur im Builder.

### 3.4 Was das Repository dabei zeigt bzw. noch nicht kann

- `sos:expectedGeometryType` wird bei uns **nirgends ausgewertet**, weder im Backend noch im Frontend oder Packager. Eine Kante `Polygon → LineString` mit GeoPackage auf beiden Seiten gilt heute als `compatible`. Gerade dieser Fall würde gut zeigen, warum die Formatprüfung allein nicht reicht.
- Die MoveApps-Ports haben `format: "rds"`, also einen bloßen String ohne Ontologie. Kanten zwischen MoveApps-Schritten bleiben deshalb vermutlich `unverified`. Ob ein Format `RDS`/`move2` in eine Ontologie gehört, ist eine offene Frage (5.).
- Ein Workflow-Output vom Typ `double` (kein File) muss im Builder und bei der Port-Extraktion noch end-to-end ausprobiert werden. Ranking und Frames betrachten nur File-Outputs.
  - **Befund beim ersten Export (02.11.):** Der Builder-Export (`workflow_generator.py`) gab nur File-Ausgaben nach außen. `maxLengthKm` fehlte als Workflow-Ergebnis und war nur über `result.json` zu sehen. Außerdem ging bei den Ausgaben das `?` verloren: Aus `error_log: File?` wurde ein Pflicht-`File`.
  - **Behoben:** Der Generator übernimmt jetzt jede Ausgabe mit ihrem Typ genau so, wie das Tool sie deklariert (`extract_output_types`, analog zu `config_types` bei den Eingängen). `stdout`/`stderr` werden zu `File`. Typen, die nur im Tool-Dokument auflösbar sind, bleiben im `out` des Steps, werden aber keine Workflow-Ausgabe.
  - **Neu erzeugt und mit cwltool ausgeführt:** Der Workflow liefert `step_max_line_length__maxLengthKm: 10.13` und `__longestFeature` direkt (mit `maxspeed` = 10).
  - **Bleibt:** eine Warnung an der Kante `lines_gpkg` (`File?`) → `lines` (`File`). Sie kommt aus den Tool-Deklarationen und nicht aus dem Generator, und der Lauf ist davon nicht betroffen.

---

## 4. Input-Datensatz

- **Vorhanden:** `automated-packaging/input-files/input1.rds`, ein `move2`-Objekt mit 28 Tracks und 99 668 Ortungen in EPSG:4326. Damit lief die ganze Packager-Evaluation, es eignet sich also direkt als Workflow-Input.
- **Quelle (geklärt 02.11.):** Die Datei ist der Testdatensatz der App selbst, [`movestore/RemoveOutliers/data/raw/input1.rds`](https://github.com/movestore/RemoveOutliers/tree/master/data/raw). Sie ist byte-identisch (gleiche Größe 2 736 624 Bytes, gleicher Git-Blob-SHA `7f4f3f64`) und liegt dort seit dem Commit „update to move2“ (01.08.2023). Die README des Repos sagt nichts zur Herkunft, die Movebank-Metadaten stecken aber im Objekt selbst (`mt_track_data`):
  - **Studie:** Movebank-Studie `83912796`, MPI für Verhaltensbiologie (Danksagung: „MPIAB, Michael Quetting for raising geese and making this possible“).
  - **Art und Zeitraum:** Graugans (*Anser anser*), 28 Tiere, 03.07.–22.09.2015.
  - **Zitation:** Gatt MC, Quetting M, Cheng Y, Wikelski M. 2019. *Data from: Dynamic body acceleration increases by 20% during flight ontogeny of greylag geese (Anser anser).* Movebank Data Repository. https://doi.org/10.5441/001/1.1n4d187p. Dazu die Publikation: Gatt MC, Quetting M, Cheng Y, Wikelski M. 2020. *Dynamic body acceleration increases by 20% during flight ontogeny of greylag geese (Anser anser).* Journal of Avian Biology 51(2). https://doi.org/10.1111/jav.02235
  - **Lizenz:** `license_type = CUSTOM`. Die genauen Bedingungen stehen auf der DOI-Seite im Movebank Data Repository und sind vor der Verwendung in der Arbeit zu prüfen.
- **Einordnung des Ergebnisses:** Die Studie passt zu den Werten aus 3.: Von Hand aufgezogene Jungvögel während der Flugentwicklung erklären die kleine Bounding Box (etwa 4 × 22 km) und Track-Längen von höchstens 14,8 km. Die Lage am Bodensee passt zum Standort des MPI in Radolfzell. Das ist aus den Koordinaten geschlossen, nicht aus den Metadaten.
- **Alternativen** (nicht mehr nötig, die Herkunft ist geklärt): öffentliche Movebank-Studien aus `movestore/Movebank_Example_Datasets`, z. B. *MPIAB Argos white stork tracking* (Berthold et al. 2022), die dort ausdrücklich zum Testen empfohlen werden. Ein Ladeschritt über `movebank-download` oder `Movebank-Loc-move2` braucht Movebank-Zugangsdaten und scheitert in der Evaluation (Paket `keyring`). Die Daten vorab als `.rds` zu exportieren ist einfacher.
- **Demonstrierbarer Effekt:** Ausreißer (GPS-Sprünge) blähen die Länge einer Linie direkt auf. Ein Lauf mit und einer ohne RemoveOutliers (`maxspeed` gesetzt) zeigt deshalb, dass Schritt 1 fachlich etwas bewirkt.

---

## 5. Offene Punkte für den Betreuer

1. **Schritt 3 als EO-Tool:** Ist ein eigenes Python-Tool mit `eo:`-Annotation als „EO-Komponente“ akzeptabel, oder soll es in Fishnet (C++) bzw. unter `dfg-sos` entstehen?
2. **Vektorformat:** GeoPackage (eine Datei, keine `secondaryFiles`, wie bei Sympolis) oder Shapefile (wie bei Fishnet, mit `.shx/.dbf/.prj` als `secondaryFiles` und ZIP-Problem bei write-shapefile)? Empfehlung: GeoPackage.
3. **Artefakt-Outputs:** Darf die generierte CWL von write-shapefile von Hand ergänzt werden (3.2), oder soll der Packager das lösen? Gibt es aus SOS-Sicht eine bevorzugte Art, Artefakt-Outputs zu deklarieren?
4. **`providedAppFiles`:** Ist es in Ordnung, den Packager allgemein darum zu erweitern (3.1)?
5. **Geometrietyp prüfen:** Soll `sos:expectedGeometryType` in die statische Kompatibilitätsprüfung (Backend/Format-Service), oder nur zur Laufzeit über den `file-format-validator` geprüft werden?
6. **RDS in der Ontologie:** Gehört ein Format für MoveApps-Daten (`RDS`/`move2`) in `eo-formats` oder in eine eigene Ontologie, damit auch die MoveApps-Kanten geprüft werden?
7. ~~**Datensatz:** `input1.rds` verwenden (Herkunft klären) oder eine öffentliche Movebank-Studie festlegen?~~ **Geklärt (02.11.):** `input1.rds` ist der Testdatensatz von RemoveOutliers, Graugans-Studie von Gatt et al. (2019), siehe 4. Offen ist nur noch die `CUSTOM`-Lizenz.
8. **„Längste Strecke“:** Ist die Gesamtlänge der Trajektorie pro Tier gemeint (`mt_track_lines`), oder die größte Distanz zwischen zwei Ortungen bzw. vom Startpunkt (Segmente/Displacement)? Davon hängt ab, ob `lins` oder `seg` gebraucht wird.

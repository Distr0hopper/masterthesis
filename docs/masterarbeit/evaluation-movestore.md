# Evaluation: Automatisches Packaging der MoveApps aus github.com/movestore

Wie viele MoveApps lassen sich mit dem Packager automatisch als CWL-Tool verpacken, und wie viele laufen danach tatsächlich? Gemessen über **alle** Repositories der Organisation `movestore` am 27.11.2026 (Evidenz für RQ1).

- **Skript:** `evaluation/movestore/evaluate_movestore.py` (für den Anhang)
- **Ergebnisse:** `evaluation/movestore/results/`: `summary.md` (Trichter, Status, Zeiten, Ursachen, ein Eintrag pro Fehlschlag), `results.csv` (eine Zeile pro Repository mit Commit, Status, Fehler und Ursache), `results.jsonl` (Rohdaten), `environment.json` (Umgebung des Laufs)

---

## 1. Aufbau des Experiments

Jedes Repository durchläuft dieselbe Kette. Jede App endet in genau einem Status, die Zahlen bilden also einen Trichter.

1. **Erfassen:** Alle Repositories der Organisation über die GitHub-REST-API.
2. **Einordnen:** Anhand der Dateien im Default-Branch:
   - Template (`is_template`),
   - R-Function-App (`RFunction.R`),
   - Shiny-App (`ShinyModule.R`),
   - Python-App (`app/app.py`),
   - keine App (z. B. die Website `movestore.github.io`, Newsletter, Datensätze).

   Nur R-Function-Apps liegen im Scope des Packagers, und von ihnen nur die, die weder archiviert noch ein Fork sind. Ein archiviertes Repository hat der Maintainer bewusst stillgelegt, es wird sehr wahrscheinlich nicht mehr gepflegt. Ein Fork wiederholt eine App, die schon gezählt ist oder nicht aus der Organisation stammt.
3. **Paketieren:** `package_repo()` des Packagers erzeugt das CWL-CommandLineTool, festgelegt auf den aktuellen Commit des Default-Branches.
4. **Image bauen:** `docker build --platform linux/amd64` aus dem `dockerFile`, das in der CWL eingebettet ist. Der Schritt ist vom Lauf getrennt, damit Abhängigkeitsfehler von Fehlern der App unterscheidbar sind.
5. **Ausführen:** `cwltool` mit einem festen Testdatensatz (`automated-packaging/input-files/input1.rds`, ein `move2`-Objekt mit 28 Tracks und 99 668 Ortungen). Alle Settings stehen auf ihrem Default aus `appspec.json`, Settings ohne Default bleiben `null`, wie in der generierten `inputs.yaml`.

**Erfolgskriterium:** `cwltool` endet mit Exit-Code 0, und die App hat `output.rds` geschrieben. „Läuft“ heißt also: läuft mit den Defaults auf einem Standarddatensatz. Ob das Ergebnis fachlich richtig ist, wird nicht geprüft.

**Fehler der Messung sind keine Ergebnisse.** Ist GitHub nicht erreichbar (nach vier Versuchen) oder kann `docker build` eine Datei nicht laden, die das Dockerfile per `ADD` holt (z. B. ein 429 von `raw.githubusercontent.com`), wird die App nicht erfasst und mit `--resume` erneut gemessen. Im Lauf betraf das `RoostSites`.

**Durchführung:** eine App nach der anderen (`--jobs 1`), damit parallele Builds die Zeiten nicht verfälschen, und jedes Image ohne Build-Cache (`--no-cache`), nur das Basis-Image wird wiederverwendet. Erfasst von 09:43 bis 10:17 UTC, rund 33 Minuten.

**Umgebung** (`results/environment.json`):

| | |
| --- | --- |
| Packager | Commit `c2f86e8` |
| Basis-Image | `ghcr.io/distr0hopper/moveapps-r-base:r4.5.1-3`, per Digest (`sha256:fabf5d09…`): R 4.5.1, R-Umgebung der Vorlage `Template_R_Function_App` `v4.0.0`, SDK `moveapps` 1.0.1 |
| R-Pakete der Apps | P3M-Snapshot vom 30.10.2025 (Linux-Binärpakete) |
| cwltool / Docker | 3.3.20261106131234 / 29.1.2 |
| Timeouts | Build 3600 s, Lauf 1800 s |

---

## 2. Grundgesamtheit

| Kategorie | Repositories | davon archiviert | davon Forks |
| --- | ---: | ---: | ---: |
| R-Function-App | 91 | 7 | 1 |
| Shiny-App | 25 | 4 | 1 |
| Python-App | 6 | 0 | 1 |
| Template | 4 | 0 | 0 |
| keine App | 11 | 1 | 0 |
| **gesamt** | **137** | | |

Von den 91 R-Function-Apps sind 7 archiviert und eine ein Fork (`Convert-Times-1`). Im Scope liegen damit **83 Apps**. Alle übrigen Repositories werden gezählt, aber nicht paketiert.

Ausgeschlossen sind `date-range`, `pretty-units`, `rds-2-csv-time`, `return_null`, `Road_Intersection_fromFile`, `segment-by-speed-artefact`, `select-year` (archiviert) und `Convert-Times-1` (Fork). Der Lauf hat sie noch mitgemessen, die Auswertung zählt sie nicht. An den übrigen Apps ändert das nichts, weil jede App für sich gemessen wird.

---

## 3. Ergebnis

| Stufe (83 R-Function-Apps) | Apps | Anteil |
| --- | ---: | ---: |
| paketiert (CWL erzeugt) | 73 | 88,0 % |
| Image gebaut | 66 | 79,5 % |
| **erfolgreich gelaufen** | **28** | **33,7 %** |

| Endstatus | Apps | mit Datei-Setting | mit Setting ohne Default |
| --- | ---: | ---: | ---: |
| beim Paketieren gescheitert | 10 | 0 | 0 |
| beim Build gescheitert | 7 | 0 | 3 |
| zur Laufzeit gescheitert | 38 | 3 | 14 |
| Timeout (Build oder Lauf) | 0 | – | – |
| **läuft** | **28** | 3 | 19 |

Ein Setting ohne Default verhindert den Lauf also nicht: 19 der 28 laufenden Apps haben eines.

**Laufende Apps:** `Activity_Icarus_Sigfox`, `Adapt-TimeLag-to-RegularGaps`, `Annotate-with-Location`, `app-setting-showcase`, `change-projection`, `Convert-Times`, `Email-Alert`, `Filter-Day-or-Night`, `filter_by_duration`, `FilterData-bySeason`, `FilterData_byTime`, `MorningRep_AttrPlots`, `MorningRep_calcPropPlots`, `MorningRep_Maps`, `MorningRep_Overview`, `move2_loc-to-moveStack`, `plot_on_costum_basemap`, `Point-Cluster-Detection`, `rds2csv`, `RemoveOutliers`, `Speed_BetweenLocations`, `tag_diagnostics`, `thinData-byTime`, `Transfer-to-Location-Type`, `wind_support`, `write-GPX`, `write-raster`, `write-shapefile`.

**Zeiten** (Sekunden pro App, über die Apps, die die Stufe erreicht haben):

| Stufe | n | Median | P25 | P75 | Max | Summe (min) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Paketieren | 83 | 1,8 | 1,6 | 1,9 | 2,5 | 2,4 |
| Image bauen | 73 | 7,6 | 5,3 | 9,6 | 20,5 | 10,1 |
| Ausführen | 66 | 5,8 | 4,3 | 6,3 | 508,7 | 17,7 |
| Ausführen, nur erfolgreiche | 28 | 6,0 | 4,1 | 9,2 | 96,1 | 5,8 |

Die Builds sind auch ohne Cache kurz, weil das Basis-Image die R-Umgebung der MoveApps-Vorlage schon enthält und jede App nur nachinstalliert, was ihr fehlt.

---

## 4. Was der Packager dabei leistet

Was der Packager aus einem Repository macht, bestimmt, wo eine App scheitert. Für die Ergebnisse sind diese Eigenschaften wichtig. Jede ist allgemein, Sonderfälle für einzelne Apps oder Pakete gibt es nicht.

- **Settings werden zu CWL-Inputs**, die CWL schreibt daraus `app-configuration.json`. Setting-IDs, die keine JavaScript-Bezeichner sind (`loc.err`, `auxiliary-file-a`), stehen dabei in Anführungszeichen (`"loc.err": inputs["loc.err"]`). Eine `appspec.json` ohne `settings` ist gültig (eine App ohne Einstellungen).
- **R-Pakete kommen aus dem datierten Snapshot des Basis-Images** (P3M, Linux-Binärpakete), nicht aus dem jeweils aktuellen CRAN. Die Builds sind damit reproduzierbar und schnell, und die Pakete sind auf ein Datum festgelegt, so wie der Code auf einen Commit. Nach der Installation prüft der Build, ob jedes Paket ladbar ist, und bricht sonst mit `R packages could not be installed: <Pakete>` ab. Ein fehlendes Paket fällt also beim Build auf und nicht erst zur Laufzeit.
- **Mitgelieferte Dateien (`providedAppFiles`)** gehören laut `developer_README.md` der Vorlage zum Bundle einer App. Der Packager löst jeden Eintrag am gepinnten Commit gegen den Dateibaum des Repositorys auf und legt jede Datei per `ADD` dort ab, wo das SDK sie sucht (`getAuxiliaryFilePath()`, unter `provided-app-files/<settingId>/`). Nennt ein Eintrag einen Pfad, den es nicht gibt, scheitert das Paketieren. Im Lauf bringen 5 Apps solche Dateien ins Image (`Add_Corine_Landcover2018`, `app-setting-showcase`, `blank_R_template`, `group_proximity`, `write-shapefile`). `write-shapefile` braucht sie, um zu laufen: Die App liest daraus eine Tabelle mit Kurznamen für Movebank-Attribute, weil Spaltennamen in Shapefiles höchstens 10 Zeichen lang sein dürfen.
- **Die CWL startet die App selbst,** ohne Skript im Image: `EnvVarRequirement` setzt den Laufzeitvertrag des SDK (Eingabe, Ausgabe, Konfiguration, Verzeichnis der mitgelieferten Dateien), `InitialWorkDirRequirement` schreibt `app-configuration.json` und `run.R`, und `run.R` ruft `moveapps::runMoveAppsApp()` auf, den Einstiegspunkt des SDK. Weder die App noch das SDK werden verändert.
- **Nicht abgebildet:** Dateien, die Nutzer hochladen (`USER_FILE`, abgekündigt `LOCAL_FILE`), und Dateien unter `src/app/` (Abschnitt 5.4 und 7).

---

## 5. Warum die übrigen 55 Apps nicht laufen

Die Zuordnung basiert auf der Fehlermeldung jeder App (`results/summary.md`, Abschnitt „Failures“). Die Kategorien in 5.3 sind aus den Meldungen abgeleitet und nicht für jede App einzeln im Code nachvollzogen.

Das Skript leitet selbst eine Ursache pro App ab (`CAUSE_RULES`, Abschnitt „Failures by cause“). Die Einteilung hier ist von Hand und weicht bei einigen Apps ab: `Filter-last-x-locations`, `Flight-Speed-Estimation` und `SegmentData-bySpeed` führt das Skript als „other“, hier zählen sie zum alten Datenmodell (`split()` auf einem `MoveStack`). `Mortality_by_Activity_Sensor` („setting without default“) und `telemetryTOmove2` („expects a telemetry object“, nach dem Namen) bei den Fehlern der App.

| Ursache | Apps | Stufe | Verantwortung |
| --- | ---: | --- | --- |
| `appspec.json` ist kein gültiges JSON | 9 | Paketieren | Repository |
| deklarierte `providedAppFiles` fehlen im Repository | 1 | Paketieren | Repository |
| R-Paket nicht mehr auf CRAN | 4 | Build | Repository (veraltete Abhängigkeit) |
| Binärpaket braucht fehlende Systembibliothek (`keyring`) | 3 | Build | Grenze des Packagers |
| Abhängigkeit nicht in `appspec.json` deklariert | 2 | Laufzeit | Repository |
| Für ein älteres SDK geschrieben (`getAppFilePath()`) | 1 | Laufzeit | Repository (veraltetes SDK) |
| Erwartet altes Datenmodell (`MoveStack`, `telemetry`) statt `move2` | 23 | Laufzeit | Testbedingung / App |
| Setting ohne sinnvollen Default bzw. fehlende Eingabe | 4 | Laufzeit | Testbedingung |
| Braucht Zugangsdaten oder Internet | 2 | Laufzeit | Testbedingung |
| Sonstige Fehler in der App | 6 | Laufzeit | App |
| **gesamt** | **55** | | |

### 5.1 Fehler in der `appspec.json` (10, Paketieren)

**Kein gültiges JSON (9):** `Add_Elevation`, `cloud-provider-download`, `Daily-Rest-Sites`, `KML-output`, `move2TOtelemetry`, `moveStack2telemetry`, `Speed-Direction-Plots`, `Split-by-Time-Interval`, `stopovers`.

Meist ist es ein Komma nach dem letzten Element einer Liste oder eines Objekts (`},\n]`), was JSON nach RFC 8259 verbietet. Der R-Parser von MoveApps (`jsonlite`) ist nachsichtiger, deshalb fällt das dort nicht auf. Ein nachsichtiger Parser im Packager wurde bewusst nicht eingebaut: Er würde Dateien akzeptieren, die nicht dem Format entsprechen.

**Deklarierte Datei fehlt (1):** `Y2Y_road_interaction` deklariert `providedAppFiles` unter `provided-app-files/road_files/`, die Dateien liegen aber unter `files_move1/provided-app-files/road_files/`.

### 5.2 Abhängigkeiten (9)

- **Nicht mehr auf CRAN (4, Build):**
  - `rgeos` und `maptools` (`Nest-Use-Radius`, `RoostSites`) wurden am 16.10.2023 auf Wunsch des Maintainers entfernt.
  - `moveVis` (`animation-moveVis`) wurde am 11.07.2023 entfernt.
  - `nestR` (`Nest-Detection`) gibt es nicht auf CRAN.

  Die Apps hängen von Paketen ab, die nicht mehr gepflegt werden. Sie scheitern beim Build, und die Meldung nennt das Paket.
- **`keyring` braucht `libsecret` (3, Build):** `Movebank-Loc-move2`, `Movebank_NonLoc`, `multistudy_movebank_locations`.
  - Das Binärpaket `keyring` aus dem Snapshot ist gegen `libsecret` gelinkt, und `libsecret-1.so.0` fehlt im Basis-Image. Das wurde von Hand im Image geprüft: Der Build-Log nennt nur das Paket, weil die Prüfung nach der Installation ihre Meldungen unterdrückt (`requireNamespace(quietly = TRUE)`). Aus dem Quellcode kompiliert kommt `keyring` ohne `libsecret` aus.
  - Das ist die Kehrseite von Binärpaketen: Sie setzen die Systembibliotheken voraus, gegen die sie gebaut wurden.
  - Die Apps sind Datenquellen, die Movebank-Zugangsdaten und Internet brauchen (Abschnitt 5.5). Liefen sie durch den Build, scheiterten sie unter den Testbedingungen zur Laufzeit. An der Erfolgszahl ändert das nichts.
  - **Bewusst nicht behoben.** Die allgemeine Lösung wäre ein Rückfall auf die Installation aus dem Quellcode (aus demselben Snapshot), wenn ein Binärpaket nicht ladbar ist. Eine einzelne Systembibliothek nachzurüsten wäre dagegen eine Sonderbehandlung.
- **Nicht deklariert (2, Laufzeit):**
  - `CTMM_Type_Example` (`suncalc`)
  - `Y2Y-Road-Interaction-BaBA` (`BaBA`)

  Das Paket wird in `RFunction.R` geladen, steht aber nicht in der `appspec.json`. Der Packager kann nur installieren, was deklariert ist. Auf MoveApps fällt das vermutlich nicht auf, weil dort andere Pakete vorinstalliert sind.

### 5.3 Altes Datenmodell (23, Laufzeit)

Ein großer Teil der Apps stammt aus der Zeit vor `move2` und ruft Methoden des Pakets `move` auf, die es für `move2`-Objekte nicht gibt. Beispiele: `timestamps()`, `idData()`, `namesIndiv()`, `extent()`, `angle()`, `timeLag()`, `split()`, Slot-Zugriff `data@timestamps`. Die ctmm-Apps erwarten ein `telemetry`-Objekt. Bei ihnen ist die Zuordnung am unsichersten: Ihre Fehler haben kein gemeinsames Muster, und der Eingabetyp wurde nicht geprüft.

Betroffen sind: `ColoringLocationsAnnotateCtmm`, `ctmm_akde`, `ctmm_akdepop`, `ctmm_modelselection`, `ctmm_occurrence`, `ctmm_overlap`, `ctmm_speeddistance`, `DirectionOfMovement`, `Distance_BetweenLocations`, `Filter-by-IdData`, `Filter-last-x-days`, `Filter-last-x-locations`, `FilterData-by-IndivTime`, `FilterData-bySpace`, `Flight-Speed-Estimation`, `LDA_carcass_spec`, `moveStack-to-move2_loc`, `Natural_Earth_Annotation`, `poc-lage-files`, `SegmentData-bySpeed`, `telemetry2moveStack`, `TimeLag_BetweenLocations`, `TurningAngles_BetweenLocations`.

Auf MoveApps deklariert jede App ihren Eingabetyp (`MoveStack`, `move2_loc`, `telemetry`, …). Die Plattform reicht ihr nur passende Daten weiter. Diese Typangabe steht aber **nicht** in `appspec.json`, sondern nur in der Plattform. Der Packager kann sie deshalb nicht übernehmen, und die Evaluation gibt allen Apps denselben `move2`-Datensatz. Diese Fehlschläge zeigen also vor allem, dass die Apps einen anderen Eingabetyp erwarten, und kaum Schwächen des Packagers. Mit einem passenden Datensatz pro Eingabetyp liefe ein Teil davon vermutlich.

### 5.4 Altes SDK (`getAppFilePath()`) und Datei-Settings (1, Laufzeit)

`blank_R_template` ruft `getAppFilePath()` auf. Die Funktion gehörte zum Setting-Typ `LOCAL_FILE`. MoveApps hat beide abgekündigt und mit SDK 1.0.0 entfernt (Commit `2fda29d` vom 08.10.2025 in `moveapps-sdk-r-package`). Ersatz ist `USER_FILE` mit `getAuxiliaryFilePath()`. Das Basis-Image enthält SDK 1.0.1. Die App ist also für ein älteres SDK geschrieben. Das ist ein Versionskonflikt zwischen App und SDK, kein Fehler im Code der App.

Eine Kompatibilitätsschicht, die `getAppFilePath()` im Basis-Image wieder bereitstellt, wäre allgemein möglich. Sie wurde nicht gebaut, weil sie eine Funktion am Leben hielte, die MoveApps bewusst entfernt hat.

**Dateien von Nutzern (`USER_FILE`) bildet der Packager nicht ab.** Ein solches Setting bleibt ein `string`-Input, eine Datei lässt sich darüber nicht übergeben. Seine `doc` sagt das („Not supported: a file for this setting cannot be passed in …“), ebenso der Kommentar in `inputs.yaml`. Der Input wird nicht weggelassen: Sonst fehlte der Schlüssel in `app-configuration.json`, und `rFunction()` bekäme das Argument gar nicht statt `NULL`. Apps, die ohne Datei laufen, könnten daran scheitern. Das SDK erwartet Uploads unter `uploaded-app-files/<settingId>/`.

6 R-Apps haben Datei-Settings, 5 mit `USER_FILE` und eine mit `LOCAL_FILE` (`blank_R_template`):

| App | Ergebnis |
| --- | --- |
| `Upload-File-from-Local` | scheitert, weil das Hochladen einer CSV ihr ganzer Zweck ist (gezählt in 5.5) |
| `app-setting-showcase`, `Point-Cluster-Detection`, `plot_on_costum_basemap` | laufen, aber ohne ihre Datei-Funktion (z. B. eigene Orte bzw. eigene Basiskarte). Dieser Teil bleibt ungetestet |
| `group_proximity` | scheitert vorher an einem Syntaxfehler (5.6) |
| `blank_R_template` | scheitert am alten SDK (oben) |

**Warum das nicht umgesetzt wurde:** Aufwand und Nutzen stehen in keinem Verhältnis.

- **Nutzen:** Die Erfolgsquote stiege höchstens um eine App (`Upload-File-from-Local`). Drei laufende Apps würden vollständiger getestet. Die `LOCAL_FILE`-App scheitert vorher am alten SDK.
- **Aufwand:**
  - **Packager:** Pro Datei-Setting ein `File?`-Input, den `InitialWorkDirRequirement` unter `uploaded-app-files/<settingId>/` im Arbeitsverzeichnis ablegt, und die Umgebungsvariable des SDK für Uploads in der `EnvVarRequirement` auf dieses Verzeichnis. Weil die CWL die App selbst startet (Abschnitt 4), braucht das kein neues Basis-Image.
  - **Component Repository:** Ein `File?`-Input ist ein neuer Eingangs-Port ohne bekanntes Format. Betroffen wären die Ports der Tools, die Portkompatibilität, der Workflow-Builder, der solche Eingänge als Workflow-Inputs anbieten müsste, und die Generierung der Workflow-CWL.
  - **Evaluation:** Pro betroffener App bräuchte es eine passende Testdatei.

### 5.5 Testbedingungen (6, Laufzeit)

- **Setting ohne Default bzw. fehlende Eingabe (4):** `Daily-Proportions`, `DistanceMoved`, `Filter-Unrealistic-Values`, `Upload-File-from-Local`. Die App braucht eine Nutzerentscheidung, z. B. „Please select an option in the setting …“, oder eine Spalte bzw. Datei, die der Testdatensatz nicht hat.
- **Zugangsdaten bzw. Internet (2):** `movebank-download` (Movebank-Login), `OSM-Data` (Overpass-API). cwltool startet Container mit `--net=none`, und Zugangsdaten gibt es im Test nicht.

### 5.6 Sonstige Fehler in der App (6, Laufzeit)

`group_proximity` (Syntaxfehler in `RFunction.R`), `link-r-python` (definiert kein `rFunction`), `Add_Corine_Landcover2018`, `Mortality_by_Activity_Sensor`, `dynBrownianBridge`, `telemetryTOmove2`. Die Fehler entstehen in der Logik der App, mit den Testdaten bzw. den Defaults. `Add_Corine_Landcover2018` deklariert als mitgelieferte Datei nur die `.dbf`. Das Corine-Raster, das die App ebenfalls liest, ist nicht im Repository.

### 5.7 Zuordnung zu den Anforderungen P1–P4

Die Anforderungen des Musters (Abschnitt Packaging Pattern der Arbeit):

- **P1:** maschinenlesbare Parameter mit Name, Typ und Default.
- **P2:** Datenaustausch über Dateien in einem bekannten Format.
- **P3:** Code und alle Abhängigkeiten abrufbar.
- **P4:** ein Laufzeitvertrag, der sich ohne die Plattform herstellen lässt.

MoveApps sieht alle vier vor. Trotzdem verletzt jede einzelne App mindestens eine davon, und genau dort scheitert sie. Die Anforderungen sind also notwendig, aber nicht hinreichend. Sie müssen auf zwei Ebenen gelten: Die **Plattform** muss sie vorsehen, und jede **App** muss sich daran halten.

| Anforderung | verletzt durch | Ebene | Apps | Stufe | Abschnitt |
| --- | --- | --- | ---: | --- | --- |
| **P1** Parameter maschinenlesbar | `appspec.json` ist kein gültiges JSON | App | 9 | Paketieren | 5.1 |
| **P2** Dateien in bekanntem Format | Eingabetyp (`MoveStack`, `telemetry`, `move2`) steht nur in der Plattform, nicht in `appspec.json`: Das `.rds` hat kein deklariertes Format | Plattform | 23 | Laufzeit | 5.3 |
| **P3** Code und Abhängigkeiten abrufbar | deklarierte `providedAppFiles` fehlen im Repository | App | 1 | Paketieren | 5.1 |
| | Paket nicht mehr auf CRAN | App | 4 | Build | 5.2 |
| | Abhängigkeit nicht in `appspec.json` deklariert | App | 2 | Laufzeit | 5.2 |
| **P4** Laufzeitvertrag reproduzierbar | App ist gegen eine ältere Version des Vertrags geschrieben (`getAppFilePath()`, entfernt mit SDK 1.0.0) | App ↔ Plattform-Version | 1 | Laufzeit | 5.4 |
| *keine (Grenze des Packagers)* | Binärpaket `keyring` braucht `libsecret`, die im Image fehlt | – | 3 | Build | 5.2 |
| *keine (Testbedingung)* | Setting ohne sinnvollen Default bzw. fehlende Eingabe | – | 4 | Laufzeit | 5.5 |
| *keine (Testbedingung)* | braucht Zugangsdaten oder Internet | – | 2 | Laufzeit | 5.5 |
| *keine (App)* | Fehler in der Logik der App | – | 6 | Laufzeit | 5.6 |
| **gesamt** | | | **55** | | |

Zusätzlich, außerhalb des Scopes: **20 Shiny-Apps** (von 25, die übrigen 5 sind archiviert oder Forks) erfüllen P1–P4, brauchen aber während des Laufs eine Person, die in der Oberfläche etwas einstellt. Ausführung ohne Interaktion ist also eine weitere Bedingung, die P1–P4 nicht abdecken.

Lesart:

- **Jede Anforderung wird verletzt** (P1: 9, P2: 23, P3: 7, P4: 1), zusammen bei 40 der 55 Apps, die nicht laufen. Die übrigen 15 liegen an der Testanordnung, an der App selbst oder an einer Grenze des Packagers.
- **Nur P2 ist auf Ebene der Plattform verletzt.** MoveApps kennt den Eingabetyp jeder App, legt ihn aber nicht dort ab, wo der Packager ihn lesen kann. Alle anderen Verletzungen gehen auf einzelne Apps zurück. Die Plattform sieht die Anforderung vor, prüft sie aber nicht: `jsonlite` akzeptiert ungültiges JSON, und nicht deklarierte Pakete fallen nicht auf, weil auf MoveApps andere vorinstalliert sind.
- **P4 gilt pro Version des Vertrags.** Eine App ist gegen eine bestimmte SDK-Version geschrieben, das Basis-Image bietet genau eine. Deshalb wird das Basis-Image auf einen Stand der Vorlage festgelegt und nur bewusst aktualisiert (`basis-image-build.md`).
- **Die Zuordnung ist vereinfacht:** Der `keyring`-Fall ließe sich auch P3 zuordnen, denn Systembibliotheken deklariert `appspec.json` nicht. Er ist hier als Grenze des Packagers geführt, weil der Bau aus dem Quellcode ohne `libsecret` auskommt.

---

## 6. Einordnung

- **Paketieren gelingt bei 88,0 %:** Alle 10 Fehlschläge in dieser Stufe liegen an den Repositories: 9 ungültige `appspec.json`-Dateien und eine deklarierte Datei, die fehlt.
- **Bauen gelingt bei 79,5 %:** Die 7 Build-Fehler gehen auf Abhängigkeiten zurück, die nicht mehr verfügbar sind (4), und auf eine Systembibliothek, die für ein Binärpaket fehlt (3).
- **Laufen gelingt bei 33,7 %:** Die größte Gruppe der Fehlschläge zur Laufzeit (23 von 38) liegt am Eingabetyp. Die Apps erwarten `MoveStack` oder `telemetry`, getestet wurde einheitlich mit `move2`. Grenzen des Packagers im engeren Sinn sind nur die Dateien von Nutzern (Abschnitt 5.4) und die `keyring`-Bibliothek (5.2).

Rechnet man die Fälle heraus, für die das Repository verantwortlich ist (ungültige `appspec.json`, fehlende deklarierte Datei, Pakete nicht mehr auf CRAN, nicht deklarierte Abhängigkeiten, veraltetes SDK: 17 Apps), laufen 28 von 66 Apps (42,4 %). Der Rest scheitert überwiegend am Eingabetyp bzw. an den Testbedingungen.

---

## 7. Grenzen der Methode

- **Ein Datensatz für alle Apps:** Der Eingabetyp der Apps ist nicht bekannt (Abschnitt 5.3).
- **Nur Defaults:** Settings ohne Default bleiben `null`, es gibt keine Zugangsdaten und kein Netzwerk im Container.
- **Keine Dateien von Nutzern:** Der Packager kann sie nicht übergeben (Abschnitt 5.4). Eine App, deren Zweck eine solche Datei ist, lässt sich nicht ausführen. Apps mit optionaler Datei zählen als „läuft“, obwohl ihr Datei-Teil nicht ausgeführt wurde.
- **`src/app/` wird nicht übernommen,** obwohl es laut Vorlage zum Bundle gehört. Ob eine App dort Dateien hat, wurde im Lauf nicht geprüft.
- **Erfolg ist technisch definiert:** Eine `output.rds` existiert. Ob ihr Inhalt fachlich stimmt, wird nicht geprüft.
- **Ursachen sind aus Fehlermeldungen abgeleitet,** nicht für jede App im Code nachvollzogen (Abschnitt 5).
- **Momentaufnahme:** Gemessen wurde am 27.11.2026 auf dem jeweils aktuellen Commit des Default-Branches. Der Commit jeder App steht in `results.csv`. Die Organisation ändert sich laufend: Repositories kommen und gehen, Apps bekommen neue Commits. Ein späterer Lauf ist nur bei denselben Commits vergleichbar.
- **Archivierte Repositories und Forks sind ausgeschlossen** (7 bzw. 1 der 91 R-Function-Apps, Abschnitt 2). Damit fehlen auch zwei Apps, die laufen (`pretty-units`, `return_null`). Mit ihnen liefen 30 von 91 Apps (33,0 %), die Quote ändert sich also kaum. In `results.csv` sind sie als `excluded` geführt, ihre gemessenen Ergebnisse stehen in `results.jsonl`.

---

## 8. Ausblick

- **Dateien von Nutzern:** `USER_FILE` als `File?` in die CWL übernehmen und per `InitialWorkDirRequirement` unter `uploaded-app-files/<id>/` im Arbeitsverzeichnis bereitstellen. Das SDK liest die Pfade aus den Umgebungsvariablen `USER_APP_FILE_UPLOAD_DIR` und `USER_APP_FILE_FALLBACK_DIR`. Die CWL kann Uploads damit über ihre `EnvVarRequirement` ins Arbeitsverzeichnis lenken, während die `providedAppFiles` im Image bleiben. Im Component Repository wäre das ein zusätzlicher Eingangs-Port. `LOCAL_FILE` ist abgekündigt und braucht keine Unterstützung. Warum es bisher fehlt, steht in Abschnitt 5.4.
- **`src/app/` mitnehmen,** sobald eine App es nutzt. Es geht über denselben Mechanismus wie die Verzeichnisse aus `providedAppFiles` (Abschnitt 4).
- **Eingabetyp:** von der MoveApps-Plattform beziehen (er steht nicht in `appspec.json`), in der CWL als Format des Eingangs-Ports hinterlegen und in der Evaluation pro Typ einen passenden Datensatz verwenden.
- **`renv.lock` der Repositories auswerten,** wo es eine gibt: Sie enthält exakte Versionen und auch GitHub-Quellen, z. B. `moveVis`.
- **Rückfall auf die Installation aus dem Quellcode,** wenn ein Binärpaket wegen fehlender Systembibliotheken nicht ladbar ist (Abschnitt 5.2).

---

## 9. Reproduktion

Vom Wurzelverzeichnis des Repositorys aus, mit dem Python des Packagers (das Skript importiert ihn):

```bash
export GITHUB_TOKEN=ghp_...                                           # ~5 API-Aufrufe pro App
PY=automated-packaging/.venv/bin/python
$PY evaluation/movestore/evaluate_movestore.py --jobs 1 --no-cache \
  --cwltool backend-python/.venv/bin/cwltool                          # alle Repositories, wie im Lauf
$PY evaluation/movestore/evaluate_movestore.py --resume               # nach einem Abbruch fortsetzen
$PY evaluation/movestore/evaluate_movestore.py --report-only \
  --out evaluation/movestore/results                                  # Berichte aus results.jsonl neu erzeugen
```

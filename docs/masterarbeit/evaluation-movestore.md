# Evaluation: Automatisches Packaging der MoveApps aus github.com/movestore

Wie viele MoveApps lassen sich mit dem Packager automatisch als CWL-Tool verpacken, und wie viele laufen danach tatsächlich? Gemessen über **alle** Repositories der Organisation `movestore`, Stand 27.–31.10.2026.

- **Skript:** `automated-packaging/evaluation/evaluate_movestore.py` (für den Anhang)
- **Ergebnisse:** `automated-packaging/evaluation/output/` – `summary.md` und `results.csv` pro Stand, Logs pro App unter `apps/<repo>/`
- **Stände:** `baseline/` (vor den Korrekturen), `after-ac/` (nach A und C), `after-abc/` (nach A, B und C), Wurzelverzeichnis (nach A–D)

---

## 1. Methode

Jedes Repository durchläuft dieselbe Kette. Jede App endet in genau einem Status, die Zahlen bilden also einen Trichter.

1. **Erfassen:** Alle Repositories der Organisation über die GitHub-REST-API.
2. **Einordnen:** Anhand der Dateien im Repository:
   - Template (`is_template`),
   - R-Function-App (`RFunction.R`),
   - Shiny-App (`ShinyModule.R`),
   - Python-App (`app/app.py`),
   - keine App (z. B. die Website `movestore.github.io`, Newsletter, Datensätze).

   Nur R-Function-Apps liegen im Scope des Packagers. Archivierte Repositories und Forks werden **nicht** ausgeschlossen, sondern markiert.
3. **Paketieren:** `package_repo()` des Packagers erzeugt die CWL-Beschreibung.
4. **Image bauen:** `docker build` aus dem `dockerFile`, das in der CWL eingebettet ist. Der Schritt ist vom Lauf getrennt, damit Abhängigkeitsfehler von Fehlern der App unterscheidbar sind.
5. **Ausführen:** `cwltool` mit einem festen Testdatensatz (`input-files/input1.rds`, ein `move2`-Objekt mit 28 Tracks und 99 668 Ortungen). Alle Settings stehen auf ihrem Default aus `appspec.json`, Settings ohne Default bleiben `null`.

**Erfolgskriterium:** `cwltool` endet mit Exit-Code 0, und die App hat `output.rds` geschrieben. „Läuft“ heißt also: läuft mit den Defaults auf einem Standarddatensatz. Ob das Ergebnis fachlich richtig ist, wird nicht geprüft.

Netzwerkfehler gegenüber GitHub werden wiederholt und nie als Ergebnis einer App gezählt.

---

## 2. Grundgesamtheit

| Kategorie | Repositories | davon archiviert | davon Forks |
| --- | ---: | ---: | ---: |
| R-Function-App (im Scope) | 88 | 7 | 4 |
| Shiny-App | 27 | 4 | 5 |
| Python-App | 6 | 0 | 1 |
| Template | 4 | 0 | 0 |
| keine App | 10 | 1 | 0 |
| **gesamt** | **135** | | |

---

## 3. Ergebnis

Die erste Messung hat drei Schwächen des Packagers aufgedeckt (A–C, Abschnitt 4). Nach deren Behebung wurde neu gemessen. D kam später dazu, als eine App für die Case Study laufen musste (`case-study.md`). Nach D wurden nur die 9 Apps neu gemessen, die `providedAppFiles` deklarieren. Für alle anderen erzeugt der Packager dasselbe Dockerfile wie vorher.

| Stufe (88 R-Function-Apps) | vorher | nach A+C | nach A+B+C | nach A–D |
| --- | ---: | ---: | ---: | ---: |
| paketiert (CWL erzeugt) | 74 (84,1 %) | 78 (88,6 %) | 78 (88,6 %) | **77 (87,5 %)** |
| Image gebaut | 74 (84,1 %) | 78 (88,6 %) | 71 (80,7 %) | **70 (79,5 %)** |
| erfolgreich gelaufen | 27 (30,7 %) | 28 (31,8 %) | 28 (31,8 %) | **29 (33,0 %)** |
| Build-Zeit aller Images | 47 min | – | 9 min | – |

Dass im Stand „vorher“ jedes paketierte Image gebaut wurde, war ein Messfehler des Packagers und kein gutes Zeichen. Fehlgeschlagene Paketinstallationen fielen erst zur Laufzeit auf (siehe B). Der Rückgang bei „Image gebaut“ nach B ist deshalb gewollt: Die Fehler landen jetzt dort, wo sie entstehen. Dasselbe gilt für den Rückgang bei „paketiert“ nach D: `Y2Y_road_interaction` deklariert eine Datei, die es im Repository nicht gibt, und scheitert jetzt beim Paketieren statt erst zur Laufzeit.

---

## 4. Korrekturen am Packager

Bedingung für jede Korrektur: Sie muss allgemein sein, also jede App betreffen können. Sonderfälle für einzelne Apps oder Pakete wurden bewusst nicht eingebaut.

### A. Setting-IDs, die keine JavaScript-Bezeichner sind

- **Problem:** Die CWL schreibt `app-configuration.json` über eine JavaScript-Expression. Aus der Setting-ID `loc.err` wurde `loc.err: inputs.loc.err`, ein `SyntaxError`. Dasselbe passiert bei Bindestrichen (`auxiliary-file-a`). Betroffen waren 5 Apps.
- **Lösung:** Schlüssel in Anführungszeichen, Zugriff über eckige Klammern: `"loc.err": inputs["loc.err"]`.
- **Ergebnis:** Alle 5 Apps kommen über die Expression hinaus. Keine davon läuft danach erfolgreich, die Gründe liegen in den Apps selbst bzw. bei fehlenden Paketen.
- **Code:** `generators.py` (`_build_js_entry`)

### B. Installation der R-Pakete

- **Problem:**
  - Das generierte Dockerfile installierte die Pakete aus `appspec.json` mit `repos="https://cloud.r-project.org"`, also aus dem jeweils aktuellen CRAN, als Quellcode. Der Override stammt aus dem ersten Prototyp und hatte keinen fachlichen Grund. Er ist ein verbreitetes Muster für schlichte R-Images, in denen kein Repository eingestellt ist.
  - Das Wrapper-Image (rocker) stellt aber bereits einen **datierten Snapshot** von Posits Paket-Repository mit Linux-Binärpaketen ein (`p3m.dev/cran/__linux__/noble/2025-10-30`). Der Override hob diese Festlegung wieder auf.
  - Folgen:
    - Pakete wurden unter amd64-Emulation kompiliert. Das ist langsam und scheiterte an fehlenden System-Headern (`ctmm` → `Rmpfr` → `mpfr.h`).
    - Downloads liefen in Rs Standard-Timeout von 60 s (`move`).
    - Die Builds waren nicht reproduzierbar, weil sie vom heutigen CRAN-Stand abhingen.
  - `install.packages()` meldet einen Fehlschlag nur als **Warnung**. Das Image wurde trotzdem gebaut, und die App scheiterte erst zur Laufzeit mit `there is no package called …`.
- **Lösung:**
  - Der Override entfällt, die Pakete kommen aus dem Snapshot des Images. Dazu kommt `options(timeout = 600)`.
  - Nach der Installation wird erneut geprüft, ob alle Pakete ladbar sind. Fehlt eines, bricht der Build mit `R packages could not be installed: <Pakete>` ab.
- **Ergebnis:**
  - Die Pakete sind auf das Snapshot-Datum festgelegt, passend dazu, dass auch der Commit gepinnt wird.
  - Die Builds sind etwa 5-mal schneller (Median 7 statt 16 s).
  - Fehlende Pakete erscheinen als Build-Fehler mit Namen.
  - Keine zusätzliche App läuft erfolgreich: Die `ctmm`- und `move`-Apps kommen jetzt über `library()` hinaus, scheitern dann aber an ihrer eigenen Logik (Abschnitt 5.3).
- **Code:** `generators.py` (`generate_dockerfile_content`)

### C. `appspec.json` ohne `settings`

- **Problem:** Der Packager lehnte eine `appspec.json` ohne `settings`-Schlüssel ab. Apps ohne Einstellungen lassen den Schlüssel aber legitim weg. Betroffen waren 4 Apps.
- **Lösung:** `settings` ist optional (leere Liste). Abgelehnt wird nur noch eine `appspec.json`, die kein JSON-Objekt ist.
- **Ergebnis:** Alle 4 Apps lassen sich paketieren. `pretty-units` läuft erfolgreich, die drei `ctmmMoveApp_*` scheitern zur Laufzeit am Datenmodell.
- **Code:** `github.py` (`fetch_repo`)

### D. Mitgelieferte Dateien (`providedAppFiles`)

- **Problem:** Laut `developer_README.md` des offiziellen Templates `Template_R_Function_App` besteht das Bundle einer MoveApp aus drei Teilen:
  1. `RFunction.R`,
  2. allem unter `src/app/`,
  3. allen Dateien und Verzeichnissen, die die `appspec.json` unter `providedAppFiles` deklariert (`{settingId, from}`).

  Das Template enthält `providedAppFiles` seit 21.06.2023. Das SDK sucht diese Dateien in `getAuxiliaryFilePath()` unter `$USER_APP_FILE_HOME_DIR/provided-app-files/<settingId>/`. Der Packager übernahm nur `RFunction.R`. `write-shapefile` liest dort eine Tabelle mit Kurznamen für Movebank-Attribute, weil Spaltennamen in Shapefiles höchstens 10 Zeichen lang sein dürfen. Ohne die Tabelle bekam die App `NULL` und brach in `read.csv()` ab.
- **Lösung:**
  - Der Packager löst jeden Eintrag aus `providedAppFiles` am gepinnten Commit gegen den Dateibaum des Repositorys auf. Eine Datei bleibt eine Datei, ein Verzeichnis wird zu allen Dateien darin.
  - Jede Datei kommt per `ADD` an die Stelle, an der das SDK sucht.
  - Nennt ein Eintrag einen Pfad, den es im Repository nicht gibt, bricht das Paketieren mit einer Meldung ab. Die App würde die Datei sonst erst zur Laufzeit vermissen.
- **Ergebnis:** 9 von 88 Apps deklarieren `providedAppFiles`, wirksam ist die Korrektur bei einer:

  | App | Ergebnis |
  | --- | --- |
  | `write-shapefile` | **läuft jetzt** |
  | `Y2Y_road_interaction` | scheitert beim Paketieren statt zur Laufzeit: Die deklarierte Datei fehlt |
  | `app-setting-showcase`, `blank_R_template`, `Road_Intersection_fromFile` | unverändert. Sie lesen ihre Dateien über `getAppFilePath()` (Abschnitt 5.4) |
  | `Add_Corine_Landcover2018` | unverändert. Deklariert ist nur die `.dbf`, das Corine-Raster, das die App ebenfalls liest, ist nicht im Repository |
  | `group_proximity` | unverändert. Liest die Datei gar nicht und hat einen Syntaxfehler |
  | `plot_on_costum_basemap` | unverändert, deklariert eine leere Liste und läuft |
  | `Add_Elevation` | unverändert, ungültige `appspec.json` |

  Die Korrektur folgt dem dokumentierten Format, nicht der Häufigkeit. Dass sie derzeit nur eine App rettet, ist ein Ergebnis und kein Gegenargument.
- **Nicht übernommen:** `src/app/`. Keine der 87 erreichbaren R-Apps hat dort Dateien (`ctmmMoveApp_modelselection` war am 31.10. nicht mehr erreichbar). Das ist eine bekannte Lücke gegenüber dem Format, die aktuell keine App betrifft.
- **Code:** `github.py` (`_resolve_provided_files`), `generators.py` (`generate_dockerfile_content`, `PROVIDED_APP_FILES_DIR`)

---

## 5. Warum die übrigen 59 Apps nicht laufen

Die Zuordnung basiert auf der Fehlermeldung jeder App (`summary.md`, Abschnitt „Failures“). Die Kategorien in 5.3 sind aus den Meldungen abgeleitet und nicht für jede App einzeln im Code nachvollzogen.

| Ursache | Apps | Verantwortung |
| --- | ---: | --- |
| `appspec.json` ist kein gültiges JSON | 10 | Repository |
| deklarierte `providedAppFiles` fehlen im Repository | 1 | Repository |
| R-Paket nicht mehr auf CRAN | 4 | Repository (veraltete Abhängigkeit) |
| Binärpaket braucht fehlende Systembibliothek (`keyring`) | 3 | Grenze des Packagers |
| Abhängigkeit nicht in `appspec.json` deklariert | 3 | Repository |
| Für ein älteres SDK geschrieben (`getAppFilePath()`) | 3 | Repository (veraltetes SDK) |
| Erwartet altes Datenmodell (`MoveStack`, `telemetry`) statt `move2` | 21 | Testbedingung / App |
| Setting ohne sinnvollen Default bzw. fehlende Eingabe | 6 | Testbedingung |
| Braucht Zugangsdaten oder Internet | 2 | Testbedingung |
| Sonstige Fehler in der App | 6 | App |
| **gesamt** | **59** | |

### 5.1 Fehler in der `appspec.json` (11, Paketieren)

`Add_Elevation`, `cloud-provider-download`, `Convert-Times-1`, `Daily-Rest-Sites`, `KML-output`, `move2TOtelemetry`, `moveStack2telemetry`, `Speed-Direction-Plots`, `Split-by-Time-Interval`, `stopovers`.

Meist ist es ein Komma nach dem letzten Element einer Liste oder eines Objekts (`},\n]`), was JSON nach RFC 8259 verbietet. Der R-Parser von MoveApps (`jsonlite`) ist nachsichtiger, deshalb fällt das dort nicht auf. Ein nachsichtiger Parser im Packager wurde bewusst nicht eingebaut: Er würde Dateien akzeptieren, die nicht dem Format entsprechen.

Dazu kommt seit D `Y2Y_road_interaction`: Die App deklariert `providedAppFiles` unter `provided-app-files/road_files/`, die Dateien liegen aber unter `files_move1/provided-app-files/road_files/`.

### 5.2 Abhängigkeiten (10)

- **Nicht mehr auf CRAN (4, Build):**
  - `rgeos` und `maptools` (`Nest-Use-Radius`, `RoostSites`) wurden am 16.10.2023 auf Wunsch des Maintainers entfernt.
  - `moveVis` (`animation-moveVis`) wurde am 11.07.2023 entfernt.
  - `nestR` (`Nest-Detection`) gibt es nicht auf CRAN.

  Die Apps hängen von Paketen ab, die nicht mehr gepflegt werden. Seit B scheitern sie beim Build und nennen das Paket.
- **`keyring` braucht `libsecret` (3, Build):** `Movebank-Loc-move2`, `Movebank_NonLoc`, `multistudy_movebank_locations`.
  - Das Binärpaket `keyring` aus dem Snapshot ist gegen `libsecret` gelinkt, und `libsecret-1.so.0` fehlt im Wrapper-Image. Aus dem Quellcode kompiliert, wie vor B, kommt `keyring` ohne `libsecret` aus.
  - Das ist die Kehrseite von Binärpaketen: Sie setzen die Systembibliotheken voraus, gegen die sie gebaut wurden.
  - Die Apps sind ohnehin Datenquellen, die Movebank-Zugangsdaten und Internet brauchen. Vor B sind sie zur Laufzeit gescheitert bzw. in den Timeout gelaufen. An der Erfolgszahl ändert sich also nichts.
  - **Bewusst nicht behoben.** Die allgemeine Lösung wäre ein Rückfall auf die Installation aus dem Quellcode (aus demselben Snapshot), wenn ein Binärpaket nicht ladbar ist. Eine einzelne Systembibliothek nachzurüsten wäre dagegen eine Sonderbehandlung.
- **Nicht deklariert (3, Laufzeit):**
  - `CTMM_Type_Example` (`suncalc`)
  - `select-year` (`move`, hat gar keine Dependencies in der `appspec.json`)
  - `Y2Y-Road-Interaction-BaBA` (`BaBA`)

  Das Paket wird in `RFunction.R` geladen, steht aber nicht in der `appspec.json`. Der Packager kann nur installieren, was deklariert ist. Auf MoveApps fällt das vermutlich nicht auf, weil dort andere Pakete vorinstalliert sind.

### 5.3 Altes Datenmodell (21, Laufzeit)

Ein großer Teil der Apps stammt aus der Zeit vor `move2` und ruft Methoden des Pakets `move` auf, die es für `move2`-Objekte nicht gibt. Beispiele: `timestamps()`, `idData()`, `namesIndiv()`, `extent()`, `angle()`, `timeLag()`, `split()`, Slot-Zugriff `data@timestamps`. Einige ctmm-Apps erwarten ein `telemetry`-Objekt.

Betroffen sind: `ColoringLocationsAnnotateCtmm`, `ctmmMoveApp_akdepop`, `ctmmMoveApp_modelselection`, `ctmmMoveApp_speeddistance`, `DirectionOfMovement`, `Distance_BetweenLocations`, `Filter-by-IdData`, `Filter-last-x-days`, `Filter-last-x-locations`, `FilterData-by-IndivTime`, `FilterData-bySpace`, `Flight-Speed-Estimation`, `LDA_carcass_spec`, `moveStack-to-move2_loc`, `Natural_Earth_Annotation`, `poc-lage-files`, `segment-by-speed-artefact`, `SegmentData-bySpeed`, `telemetry2moveStack`, `TimeLag_BetweenLocations`, `TurningAngles_BetweenLocations`.

Auf MoveApps deklariert jede App ihren Eingabetyp (`MoveStack`, `move2_loc`, `telemetry`, …). Die Plattform reicht ihr nur passende Daten weiter. Diese Typangabe steht aber **nicht** in `appspec.json`, sondern nur in der Plattform. Der Packager kann sie deshalb nicht übernehmen, und die Evaluation gibt allen Apps denselben `move2`-Datensatz. Diese Fehlschläge zeigen also vor allem, dass die Apps einen anderen Eingabetyp erwarten, und kaum Schwächen des Packagers. Mit einem passenden Datensatz pro Eingabetyp liefe ein Teil davon vermutlich.

### 5.4 Altes SDK (`getAppFilePath()`) und Datei-Settings (3, Laufzeit)

`app-setting-showcase`, `blank_R_template` und `Road_Intersection_fromFile` rufen `getAppFilePath()` auf. Die Funktion gehörte zum Setting-Typ `LOCAL_FILE`. MoveApps hat beide abgekündigt und mit SDK 1.0.0 entfernt (Commit `2fda29d` vom 08.10.2025 in `moveapps-sdk-r-package`). Ersatz ist `USER_FILE` mit `getAuxiliaryFilePath()`. Das Wrapper-Image enthält SDK 1.0.1. Die drei Apps sind also für ein älteres SDK geschrieben. Das ist ein Versionskonflikt zwischen App und SDK, kein Fehler im Code der App.

Eine Kompatibilitätsschicht, die `getAppFilePath()` im Wrapper-Image wieder bereitstellt, wäre allgemein möglich. Sie wurde nicht gebaut, weil sie eine Funktion am Leben hielte, die MoveApps bewusst entfernt hat.

**Dateien von Nutzern (`USER_FILE`) bildet der Packager nicht ab.** Ein solches Setting bleibt ein `string`-Input, eine Datei lässt sich darüber nicht übergeben. Seine `doc` sagt das („Not supported: a file for this setting cannot be passed in …“), ebenso der Kommentar in `inputs.yaml`. Der Input wird nicht weggelassen: Sonst fehlte der Schlüssel in `app-configuration.json`, und `rFunction()` bekäme das Argument gar nicht statt `NULL`. Apps, die ohne Datei laufen, könnten daran scheitern. Das SDK erwartet sie unter `uploaded-app-files/<settingId>/`. Von den 8 R-Apps mit Datei-Settings scheitert nur `Upload-File-from-Local` direkt daran, weil das Hochladen einer CSV ihr ganzer Zweck ist. `Point-Cluster-Detection` und `plot_on_costum_basemap` laufen, aber nur ohne ihre Datei-Funktion (eigene Orte bzw. eigene Basiskarte). Dieser Teil bleibt ungetestet. Die Dateien, die der Entwickler mitliefert (`providedAppFiles`), übernimmt der Packager seit D.

**Warum das nicht umgesetzt wurde:** Aufwand und Nutzen stehen in keinem Verhältnis.

- **Nutzen:** Die Erfolgsquote stiege höchstens um eine App (`Upload-File-from-Local`). Zwei laufende Apps würden vollständiger getestet. Die `LOCAL_FILE`-Apps scheitern vorher am alten SDK.
- **Aufwand:**
  - **Neues Wrapper-Image:** `InitialWorkDirRequirement` legt Dateien nur im CWL-Arbeitsverzeichnis ab. Das SDK sucht Uploads aber unter `$USER_APP_FILE_HOME_DIR`, und das setzt `cwl-wrapper.sh` fest auf einen Pfad im Image. Das Skript müsste also geändert werden. Weil es ins Wrapper-Image eingebaut ist, hieße das: neues Tag, neuer Build, `DEFAULT_WRAPPER_IMAGE` anheben.
  - **Component Repository:** Ein `File?`-Input ist ein neuer Eingangs-Port ohne bekanntes Format. Betroffen wären die Ports der Tools, die Portkompatibilität, der Workflow-Builder, der solche Eingänge als Workflow-Inputs anbieten müsste, und die Generierung der Workflow-CWL.
  - **Evaluation:** Pro betroffener App bräuchte es eine passende Testdatei.

### 5.5 Testbedingungen (8, Laufzeit)

- **Setting ohne Default bzw. fehlende Eingabe (6):** `Daily-Proportions`, `date-range`, `DistanceMoved`, `Filter-Unrealistic-Values`, `rds-2-csv-time`, `Upload-File-from-Local`. Die App braucht eine Nutzerentscheidung, z. B. „Please select an option in the setting …“, oder eine Spalte bzw. Datei, die der Testdatensatz nicht hat.
- **Zugangsdaten bzw. Internet (2):** `movebank-download` (Movebank-Login), `OSM-Data` (Overpass-API). CWL startet Container mit `--net=none`, und Zugangsdaten gibt es im Test nicht.

### 5.6 Sonstige Fehler in der App (6, Laufzeit)

`group_proximity` (Syntaxfehler in `RFunction.R`), `link-r-python` (definiert kein `rFunction`), `Add_Corine_Landcover2018`, `Mortality_by_Activity_Sensor`, `dynBrownianBridge`, `telemetryTOmove2`. Die Fehler entstehen in der Logik der App, mit den Testdaten bzw. den Defaults.

### 5.7 Zuordnung zu den Anforderungen P1–P4

Die Anforderungen des Musters (Abschnitt Packaging Pattern der Arbeit):

- **P1:** maschinenlesbare Parameter mit Name, Typ und Default.
- **P2:** Datenaustausch über Dateien in einem bekannten Format.
- **P3:** Code und alle Abhängigkeiten abrufbar.
- **P4:** ein Laufzeitvertrag, der sich ohne die Plattform herstellen lässt.

MoveApps sieht alle vier vor. Trotzdem verletzt jede einzelne App mindestens eine davon, und genau dort scheitert sie. Die Anforderungen sind also notwendig, aber nicht hinreichend. Sie müssen auf zwei Ebenen gelten: Die **Plattform** muss sie vorsehen, und jede **App** muss sich daran halten.

| Anforderung | verletzt durch | Ebene | Apps | Stufe | Abschnitt |
| --- | --- | --- | ---: | --- | --- |
| **P1** Parameter maschinenlesbar | `appspec.json` ist kein gültiges JSON | App | 10 | Paketieren | 5.1 |
| **P2** Dateien in bekanntem Format | Eingabetyp (`MoveStack`, `telemetry`, `move2`) steht nur in der Plattform, nicht in `appspec.json`: Das `.rds` hat kein deklariertes Format | Plattform | 21 | Laufzeit | 5.3 |
| **P3** Code und Abhängigkeiten abrufbar | deklarierte `providedAppFiles` fehlen im Repository | App | 1 | Paketieren | 5.1 |
| | Paket nicht mehr auf CRAN | App | 4 | Build | 5.2 |
| | Abhängigkeit nicht in `appspec.json` deklariert | App | 3 | Laufzeit | 5.2 |
| **P4** Laufzeitvertrag reproduzierbar | App ist gegen eine ältere Version des Vertrags geschrieben (`getAppFilePath()`, entfernt mit SDK 1.0.0) | App ↔ Plattform-Version | 3 | Laufzeit | 5.4 |
| *keine (Grenze des Packagers)* | Binärpaket `keyring` braucht `libsecret`, die im Image fehlt | – | 3 | Build | 5.2 |
| *keine (Testbedingung)* | Setting ohne sinnvollen Default bzw. fehlende Eingabe | – | 6 | Laufzeit | 5.5 |
| *keine (Testbedingung)* | braucht Zugangsdaten oder Internet | – | 2 | Laufzeit | 5.5 |
| *keine (App)* | Fehler in der Logik der App | – | 6 | Laufzeit | 5.6 |
| **gesamt** | | | **59** | | |

Zusätzlich, außerhalb des Scopes: **27 Shiny-Apps** erfüllen P1–P4, brauchen aber während des Laufs eine Person, die in der Oberfläche etwas einstellt. Ausführung ohne Interaktion ist also eine weitere Bedingung, die P1–P4 nicht abdecken.

Lesart:

- **Jede Anforderung wird verletzt** (P1: 10, P2: 21, P3: 8, P4: 3), zusammen bei 42 der 59 Apps, die nicht laufen. Die übrigen 17 liegen an der Testanordnung, an der App selbst oder an einer Grenze des Packagers.
- **Nur P2 ist auf Ebene der Plattform verletzt.** MoveApps kennt den Eingabetyp jeder App, legt ihn aber nicht dort ab, wo der Packager ihn lesen kann. Alle anderen Verletzungen gehen auf einzelne Apps zurück. Die Plattform sieht die Anforderung vor, prüft sie aber nicht: `jsonlite` akzeptiert ungültiges JSON, und nicht deklarierte Pakete fallen nicht auf, weil auf MoveApps andere vorinstalliert sind.
- **P4 gilt pro Version des Vertrags.** Eine App ist gegen eine bestimmte SDK-Version geschrieben, das Basis-Image bietet genau eine. Deshalb wird das Basis-Image auf einen Stand der Vorlage festgelegt und nur bewusst aktualisiert (`basis-image-build.md`).
- **Die Zuordnung ist vereinfacht:** Der `keyring`-Fall ließe sich auch P3 zuordnen, denn Systembibliotheken deklariert `appspec.json` nicht. Er ist hier als Grenze des Packagers geführt, weil der Bau aus dem Quellcode ohne `libsecret` auskommt.

**Lauf vom 03.11.2026** (Variante 2: Start der App über die CWL statt über `cwl-wrapper.sh`, Image `moveapps-r-base:r4.5.1-2`, Ergebnisse in `output/variante2/`): Die 131 Repositories, die in beiden Läufen vorkommen, enden alle im selben Status. Die Organisation hat sich seitdem geändert, es sind jetzt 91 R-Function-Apps:

- `ctmmMoveApp_modelselection` heißt jetzt `ctmm_modelselection`, weiterhin P2.
- Neu sind `ctmm_akdepop` und `ctmm_speeddistance` (beide P2) sowie `ctmm_overlap` (P1, ungültiges JSON).

Damit verletzen 45 der 62 Apps, die nicht laufen, eine der Anforderungen (P1: 11, P2: 23, P3: 8, P4: 3). Die übrigen 17 sind dieselben wie am 31.10.

---

## 6. Einordnung

- **Paketieren gelingt bei 87,5 %:** Alle restlichen Fehlschläge in dieser Stufe liegen an den Repositories: 10 ungültige `appspec.json`-Dateien und eine deklarierte Datei, die fehlt.
- **Bauen gelingt bei 79,5 %:** Die 7 Build-Fehler gehen auf Abhängigkeiten zurück, die nicht mehr verfügbar sind (4), und auf eine Systembibliothek, die für ein Binärpaket fehlt (3).
- **Laufen gelingt bei 33,0 %:** Die größte Gruppe der Fehlschläge (21 von 41) liegt am Eingabetyp. Die Apps erwarten `MoveStack` oder `telemetry`, getestet wurde einheitlich mit `move2`. Grenzen des Packagers im engeren Sinn sind nur die Dateien von Nutzern (Abschnitt 5.4) und die `keyring`-Bibliothek (5.2).

Rechnet man die Fälle heraus, für die das Repository verantwortlich ist (ungültige `appspec.json`, fehlende deklarierte Datei, Pakete nicht mehr auf CRAN, nicht deklarierte Abhängigkeiten, veraltetes SDK: 21 Apps), laufen 29 von 67 Apps (43,3 %). Der Rest scheitert überwiegend am Eingabetyp bzw. an den Testbedingungen.

## 7. Grenzen der Methode

- **Ein Datensatz für alle Apps:** Der Eingabetyp der Apps ist nicht bekannt (Abschnitt 5.3).
- **Nur Defaults:** Settings ohne Default bleiben `null`, es gibt keine Zugangsdaten und kein Netzwerk im Container.
- **Keine Dateien von Nutzern:** Der Packager kann sie nicht übergeben (Abschnitt 5.4). Eine App, deren Zweck eine solche Datei ist, lässt sich nicht ausführen. Apps mit optionaler Datei zählen als „läuft“, obwohl ihr Datei-Teil nicht ausgeführt wurde.
- **Erfolg ist technisch definiert:** Eine `output.rds` existiert. Ob ihr Inhalt fachlich stimmt, wird nicht geprüft.
- **Momentaufnahme:**
  - Die Repositories wurden auf dem jeweils aktuellen Commit des Default-Branches gemessen.
  - Die R-Pakete stammen aus dem P3M-Snapshot vom 30.10.2025.
  - Das Wrapper-Image ist `ghcr.io/distr0hopper/moveapps-r-wrapper:r4.5.1-1`.
- **Archivierte Repositories und Forks sind mitgezählt** (7 bzw. 4 der 88 Apps). Sie sind in `results.csv` markiert.

## 8. Ausblick

- **Dateien von Nutzern:** `USER_FILE` als `File?` in die CWL übernehmen und per `InitialWorkDirRequirement` unter `uploaded-app-files/<id>/` im Arbeitsverzeichnis bereitstellen. Das SDK liest die Pfade aus den Umgebungsvariablen `USER_APP_FILE_UPLOAD_DIR` und `USER_APP_FILE_FALLBACK_DIR`. `cwl-wrapper.sh` kann Uploads damit ins Arbeitsverzeichnis lenken, während die `providedAppFiles` im Image bleiben. Im Component Repository wäre das ein zusätzlicher Eingangs-Port. `LOCAL_FILE` ist abgekündigt und braucht keine Unterstützung. Voraussetzung ist ein neues Tag des Wrapper-Images, warum es bisher fehlt, steht in Abschnitt 5.4.
- **`src/app/` mitnehmen,** sobald eine App es nutzt. Es geht über denselben Mechanismus wie die Verzeichnisse aus `providedAppFiles` (Abschnitt 4, D).
- **Eingabetyp:** von der MoveApps-Plattform beziehen (er steht nicht in `appspec.json`), in der CWL als Format des Eingangs-Ports hinterlegen und in der Evaluation pro Typ einen passenden Datensatz verwenden.
- **`renv.lock` der Repositories auswerten** (62 von 88 Apps haben eine): Sie enthält exakte Versionen und auch GitHub-Quellen, z. B. `moveVis`. Ausgerechnet die alten Apps mit verschwundenen Abhängigkeiten haben aber meist keine.
- **Rückfall auf die Installation aus dem Quellcode,** wenn ein Binärpaket wegen fehlender Systembibliotheken nicht ladbar ist (Abschnitt 5.2).

## 9. Reproduktion

```bash
cd automated-packaging && source .venv/bin/activate   # Packager + cwltool
export GITHUB_TOKEN=ghp_...                           # ~5 API-Aufrufe pro App
python evaluation/evaluate_movestore.py --jobs 2      # alle 135 Repositories
python evaluation/evaluate_movestore.py --resume      # nach einem Abbruch fortsetzen
python evaluation/evaluate_movestore.py --only RemoveOutliers   # einzelne Apps
```

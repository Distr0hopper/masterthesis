# Was `appspec.json` über eine MoveApp aussagt und was nicht

Der Packager erzeugt die CWL einer App allein aus ihrer `appspec.json`, ihrer `RFunction.R` und den Dateien, die sie mitliefert. Was dort nicht steht, kann er nicht abbilden. Diese Notiz hält fest, wo diese Grenze verläuft und welche Folgen das für die Komponenten im Repository hat.

**Datenbasis:** die 77 paketierten R-Function-Apps der Evaluation (`evaluation-movestore.md`), jeweils am gemessenen Commit, davon 76 mit lesbarer `appspec.json`. Laufzeitbefunde stammen von den 29 Apps, die automatisch laufen. Das SDK ist `moveapps-sdk-r-package` 1.0.1 im Wrapper-Image, die Vorlage ist `movestore/Template_R_Function_App` (Stand 14.10.2026). Stand der Notiz: 02.11.2026.

---

## 1. Jede App hat dieselben Outputs

Die generierte CWL gibt jeder App dieselben Outputs, fest hinterlegt in `generate_cwl` (`automated-packaging/moveapps_cwl_packager/generators.py`):

| Output | Typ | Inhalt |
| --- | --- | --- |
| `output_rds` | `File` | Rückgabewert von `rFunction()`, gespeichert als RDS. Leer, wenn die App `NULL` zurückgibt (Abschnitt 3) |
| `artifacts` | `File[]` (`glob: artifacts/*`) | alles, was die App nach `APP_ARTIFACTS_DIR` schreibt (Abschnitt 4) |

Die Outputs sind für alle Apps gleich, weil die `appspec.json` nichts weiter über sie aussagt.

**`error_log` wurde am 02.11. gestrichen.** Der Port (`File?`, `glob: error.log`) konnte nie etwas liefern:

- Schlägt eine App fehl, schreibt `runMoveAppsApp()` die `error.log` und wirft den Fehler danach erneut (`stop(e)`).
- Der Container endet mit einem Fehlercode, cwltool meldet `permanentFail` und sammelt keine Outputs ein.
- Läuft die App erfolgreich, gibt es keine `error.log`.

Im Component Repository war das ein Ausgangs-Port, den man nie sinnvoll verbinden konnte. Die R-Fehlermeldung steht im Log von cwltool. Komponenten, die vor dem 02.11. paketiert wurden, behalten den Port bis zum nächsten Repackaging.

## 2. Was `appspec.json` beschreibt

Vorkommen der Schlüssel in den 76 lesbaren `appspec.json`-Dateien:

| Schlüssel | Apps | Was der Packager daraus macht |
| --- | ---: | --- |
| `dependencies` | 74 | R-Pakete im Image der App |
| `settings` | 73 | CWL-Inputs und `app-configuration.json` |
| `license`, `language`, `keywords`, `people` | 72 | Metadaten |
| `documentation` | 44 | – |
| `createsArtifacts` | 37 | – (Abschnitt 4) |
| `version` | 29 | – |
| `references` / `reference`, `funding` | 17 / 14 | – |
| `providedAppFiles` | 7 | mitgelieferte Dateien im Image (Korrektur D) |

**Nicht beschrieben** sind:

- der Eingabetyp (`move2`, `MoveStack`, `telemetry`, …),
- der Ausgabetyp,
- ob die Ausgabe `NULL` sein kann,
- welche Artefakte unter welchem Namen und in welchem Format entstehen,
- ob eine App Netzwerk oder Zugangsdaten braucht.

Bei den Movebank-Datenquellen deklariert die `appspec.json` nicht einmal die Settings für Zugangsdaten und Studie (`evaluation-movestore.md`, 5.5).

## 3. Ein- und Ausgabetyp, leere Ausgaben und „Ende der Kette“

**Typen stehen nur als Freitext in der README.** Die README-Vorlage des Templates fragt danach in den Abschnitten „Input type“ und „Output type“, ältere Fassungen nennen sie „Input data“ und „Output data“.

| Abschnitt in der README | `move2` | `MoveStack` | `telemetry` | Sonstiges | nur Platzhalter der Vorlage | fehlt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Eingabe | 38 | 20 | 3 | 2 | 4 | 10 |
| Ausgabe | 39 | 21 | 1 | 2 | 4 | 10 |

Bei 63 von 77 Apps lässt sich der Ausgabetyp also aus dem Freitext ablesen. Das ist ein brauchbarer Hinweis, aber kein maschinenlesbarer Vertrag:

- Die Formulierungen sind uneinheitlich, z. B. „moveStack in Movebank format (actually NULL)“ bei `return_null`.
- 14 Apps haben keinen Abschnitt oder nur den Platzhalter.

Der Eingabetyp ist die größte einzelne Fehlerursache der Evaluation (`evaluation-movestore.md`, 5.3). Ein Format pro Port aus diesem Freitext abzuleiten, wäre eine Heuristik.

**Ob eine App eine leere Ausgabe erzeugt, ist nirgends deklariert.**

- Gibt `rFunction()` `NULL` zurück, schreibt `storeRdsOutput()` eine leere Datei mit 0 Byte („for post-processing“). Mit den Default-Settings passiert das bei 2 der 29 laufenden Apps: `return_null` und `filter_by_duration`.
- Liest die nächste App eine solche Datei, bricht `readRdsInput()` bewusst ab: „The App has received invalid input! It cannot process NULL-input … [code 10]“. Das entspricht dem Verhalten auf MoveApps.
- Ob `NULL` herauskommt, hängt meist von den Daten und Settings ab, z. B. wenn ein Filter alle Ortungen entfernt. Es ist keine feste Eigenschaft der App. Nur einzelne READMEs beschreiben es im Abschnitt „Null or error handling“, etwa `Filter-last-x-locations` („returns NULL if this number is smaller than 1“) oder `move2_loc-to-moveStack`.

**Ein „Ende der Kette“ kennt das Modell von MoveApps nicht.** Jede R-Function-App gibt eine RDS-Datei weiter, auch reine Export-Apps. `write-shapefile` gibt ihre Eingabe unverändert zurück (`return(data)`). Das Shapefile bzw. GeoPackage ist nur ein Artefakt. Ob eine App sinnvollerweise am Ende eines Workflows steht, ist eine fachliche Entscheidung des Nutzers und nicht aus dem Repository ablesbar.

## 4. Artefakte: Inhalt nicht ablesbar, `createsArtifacts` unzuverlässig

**Die `appspec.json` kennt für Artefakte nur das Flag `createsArtifacts`.**

| `createsArtifacts` | Apps (von 76) |
| --- | ---: |
| `true` | 34 |
| `false` | 3 |
| fehlt | 39 |

**Das Flag stimmt nicht mit dem Verhalten überein.** Unter den 29 laufenden Apps:

| deklariert | Artefakte erzeugt | Apps |
| --- | --- | ---: |
| `true` | ja | 5 |
| `true` | nein | 3 (`Activity_Icarus_Sigfox`, `Convert-Times`, `wind_support`, vermutlich abhängig von Settings) |
| `false` | nein | 2 |
| fehlt | ja | 5 (`Filter-Day-or-Night`, `MorningRep_Overview`, `tag_diagnostics`, `plot_on_costum_basemap`, `write-shapefile`) |
| fehlt | nein | 14 |

Bei 8 von 29 Apps passt die Deklaration also nicht zum Lauf. Den `artifacts`-Port anhand des Flags wegzulassen, würde Artefakte verschlucken.

**Name, Format und Inhalt der Artefakte deklariert keine App.** Die README-Vorlage hat einen Abschnitt „Artefacts“, 66 von 77 Apps haben ihn, als Freitext. Ob ein Artefakt entsteht, hängt oft von Settings ab (`write-shapefile`: `pts`, `seg`, `lins`, `gpkg`).

**Folge:** Der Packager kann aus Artefakten keine benannten, typisierten Ports erzeugen. Für die Case Study musste der Port `lines_gpkg` deshalb von Hand ergänzt werden (`case-study.md`, 3.2). Vorschlag zur Lösung: `future-work.md`.

## 5. Was das für die Arbeit heißt

- **Die Grenze des automatischen Packagings ist die Beschreibung der App, nicht der Packager.** Alles, was `appspec.json` deklariert, bildet der Packager ab: Settings, Abhängigkeiten, mitgelieferte Dateien. Was eine App über ihre Daten aussagen müsste, damit sie sich typisiert verketten lässt, fehlt in der `appspec.json`. Das betrifft Ein- und Ausgabetyp, mögliche `NULL`-Ausgaben und Artefakte.
- **Ports bleiben grob:**
  - Zwischen MoveApps-Schritten gibt es nur das Format `rds`, und dessen Inhalt bleibt offen. Dass ein `MoveStack` an eine `move2`-App geht, merkt erst die Laufzeit.
  - Artefakte sind ein namenloses `File[]`.
  - Erst an einer Domänengrenze greift die Prüfung über die Ontologie, und auch nur, wenn dort jemand ein Format von Hand annotiert (`case-study.md`).
- **MoveApps löst das außerhalb der `appspec.json`.** Die Plattform kennt die Ein- und Ausgabetypen der Apps und reicht nur passende Daten weiter (`evaluation-movestore.md`, 5.3). Eine engere Anbindung an diese Information oder eine erweiterte `appspec.json` wäre die Voraussetzung für typisierte Ports. Den READMEs wäre sie nur als Heuristik zu entnehmen.
- **Die READMEs bleiben eine Quelle für Menschen.** Für 63 Apps lässt sich der Ausgabetyp dort nachlesen. Das hilft beim Annotieren von Hand, ersetzt aber keinen Vertrag.

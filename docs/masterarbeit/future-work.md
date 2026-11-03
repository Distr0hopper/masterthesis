# Future Work

Ideen, die im Rahmen der Arbeit bewusst nicht umgesetzt wurden. Pro Punkt: **Ausgangslage**, **Idee**, **was dafür zu lösen ist** und **woran man anknüpfen kann**.

---

## 1. GitHub-Repositories mit vorhandener CWL importieren

### Ausgangslage

- Der Packager verarbeitet nur MoveApps-R-Apps. Er braucht `RFunction.R` und `appspec.json` und **erzeugt** die CWL selbst. Jedes andere Repository lehnt er mit `NotAMoveAppsRepoError` ab (`automated-packaging/moveapps_cwl_packager/packager.py`).
- Viele EO-Workflows liegen aber schon als CWL auf GitHub, z. B.:
  - `dfg-sos/sympolis`: `Sympolis.cwl`, 15 Tools und Subworkflows unter `cwl/`, Jobs unter `jobs/`, Beispieldaten unter `data/input/`,
  - `dfg-sos/sda-workflow` und `DescartesResearch/fishnet` (`cwl/`).
- Heute kommen diese Tools nur über einen manuellen Upload ins Repository: einzeln als `.cwl` oder als Workflow-ZIP. Der Bezug zum Quell-Repository (URL, Commit) geht dabei verloren, und eine neue Version im Repo muss man wieder von Hand hochladen.

### Idee

Ein zweiter Importweg neben dem MoveApps-Packaging: Man gibt eine Repo-URL an, und die Plattform **übernimmt** die vorhandenen CWL-Dokumente, statt sie zu erzeugen.

1. Das Repository wird zu einem festen Commit geladen und nach `*.cwl` durchsucht.
2. Jedes Dokument wird nach seiner `class` eingeordnet: `CommandLineTool`/`ExpressionTool` werden Tools, `Workflow` wird ein Workflow (auch verschachtelt, z. B. `GraphConstruction.cwl` in Sympolis).
3. In einem Review-Schritt wählt der Nutzer aus, was übernommen wird, z. B. „nur `Sympolis.cwl` samt aller Schritte“ oder „nur die Fishnet-Tools“.
4. Die Komponenten bekommen Repo-URL und Commit-SHA wie die paketierten Tools. Eine neue Version entsteht dann aus einem neueren Commit, analog zu `repackage`.

### Was zu lösen ist

- **Herkunft und Vertrauen in Formate.** Das ist der wichtigste Unterschied zum Packaging. Die CWL ist hier von Menschen geschrieben. Ihre `eo:`-Formate und `sos:expectedGeometryType` sind also echte Zusicherungen des Autors und müssen **erhalten bleiben**. Für paketierte Tools gilt das Gegenteil: Dort verwirft `ComponentsService.parse_ports` alle Formate (Begründung in `case-study.md`, 3.2). Ein Import darf deshalb nicht als `AUTOMATED_PACKAGING` gespeichert werden. Er braucht eine eigene `ComponentSource`, etwa `GITHUB_IMPORT`: Die Formate gelten als vertrauenswürdig, die Versionen kommen aber trotzdem aus dem Repo, und manuelle Uploads auf die Lineage sind gesperrt.
- **Relative Referenzen.** `run: cwl/FishnetSplit.cwl` und `run: GraphConstructionTool.cwl` sind relativ zum jeweiligen Dokument aufzulösen. Dazu kommen Inline-`run:` (in `GraphComponents.cwl`, `SpatialClustering.cwl`), ausgelagerte Typdefinitionen (`ClusterWorkload.yaml`) und Dateien aus `InitialWorkDirRequirement`. Der ZIP-Upload für Workflows löst `run:` schon innerhalb des Archivs auf und meldet fehlende Referenzen (`missing_external_refs`). Ein Repository-Snapshot ließe sich genauso behandeln.
- **Duplikate über Repositories hinweg.** Dasselbe Fishnet-Binary ist zweimal beschrieben: als `fishnet/cwl/filter_shapefile.cwl` (Shapefile, ohne Formate) und als `sympolis/cwl/FishnetFilter.cwl` (GeoPackage, mit Formaten). Innerhalb eines Workflows kommt `FishnetFilter.cwl` zudem zweimal vor. Offen ist, ob das eine Komponente ist oder zwei. Das Step-Matching (SUGGESTED/CONFIRMED) könnte vorhandene Komponenten vorschlagen, statt neue anzulegen.
- **Unvollständig annotierte CWL.** Die Fishnet-CWLs haben ihre `format`-Angaben nur auskommentiert. Ein Import ergibt dort `unverified`-Kanten. Der Review-Schritt könnte, wie beim Packaging, manuelle Format-Labels anbieten.
- **Container.** Sympolis und Fishnet nutzen `dockerPull` auf öffentliche Images (`ghcr.io/...`). Das ist unkritisch. Ein `dockerFile`, das auf Dateien im Repo verweist, oder ein lokal gebautes Image wäre dagegen nicht ohne Weiteres reproduzierbar.
- **Jobs und Beispieldaten.** `jobs/*.yml` und `data/input/` könnten als Beispiel-Eingaben am Workflow hängen. Für die Komponenten selbst sind sie aber nicht nötig.
- **Versionierung.** Wann ändert sich eine Komponente? Ein neuer Commit, der nur die README ändert, sollte keine neue Version jedes Tools erzeugen. Nötig wäre ein Vergleich pro Dokument, ähnlich `already_packaged` beim Packaging.

### Woran man anknüpfen kann

| Baustein | Wo |
| --- | --- |
| GitHub-Client (Repo laden, Rate-Limits, Token) | `automated-packaging/moveapps_cwl_packager/github.py` |
| Review-Schritt vor dem Speichern | `ComponentsService.preview_package`, Frontend `PackageFromGitHubWizard.tsx` |
| Workflow-Upload aus einem Archiv inkl. `run:`-Auflösung und verschachtelten Workflows | `backend-python/app/application/service/workflows_service.py` |
| Repo-URL, Commit-SHA, `repackage`-Command | `Component.repo_commit_sha`, `ToolsService` (Command-Registry) |
| Herkunft eines Formats (Ontologie vs. manuelles Label) | `backend-python/app/domain/compatibility/format_label.py` |

### Nutzen

Damit wäre der Importweg für beide Domänen gleichwertig. MoveApps-Apps werden paketiert, EO-Tools importiert, und beide behalten ihre Verbindung zum Quell-Repository. Für die Case Study (`case-study.md`) hieße das: Ein künftiges `MaxLineLength` in einem SOS-Repository ließe sich direkt mit seinen Formaten übernehmen, statt von Hand hochgeladen zu werden.

---

## 2. Artefakt-Outputs von MoveApps-Apps deklarieren lassen

### Ausgangslage

- Eine MoveApps-App hat zwei Arten von Ergebnissen: das `move2`-Objekt für die nächste App (`output.rds`) und **Artefakte**, die sie nach `APP_ARTIFACTS_DIR` schreibt und die MoveApps dem Nutzer zum Download anbietet. Write-Shapefile ist eine reine Export-App: Sie gibt die Eingabe unverändert weiter (`return(data)`), und das Shapefile bzw. GeoPackage ist nur ein Artefakt.
- Der Packager bildet das generisch ab. `cwl-wrapper.sh` setzt `APP_ARTIFACTS_DIR=${CWL_WORKDIR}/artifacts/`, und `generate_cwl` (`automated-packaging/moveapps_cwl_packager/generators.py`) gibt jeder App fest dieselben zwei Outputs: `output_rds` und `artifacts` (`File[]`, `glob: artifacts/*`). Bis zum 02.11. gab es zusätzlich `error_log`. Der Port konnte nie etwas liefern und wurde gestrichen (`appspec-grenzen.md`, Abschnitt 1).
- `artifacts` ist für einen Folgeschritt nicht anschließbar. Es ist ein Array aller Artefakte ohne Format, ein Schritt mit `lines: File` kann nicht daran binden. Für die Case Study (`case-study.md`, 3.2) wurde deshalb die paketierte CWL von Hand ergänzt: ein Port `lines_gpkg` (`File?`, `glob: artifacts/*_lines.gpkg`, `format: eo:GeoPackage`, `sos:expectedGeometryType: LineString`), dazu andere Defaults. Danach wurde sie als neues Tool hochgeladen (`automated-packaging/generated/write-shapefile-lines/`).
- Diese Handarbeit hängt nicht am Quell-Repository. Ein `repackage` bei einem neuen Commit erzeugt wieder die generische CWL, und die Ergänzung ist verloren.
- Welche Artefakte eine App schreibt, steht nirgends maschinenlesbar. Die `appspec.json` von Write-Shapefile hat dafür kein Feld. Man findet es nur in der README unter „Artefacts“ (Freitext) und im R-Code, abhängig von den Einstellungen: `<file.name>_lines.gpkg` entsteht nur bei `lins=true` und `gpkg=true`.

### Idee

Die Beschreibung der Artefakt-Outputs kommt aus dem Repository selbst, bei Bedarf aus einem Fork der App. Der Packager setzt die Outputs dann beim Erzeugen der CWL automatisch richtig. „Fork packagen“ ersetzt damit „packagen, CWL herunterladen, von Hand ergänzen, neu hochladen“.

1. Im Fork kommt eine eigene Datei `cwl-outputs.json` in den Repo-Root:

   ```json
   {
     "outputs": [
       {
         "id": "lines_gpkg",
         "glob": "*_lines.gpkg",
         "format": "eo:GeoPackage",
         "optional": true,
         "doc": "One LINESTRING per track (EPSG:4326). Written when lins and gpkg are both set.",
         "sos:expectedGeometryType": "LineString"
       }
     ]
   }
   ```

2. Die Defaults, z. B. `lins`/`gpkg = true` und `pts = false`, werden im Fork über `defaultValue` in der `appspec.json` gesetzt. Das liest der Packager schon heute, dafür ist keine Erweiterung nötig.
3. Der Packager lädt `cwl-outputs.json` optional mit. Fehlt die Datei, bleibt alles wie bisher. Pro Eintrag erzeugt er einen typisierten Output neben den drei generischen.

Eine eigene Datei statt eines neuen Schlüssels in der `appspec.json`: Die `appspec.json` folgt dem MoveApps-Schema (`version: 1.2`), und ob MoveApps unbekannte Schlüssel toleriert, ist ungeklärt. Mit einer eigenen Datei bleibt der Fork sicher eine gültige MoveApps-App. `providedAppFiles` ging dagegen direkt über die `appspec.json`, weil es dort schon ein offizielles Feld ist.

### Was zu lösen ist

- **Formate aus dem Packager werden heute verworfen.** Das ist der wichtigste Punkt. `ComponentsService.parse_ports` setzt für `ComponentSource.AUTOMATED_PACKAGING` jedes `format` auf `None`, weil der Packager Formate schreibt, für die er nicht bürgen kann (`backend-python/app/application/service/components_service.py`). Ein `eo:GeoPackage` aus `cwl-outputs.json` käme also nicht an, und die Kante bliebe `unverified`. Dabei ist es eine echte Zusicherung des App-Autors, ähnlich wie bei einer importierten CWL (Punkt 1). Nötig ist eine Unterscheidung zwischen generierten und deklarierten Formaten: Ports, die aus `cwl-outputs.json` stammen, behalten ihr Format, alle anderen verlieren es wie bisher. Das ließe sich in der CWL selbst markieren, etwa mit einer eigenen Annotation am Port, oder über die Herkunft des Format-Labels (`format_label.py`).
- **Namespaces.** Verwendet ein Eintrag `eo:` oder `sos:`, braucht die CWL `$namespaces` und `$schemas` (`https://dfg-sos.github.io/ontologies/eo-formats.owl`). Sonst ist das Format nicht auflösbar, und das Backend findet keine Ontologie (`ontology_url_for`).
- **Pfade.** Der `glob` aus der Deklaration ist relativ zum Artefakt-Verzeichnis. Der Packager muss `artifacts/` voranstellen, damit die Datei auch dort gesucht wird, wohin der Wrapper sie schreibt.
- **Validierung.** IDs dürfen weder mit `output_rds`, `artifacts` noch mit den Input-IDs aus `settings` kollidieren. Nur bekannte Präfixe (`eo:`, `sos:`) sind erlaubt. Ein `glob` darf nicht aus dem Arbeitsverzeichnis herauszeigen.
- **Abhängigkeit von Einstellungen.** Ob ein Artefakt entsteht, hängt oft von Settings ab (`lins`, `gpkg`). Ein solcher Output muss `File?` sein. Ein Folgeschritt mit Pflicht-`File` meldet sonst die Warnung, die schon in der Case Study auftaucht (`lines_gpkg: File?` → `lines: File`).
- **Fork und Upstream.** Ein Fork übernimmt neue Commits des Originals nicht automatisch. Eine Alternative ohne Fork: dieselbe Deklaration beim Packaging-Aufruf mitgeben, z. B. als optionalen Upload im Wizard, und an der Lineage speichern. Dann bliebe das Original-Repository die Quelle, und `repackage` nähme die Deklaration jedes Mal mit.
- **Konvention.** `cwl-outputs.json` ist eine eigene Konvention, die MoveApps-Autoren nicht kennen. Langfristig gehörte die Information in die `appspec.json`, etwa als Liste der Artefakte mit Dateimuster und Format. Das müsste mit MoveApps abgestimmt werden.

### Woran man anknüpfen kann

| Baustein | Wo |
| --- | --- |
| Optionale Repo-Dateien laden (README), Commit-genau | `automated-packaging/moveapps_cwl_packager/github.py` (`fetch_repo`) |
| Vorbild für eine appspec-Erweiterung inkl. Tests | Commit `731072c` (`providedAppFiles`) |
| Feste Outputs, Erzeugung der CWL | `generate_cwl` in `automated-packaging/moveapps_cwl_packager/generators.py` |
| Artefakt-Verzeichnis im Container | `automated-packaging/cwl-wrapper.sh` (`APP_ARTIFACTS_DIR`) |
| Verwerfen der Formate paketierter Tools | `ComponentsService.parse_ports` |
| Handgeschriebene Zielvorlage | `automated-packaging/generated/write-shapefile-lines/write-shapefile-lines.cwl` |

### Nutzen

Die Brücke von der MoveApps-Welt zu den EO-Tools wäre dann kein händischer Einzelfall mehr. Was eine App über ihre Artefakte weiß, steht versioniert bei der App und wird bei jedem Packaging und Repackaging übernommen. Für die Case Study hieße das: `write-shapefile-lines` entstünde direkt aus einem Fork von `movestore/Write-Shapefile`, mit `lines_gpkg` als geprüfter `eo:GeoPackage`-Kante zu `max-line-length`.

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

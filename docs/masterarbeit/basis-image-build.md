# Wie das Basis-Image entsteht (`build-base-image.sh`)

Jede paketierte MoveApp läuft in einem eigenen Docker-Image, das auf einem gemeinsamen Basis-Image aufbaut. Diese Notiz hält fest, was `automated-packaging/build-base-image.sh` der Reihe nach tut und warum. Stand: 06.11.2026, Image `ghcr.io/distr0hopper/moveapps-r-base:r4.5.1-3`.

---

## Wozu ein gemeinsames Basis-Image

Alle MoveApps-R-Apps brauchen dieselbe große R-Umgebung: R, Geo-Bibliotheken und die Pakete der MoveApps-Vorlage, darunter das SDK-Paket `moveapps`. Sie zu installieren (`renv::restore()`) dauert viele Minuten. Deshalb passiert das einmal im Basis-Image, und jede App ergänzt darauf nur, was sie selbst braucht:

```
rocker/geospatial:4.5.1                ← R 4.5.1 + Geo-Systembibliotheken (Version aus dem Dockerfile des Templates)
 └─ moveapps-r-base:r4.5.1-3           ← Dockerfile.base, gebaut mit build-base-image.sh (einmal, für alle Apps)
     └─ <app>-Image                    ← dockerFile in der generierten .cwl (pro App):
                                         R-Pakete aus appspec.json, RFunction.R, providedAppFiles
```

Das Basis-Image enthält keinen eigenen Code. Wie die App gestartet wird, steht vollständig in der generierten CWL (`EnvVarRequirement` + `run.R`, das `moveapps::runMoveAppsApp()` aufruft).

## Beteiligte Dateien

| Datei | Rolle |
| --- | --- |
| `Dockerfile.base` | das Rezept: Basis `rocker/geospatial:${ROCKER_TAG}`, Nutzer `moveapps`, `renv::restore()`, Leserechte, Herkunft als `ENV`/`LABEL` |
| `build-base-image.sh` | stellt den Build-Kontext zusammen, prüft, baut und veröffentlicht |
| `renv.lock`, `renv/activate.R`, `renv/settings.dcf` | kommen aus `movestore/Template_R_Function_App`, nicht aus diesem Repository |
| `Dockerfile` des Templates | wird nur gelesen: Sein `FROM rocker/geospatial:X.Y.Z` gibt die rocker-Version vor. Gebaut wird mit `Dockerfile.base` |

Das Skript ist nötig, weil `Dockerfile.base` Dateien ins Image kopiert, die im Template-Repository auf GitHub liegen. `docker build` kopiert aber nur aus einem lokalen Build-Kontext.

## Ablauf

1. **Hinweis, wenn das Template weiter ist.** Vergleicht die festgelegte Template-Version `TEMPLATE_VERSION` (ein Release-Tag, z. B. `v4.0.0`) per `git ls-remote` mit dem neuesten Release-Tag des Templates. Gibt es ein neueres, meldet es das mit einem Link zu den Änderungen. Gebaut wird trotzdem `TEMPLATE_VERSION`.
2. **Build-Kontext anlegen.** Ein temporärer Ordner, der am Ende gelöscht wird.
3. **Template-Dateien holen.** `renv.lock`, `renv/activate.R` und `renv/settings.dcf` vom Tag `TEMPLATE_VERSION`. `renv.lock` legt alle R-Pakete mit exakter Version fest.
4. **rocker-Version holen und prüfen.** Liest `rocker/geospatial:X.Y.Z` aus dem `Dockerfile` des Templates am selben Tag und vergleicht es mit der R-Version in `renv.lock`. Weichen sie ab oder baut das Template nicht auf `rocker/geospatial`, bricht das Skript ab.
   *Mit `--check` endet es hier, ohne zu bauen.*
5. **Tag prüfen** (nur mit `--push`). Ist der Tag auf ghcr.io schon veröffentlicht, bricht das Skript ab. Das geschieht vor dem langen Build.
6. **Kontext vervollständigen.** Ein leeres `.Rprofile` anlegen (das Template hat keins, `Dockerfile.base` kopiert eins) und `Dockerfile.base` als `Dockerfile` hineinkopieren.
7. **Bauen.** `docker build --platform linux/amd64` mit `--build-arg ROCKER_TAG` (aus Schritt 4) und `TEMPLATE_VERSION`. Beide landen im Image als `MOVEAPPS_ROCKER_TAG`/`MOVEAPPS_TEMPLATE_VERSION` (Umgebungsvariablen, in R per `Sys.getenv()`) und als Labels (`docker inspect`). Der lange Schritt ist `renv::restore()`, das alle Pakete aus `renv.lock` installiert.
8. **Veröffentlichen** (nur mit `--push`). `docker push` nach ghcr.io. Das Package muss dort öffentlich sein, damit jeder die generierten CWL-Dateien bauen kann.
9. **Nächsten Schritt ausgeben.** Liest den Digest des veröffentlichten Images und gibt `DEFAULT_IMAGE = "<tag>@<digest>"` für `moveapps_cwl_packager/packager.py` aus.

```bash
bash build-base-image.sh --check                                                  # nur Schritte 1–4
bash build-base-image.sh                                                          # lokal: moveapps-r-base:latest
bash build-base-image.sh --tag ghcr.io/distr0hopper/moveapps-r-base:<tag> --push  # neue Version veröffentlichen
```

## Entwurfsentscheidungen

| Entscheidung | Begründung |
| --- | --- |
| **Ein gemeinsames Basis-Image** statt eines vollständigen Images pro App | Die R-Umgebung wird einmal installiert. Ein App-Image baut in der Evaluation in rund 6 s (Median) statt in Minuten, und alle Apps laufen in derselben Umgebung. |
| **Template-Version festgelegt** (`TEMPLATE_VERSION`, ein Release-Tag) statt immer `master` | Ein Tag des Basis-Images steht für genau eine R-Umgebung und lässt sich aus dem Repository wieder bauen. Mit `master` hinge die Umgebung vom Build-Datum ab. Ein Release-Tag statt eines Commits, weil er lesbar ist („gebaut aus Template v4.0.0“), Updates von Release zu Release gehen und die Release-Notes sagen, was sich ändert. |
| **Ein Update der R-Umgebung ist ein bewusster Schritt** | Es ändert das Verhalten aller Apps. Gemessen: Mit dem `master`-Stand vom 03.11.2026 (moveapps 1.0.1 → 1.2.0, move2 0.4.4 → 0.5.0) gab RemoveOutliers seine Spalten in anderer Reihenfolge aus, ohne jede Änderung an Packager oder App. |
| **rocker-Version aus dem Template** statt von Hand in `Dockerfile.base` | `TEMPLATE_VERSION` ist die einzige Stelle, die die R-Umgebung festlegt. Vorher stand die R-Version doppelt (`renv.lock` und `FROM` in `Dockerfile.base`) und musste von Hand nachgezogen werden. Das `ARG` hat bewusst keinen Default, sonst stünde sie wieder doppelt da. Ein `docker build` ohne das Skript scheitert deshalb, was ohnehin gilt, weil `renv.lock` erst vom Skript geholt wird. |
| **Dockerfile und `renv.lock` des Templates prüfen** | `renv.lock` ist für eine R-Version erstellt, restauriert unter einer anderen bauen Pakete womöglich nicht oder verhalten sich anders. Widerspricht sich das Template in einer Version, ist es keine eindeutige Quelle. |
| **Herkunft im Image** (`ENV` + `LABEL`) | Jedes Image sagt selbst, aus welcher Template-Version und welchem rocker-Image es gebaut ist, auch ohne Zugriff auf dieses Repository. Am Ende von `Dockerfile.base`, damit ein neuer Wert die Schicht von `renv::restore()` nicht ungültig macht. |
| **Basis-Image als `<tag>@<digest>`** statt nur über den Tag | Ein Tag ist ein verschiebbarer Zeiger, der Digest ist der Hash des Inhalts. Steht beides im `FROM`, baut Docker auf dem Digest und ignoriert den Tag. Der Tag bleibt nur als lesbares Label (welche R-Umgebung?). Eine veröffentlichte CWL baut so immer auf exakt demselben Image, auch wenn der Tag überschrieben oder gelöscht wird. |
| **Veröffentlichte Tags werden trotzdem nie überschrieben** | Der Digest schützt die CWL-Dateien, das Label soll aber auch für Menschen eindeutig bleiben: Ein Tag steht für genau eine R-Umgebung (Schritt 5 prüft das). |
| **Template über seinen Release-Tag** | Die Dateien des Templates holt nur das Skript, und nur beim Bau eines neuen Basis-Images. Veröffentlichte CWL-Dateien hängen davon nicht ab. Für den Tag verlassen wir uns auf die Konvention, dass movestore Release-Tags nicht verschiebt. |
| **`linux/amd64`** | Die Zielumgebung sind Linux-Server und HPC-Systeme. Auf Apple Silicon wird emuliert, deshalb dauert der Build dort lange. |

## Ablauf eines Updates der R-Umgebung

1. `TEMPLATE_VERSION` auf den neuen Release-Tag des Templates setzen. R- und rocker-Version folgen daraus, `bash build-base-image.sh --check` zeigt sie an.
2. Bauen und unter neuem Tag veröffentlichen, z. B. `moveapps-r-base:r4.6.1-1`.
3. Die Evaluation laufen lassen (`evaluation/movestore/evaluate_movestore.py --default-image <neuer Tag>`) und mit dem vorherigen Lauf vergleichen.
4. `DEFAULT_IMAGE` auf das ausgegebene `<tag>@<digest>` setzen. Bereits paketierte Tools behalten ihr altes Image.

## Versionen

| Tag | Digest | Template | Inhalt |
| --- | --- | --- | --- |
| `moveapps-r-wrapper:r4.5.1-1` | `sha256:7feb6be9…5ef33ab1` | Commit `9e0fe74` (Inhalt wie `v4.0.0`, moveapps 1.0.1) | R-Umgebung + Startdateien der Vorlage (`sdk.R`, `start-process.sh`) + `cwl-wrapper.sh` |
| `moveapps-r-base:r4.5.1-2` | `sha256:bf6ac1ee…3f11565` | Commit `9e0fe74` (Inhalt wie `v4.0.0`, moveapps 1.0.1) | nur die R-Umgebung. Gleiche Pakete wie `r4.5.1-1`, der Start der App steht jetzt in der CWL |
| `moveapps-r-base:r4.5.1-3` | `sha256:fabf5d09…6002fe48` | `v4.0.0` (moveapps 1.0.1) | gleiche R-Umgebung wie `r4.5.1-2`. Neu: rocker-Version aus dem Template und die Herkunft im Image (`MOVEAPPS_TEMPLATE_VERSION`, `MOVEAPPS_ROCKER_TAG`, als `ENV` und `LABEL`) |

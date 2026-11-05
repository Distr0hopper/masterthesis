# Wie das Basis-Image entsteht (`build-base-image.sh`)

Jede paketierte MoveApp läuft in einem eigenen Docker-Image, das auf einem gemeinsamen Basis-Image aufbaut. Diese Notiz hält fest, was `automated-packaging/build-base-image.sh` der Reihe nach tut und warum. Stand: 03.11.2026, Image `ghcr.io/distr0hopper/moveapps-r-base:r4.5.1-2`.

---

## Wozu ein gemeinsames Basis-Image

Alle MoveApps-R-Apps brauchen dieselbe große R-Umgebung: R, Geo-Bibliotheken und die Pakete der MoveApps-Vorlage, darunter das SDK-Paket `moveapps`. Sie zu installieren (`renv::restore()`) dauert viele Minuten. Deshalb passiert das einmal im Basis-Image, und jede App ergänzt darauf nur, was sie selbst braucht:

```
rocker/geospatial:4.5.1                ← R 4.5.1 + Geo-Systembibliotheken
 └─ moveapps-r-base:r4.5.1-2           ← Dockerfile.base, gebaut mit build-base-image.sh (einmal, für alle Apps)
     └─ <app>-Image                    ← dockerFile in der generierten .cwl (pro App):
                                         R-Pakete aus appspec.json, RFunction.R, providedAppFiles
```

Das Basis-Image enthält keinen eigenen Code. Wie die App gestartet wird, steht vollständig in der generierten CWL (`EnvVarRequirement` + `run.R`, das `moveapps::runMoveAppsApp()` aufruft).

## Beteiligte Dateien

| Datei | Rolle |
| --- | --- |
| `Dockerfile.base` | das Rezept: Basis `rocker/geospatial`, Nutzer `moveapps`, `renv::restore()`, Leserechte |
| `build-base-image.sh` | stellt den Build-Kontext zusammen, prüft, baut und veröffentlicht |
| `renv.lock`, `renv/activate.R`, `renv/settings.dcf` | kommen aus `movestore/Template_R_Function_App`, nicht aus diesem Repository |

Das Skript ist nötig, weil `Dockerfile.base` Dateien ins Image kopiert, die im Template-Repository auf GitHub liegen. `docker build` kopiert aber nur aus einem lokalen Build-Kontext.

## Ablauf

1. **Hinweis, wenn das Template weiter ist.** Vergleicht den festgelegten Template-Commit `TEMPLATE_REF` per `git ls-remote` mit dem `master` des Templates. Ist `master` neuer, meldet es das mit einem Link zu den Änderungen. Gebaut wird trotzdem `TEMPLATE_REF`.
2. **Build-Kontext anlegen.** Ein temporärer Ordner, der am Ende gelöscht wird.
3. **Template-Dateien holen.** `renv.lock`, `renv/activate.R` und `renv/settings.dcf` vom Commit `TEMPLATE_REF`. `renv.lock` legt alle R-Pakete mit exakter Version fest.
4. **R-Version prüfen.** Liest die R-Version aus `renv.lock` und vergleicht sie mit `rocker/geospatial:X.Y.Z` in `Dockerfile.base`. Weichen sie ab, bricht das Skript ab.
   *Mit `--check` endet es hier, ohne zu bauen.*
5. **Tag prüfen** (nur mit `--push`). Ist der Tag auf ghcr.io schon veröffentlicht, bricht das Skript ab. Das geschieht vor dem langen Build.
6. **Kontext vervollständigen.** Ein leeres `.Rprofile` anlegen (das Template hat keins, `Dockerfile.base` kopiert eins) und `Dockerfile.base` als `Dockerfile` hineinkopieren.
7. **Bauen.** `docker build --platform linux/amd64`. Der lange Schritt ist `renv::restore()`, das alle Pakete aus `renv.lock` installiert.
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
| **Template-Commit festgelegt** (`TEMPLATE_REF`) statt immer `master` | Ein Tag steht für genau eine R-Umgebung und lässt sich aus dem Repository wieder bauen. Mit `master` hinge die Umgebung vom Build-Datum ab. |
| **Ein Update der R-Umgebung ist ein bewusster Schritt** | Es ändert das Verhalten aller Apps. Gemessen: Mit dem `master`-Stand vom 03.11.2026 (moveapps 1.0.1 → 1.2.0, move2 0.4.4 → 0.5.0) gab RemoveOutliers seine Spalten in anderer Reihenfolge aus, ohne jede Änderung an Packager oder App. |
| **R-Version prüfen** | `renv.lock` ist für eine R-Version erstellt. Das Template-`master` verlangt seit 09/2026 R 4.6.1, `Dockerfile.base` baut auf R 4.5.1. Ohne den Check wäre das stillschweigend auseinandergelaufen. |
| **Referenz als `<tag>@<digest>`** statt nur über den Tag | Ein Tag ist ein verschiebbarer Zeiger, der Digest ist der Hash des Inhalts. Steht beides im `FROM`, baut Docker auf dem Digest und ignoriert den Tag. Der Tag bleibt nur als lesbares Label (welche R-Umgebung?). Eine veröffentlichte CWL baut so immer auf exakt demselben Image, auch wenn der Tag überschrieben oder gelöscht wird. |
| **Veröffentlichte Tags werden trotzdem nie überschrieben** | Der Digest schützt die CWL-Dateien, das Label soll aber auch für Menschen eindeutig bleiben: Ein Tag steht für genau eine R-Umgebung. |
| **`linux/amd64`** | Die Zielumgebung sind Linux-Server und HPC-Systeme. Auf Apple Silicon wird emuliert, deshalb dauert der Build dort lange. |

## Ablauf eines Updates der R-Umgebung

1. `TEMPLATE_REF` auf den neuen Template-Commit setzen und die `rocker/geospatial`-Version in `Dockerfile.base` an die R-Version in dessen `renv.lock` angleichen.
2. Bauen und unter neuem Tag veröffentlichen, z. B. `moveapps-r-base:r4.6.1-1`.
3. Die Evaluation laufen lassen (`evaluation/evaluate_movestore.py --default-image <neuer Tag>`) und mit dem vorherigen Lauf vergleichen.
4. `DEFAULT_IMAGE` auf das ausgegebene `<tag>@<digest>` setzen. Bereits paketierte Tools behalten ihr altes Image.

## Versionen

| Tag | Digest | Template-Commit | Inhalt |
| --- | --- | --- | --- |
| `moveapps-r-wrapper:r4.5.1-1` | `sha256:7feb6be9…5ef33ab1` | `9e0fe74` (moveapps 1.0.1) | R-Umgebung + Startdateien der Vorlage (`sdk.R`, `start-process.sh`) + `cwl-wrapper.sh` |
| `moveapps-r-base:r4.5.1-2` | `sha256:bf6ac1ee…3f11565` | `9e0fe74` (moveapps 1.0.1) | nur die R-Umgebung. Gleiche Pakete wie `r4.5.1-1`, der Start der App steht jetzt in der CWL |

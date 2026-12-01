# MoveApps CWL Packager

Automatically packages MoveApps R apps from GitHub as CWL v1.2 `CommandLineTool` descriptors, ready to run locally with `cwltool`.

---

## How it works — big picture

Running a MoveApps R app via CWL requires three things:

1. A **Docker image** with the full R environment and the app's code
2. A **CWL descriptor** (`.cwl`) that tells cwltool how to invoke the image
3. An **inputs file** (`inputs.yaml`) that provides the concrete parameter values for one run.

One input file for testing can be found in `/input-files/` — copy this to app folder and edit path in `inputs.yaml`.

This framework automates producing all three. The core idea is a two-layer Docker setup:

```
ghcr.io/distr0hopper/moveapps-r-base:<tag>         ← shared base, built with build-base-image.sh, public on ghcr.io
       │
       └── <app-name>:latest                        ← per-app image, built from the CWL's dockerFile
```

The shared default image contains everything that is identical across all apps: the R environment of the MoveApps template, including the `moveapps` SDK package, and no code of its own. The per-app image adds what differs between apps: `RFunction.R`, the R packages from `appspec.json`, and the files the app bundles via `providedAppFiles` (each `{settingId, from}`, a file or a directory, placed where the SDK's `getAuxiliaryFilePath()` falls back to: `data/auxiliary/user-files/provided-app-files/<settingId>/`). A `from` that names nothing in the repository fails the packaging. Files a user uploads (`USER_FILE`, and the deprecated `LOCAL_FILE`) are not supported: the setting stays a CWL input, so the app gets `null` for it as without an upload, and its `doc` says it is not supported.

Settings and their defaults come from `appspec.json` only. `app-configuration.json` is optional in a MoveApps repo and is not read: at runtime the CWL writes the app's configuration from the job's inputs. A setting without a `defaultValue` gets no CWL `default`, and `inputs.yaml` leaves it `null` with a comment saying so, instead of a made-up value.

Generated CWL files are portable and reproducible: the base image is public and referenced as `<tag>@<digest>` (`DEFAULT_IMAGE` in `packager.py`): Docker builds on the digest and ignores the tag, which stays only as a readable label, so even a re-pushed or deleted tag cannot change the base of a published CWL, and the app files are fetched from the packaged commit SHA, not the branch. A machine with Docker and cwltool needs nothing else. The per-app R packages from `appspec.json` come from the repository the default image pins (rocker's dated P3M snapshot, Linux binaries); if one cannot be installed, the image build fails and names it.

---

## File overview

### Repo-level files (run once)

| File                     | Purpose                                             |
| ------------------------ | --------------------------------------------------- |
| `build-base-image.sh`           | Builds (and with `--push` publishes) the shared default image |
| `Dockerfile.base`         | Defines that image                                  |
| `moveapps_cwl_packager/` | Python CLI + HTTP service that generate per-app artifacts |
| `Dockerfile`             | Image for the packaging service (not the R default image) |

### Generated per-app files (one folder per app)

| File                     | Purpose                                                                  |
| ------------------------ | ------------------------------------------------------------------------ |
| `Dockerfile`             | Extends the default image with this app's files                          |
| `build.sh`               | Runs `docker build` for this app                                         |
| `<app>.cwl`              | CWL CommandLineTool descriptor                                           |
| `inputs.yaml`            | Parameter values for one run, from the appspec defaults — **edit this before running**; settings without a default are `null` |
| `RFunction.R`            | The app's R code, fetched from GitHub                                    |

---

## The shared default image in detail

`Dockerfile.base` builds the image in these layers (top to bottom = slow to fast):

1. **`rocker/geospatial:<version>`** — Ubuntu + R + geospatial system libraries; the version is the template's (`FROM` in its `Dockerfile` at `TEMPLATE_VERSION`, passed in as `ROCKER_TAG`), currently 4.5.1
2. **Create `moveapps` user** — non-root user that runs the app
3. **`renv::restore()`** — restores all R packages from `movestore/Template_R_Function_App`'s `renv.lock` (the slow step, ~minutes)
4. **Provenance** — `MOVEAPPS_ROCKER_TAG` and `MOVEAPPS_TEMPLATE_VERSION` as environment variables (readable from R with `Sys.getenv()`) and as labels (`docker inspect`)
The template's start files (`sdk.R`, `start-process.sh`) are not in the image: they are meant for local development (they load a `.env` file and install the SDK package from GitHub, which fails under cwltool's `--net=none`). The generated CWL takes their place.

### How the CWL starts the app

The `moveapps` SDK package reads everything it needs from environment variables, so the CWL itself provides the runtime MoveApps would, with standard CWL requirements and no script in the image:

1. **`EnvVarRequirement`** sets the SDK's runtime contract: `SOURCE_FILE` (the input RDS), `OUTPUT_FILE`, `ERROR_FILE`, `APP_ARTIFACTS_DIR` (all in `$(runtime.outdir)`), `CONFIGURATION`, `USER_APP_FILE_HOME_DIR` (where the per-app image puts the `providedAppFiles`), `PRINT_CONFIGURATION`, `LOG_LEVEL_SDK`
2. **`InitialWorkDirRequirement`** writes `app-configuration.json` from the job's inputs and a five-line `run.R`
3. **`baseCommand: [Rscript, run.R]`**: `run.R` loads the SDK, creates the artifacts directory, sources `RFunction.R` and calls `moveapps::runMoveAppsApp()`, the SDK's own entry point, which reads configuration and input, calls `rFunction()` and stores the result

So neither the app nor the SDK package is changed; only the template's start script is replaced.

---

## How parameters flow from inputs.yaml into R

```
appspec.json (on GitHub)
    └── settings[].id          ← becomes the CWL input name AND the JSON key
            │
            ▼
        inputs.yaml            ← user provides values here
            │
            ▼
   CWL JS expression           ← writes app-configuration.json at runtime
   (InitialWorkDirRequirement)    {"maxspeed": 20.0, "MBremove": true, ...}
            │
            ▼
  moveapps::runMoveAppsApp()   ← reads app-configuration.json (via $CONFIGURATION)
            │
            ▼
    do.call(rFunction, config) ← named args match rFunction parameters
```

The CWL parameter names come directly from `appspec.json`'s `settings[].id` fields, which for MoveApps apps are identical to the `rFunction` argument names. This means the JSON written at runtime has the correct keys for R without any name mapping.

---

## Setup

### 1. Install the CLI

```bash
cd automated-packaging
pip install -e .
```

### 2. The shared default image

Packaging needs no local build: the default base image is published on ghcr.io (`DEFAULT_IMAGE` in `packager.py`). It was called `moveapps-r-wrapper` up to `r4.5.1-1`, which still contained the removed `cwl-wrapper.sh`; CWL files packaged with it keep referencing it.

Rebuild only if `TEMPLATE_VERSION` or `Dockerfile.base` changes. `build-base-image.sh` fetches the template R environment from `movestore/Template_R_Function_App` at a release tag (`TEMPLATE_VERSION`, currently `v4.0.0`: same renv files and Dockerfile as commit `9e0fe74`, which `r4.5.1-1` and `r4.5.1-2` were built from) and builds the image; moving `TEMPLATE_VERSION` changes the R packages of every app and needs a new tag; this takes a long time due to `renv::restore()` (much longer on Apple Silicon, where amd64 is emulated). To publish a new version, push it under a new tag and bump `DEFAULT_IMAGE` to the `<tag>@<digest>` the script prints. Never re-push an existing tag: CWL files that were already published reference it, and their content must not change.

```bash
bash build-base-image.sh --tag ghcr.io/distr0hopper/moveapps-r-base:r4.5.1-3 --push
```

For a local experiment, `bash build-base-image.sh` builds `moveapps-r-base:latest`; pass it with `--default-image`.

Before building, `build-base-image.sh` checks the template (`bash build-base-image.sh --check` runs only these checks):

- it notes when the template has a newer release than `TEMPLATE_VERSION`, with a link to the changes; the build still uses `TEMPLATE_VERSION`
- it reads the `rocker/geospatial` version from the template's `Dockerfile` and fails when it is not the R version of the template's `renv.lock`, or when the template does not build on `rocker/geospatial`

Updating the R environment is a deliberate step, since it can change the behaviour of every packaged app:

1. set `TEMPLATE_VERSION` to the new release tag of the template; the R and rocker version follow from it
2. build and push a new tag, e.g. `moveapps-r-base:r4.6.1-1`
3. run the evaluation (`../evaluation/movestore/evaluate_movestore.py --default-image <new tag>`) and compare it with the previous run
4. bump `DEFAULT_IMAGE` to the printed `<tag>@<digest>`; tools packaged before keep their image

---

## Packaging an app

```bash
moveapps-cwl-package <github-repo-url> [options]
```

### Options

| Flag                         | Default                     | Description                                                        |
| ---------------------------- | --------------------------- | ------------------------------------------------------------------ |
| `--output-dir PATH`          | `./<repo-name>/`            | Where to write generated files                                     |
| `--default-image IMAGE`      | ghcr.io image pinned by digest | Base image to extend                                               |
| `--dry-run`                  | —                           | Print generated files without writing anything                     |
| `--github-token TOKEN`       | `$GITHUB_TOKEN`             | GitHub PAT (also read from env)                                    |

### Example

```bash
moveapps-cwl-package https://github.com/movestore/RemoveOutliers \
    --output-dir RemoveOutliers
```

---

## Packaging service (HTTP)

The backend doesn't run the CLI; it calls the same logic (`packager.package_repo`) through a small FastAPI service. Start it from the repo root:

```bash
cp .env.example .env          # optional GITHUB_TOKEN
docker compose up -d --build packaging-service
curl localhost:8002/health    # {"status":"ok"}
```

### `POST /api/v1/package`

```bash
curl -X POST localhost:8002/api/v1/package \
    -H 'Content-Type: application/json' \
    -d '{"repoUrl": "https://github.com/movestore/RemoveOutliers"}'
```

Response `200`:

```json
{ "repoName": "RemoveOutliers", "cwl": "...",
  "commitSha": "…", "description": "…", "author": "…" }
```

| Status | When                                                                       |
| ------ | -------------------------------------------------------------------------- |
| `422`  | Not a GitHub repo URL, repo not found, or not a valid MoveApps R app      |
| `502`  | GitHub unreachable or refused the request (e.g. rate limit — set a token) |

Errors are `{"detail": "<reason>"}`. Environment: `GITHUB_TOKEN`, `DEFAULT_IMAGE` (empty = `DEFAULT_IMAGE`).

Run locally without Docker: `pip install -e ".[service]"` then `uvicorn moveapps_cwl_packager.service:app --port 8002`. Tests: `pip install -e ".[service,dev]" && pytest`.

---

## Building and running an app

```bash
# 1. Build the app-specific Docker image
cd RemoveOutliers
bash build.sh

# 2. Edit inputs.yaml — update the input_rds path to your actual file
#    and set every parameter left null (no default in appspec.json)

# 3. Run
cwltool RemoveOutliers.cwl inputs.yaml
```

### Outputs

| File          | Description                                        |
| ------------- | -------------------------------------------------- |
| `output.rds`  | Processed move2/MoveStack object; empty (0 bytes) when the app returns `NULL` |
| `artifacts/*` | Any plot or data files written by the app          |

If the app fails, the SDK writes the R error to `error.log` and fails the step, so cwltool collects no outputs; the error is in cwltool's log. That is why the CWL has no `error_log` output.

---

## Evaluation against all movestore apps

`../evaluation/movestore/evaluate_movestore.py` runs every repository of [github.com/movestore](https://github.com/orgs/movestore/repositories) through classify → package → build → run (`cwltool` on `input-files/input1.rds`, every setting at its default) and writes `results.jsonl`, `results.csv`, `summary.md` and per-app logs to `../evaluation/movestore/output/`. Templates, Shiny apps, Python apps and repositories without an app are counted but not packaged. It sits with the other experiments of the thesis but runs with this package's Python. Method, statuses and the procedure of the thesis run: `../evaluation/movestore/README.md`; the thesis run itself: `../evaluation/movestore/results/`.

```bash
# from the repo root
export GITHUB_TOKEN=ghp_...                     # ~5 API calls per app
automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py            # full run, about half an hour
automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py --resume   # continue an interrupted run
```

---

## GitHub token

Set `GITHUB_TOKEN` to avoid rate limits or to access private repos:

```bash
export GITHUB_TOKEN=ghp_...
```

---

## Troubleshooting

**Platform warning on Apple Silicon** — expected, the images are `linux/amd64`:

```
WARNING: The requested image's platform (linux/amd64) does not match the detected host platform (linux/arm64/v8)
```

**Parameters are all NULL** — the CWL file and `inputs.yaml` must come from the same `moveapps-cwl-package` run. If you regenerate one without the other, the input names will mismatch. Regenerate both together and rebuild the image.

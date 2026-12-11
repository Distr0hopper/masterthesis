# Fault injection

This folder holds everything needed to repeat the fault injection of the thesis. It feeds deliberately faulty workflows in through the API and records **when** the repository catches the fault (connect, sync, export, publish …) and **how** (*block*, *mark*, *warn*). For comparison it checks the same workflow with `cwltool`: does the fault show at `--validate`, only at run time, or not at all?

The cases and the expectations fixed beforehand are in `CASES.md`. The basis is the error catalog of the thesis (`tab:error-catalog`, Section 4.8), extended by cases outside the catalog.

## Layout

```
inject.py              entry point: runs the cases, writes results/<run>/
lib/api.py             repository: account, test components, canvas, connect/validate/export/sync, import
lib/cwl.py             cwltool: build, check and run the reference workflow
cases/<group>.py       the cases of one group of CASES.md (port, canvas, graph, ingestion, lifecycle, outside)
components/*.cwl       test components
seed_components.py     uploads the test components
ipv4/sitecustomize.py  makes cwltool use IPv4 only (see notes)
l9-window.override.yml short unpublish window, for L9 only
```

All groups run through one entry point, so that a run is one data set and one `results.json`. The order is in `GROUPS` in `inject.py`. It is not arbitrary, because later groups publish and deprecate components. Standard library only. Login goes through Mailhog as in `evaluation/benchmark/seed_users.py`.

## The scripts

| Script | Purpose |
| --- | --- |
| `seed_components.py` | uploads the test components as tools of the account `fault-injection@example.org` (domain `earth_observation`, as drafts) and prints which ports and formats the repository read. `--only <name>` uploads a single one, `--publish` publishes them |
| `inject.py` | runs the cases as account A (`fault-injection@example.org`). Cases that need something foreign (e.g. C3c, another user's draft) also log in account B (`fault-injection-b@example.org`). Both accounts come into existence at their first login. `--group <group>` and `--case <id>` select (both can be given more than once), without them everything runs. `--outage` adds P6 and stops the local Format Service for a while. `--window <s>` adds L9 and must match the instance's `UNPUBLISH_WINDOW_SECONDS` (see notes) |

For each canvas case `inject.py` does the following, all through the API:

| Step | Call | Records |
| --- | --- | --- |
| create draft | `POST /workflow-drafts` | canvas in the builder's JSON format (opens there too) |
| connect | `POST /compatibility` | *compatible* / *incompatible* / *unverified* and reason, as when drawing an edge |
| validate | `GET /workflow-drafts/{id}/validation` | problems, blocking or warning |
| export | `GET /workflow-drafts/{id}/export` | 200 with archive or 400 with message |
| sync | `POST /workflow-drafts/{id}/sync` | 201 or 400 with message |
| cwltool | `lib/cwl.py` | the same workflow in plain CWL (`reference/`) and, if exported, the archive (`exported/`): `--validate`, then a run |

The two cwltool sides have different roles:

- **`reference/`** is the workflow as someone writes and calls it correctly by hand: workflow inputs with type and `secondaryFiles` as on the port, job file `job.json` with placeholder files including `format` and side files. If the reference fails, the case is the cause, not the call.
- **`exported/`** is the system's archive. Its job file is filled in only the way its comment says (`job-filled.yaml`: replace the placeholder paths, set the settings, nothing else). The side files the component declares are put next to each placeholder file, as with real data. Whether the runner picks them up is up to the exported workflow. So the run shows what job file and workflow forget.

Cases without a canvas (e.g. P7, binding) import a workflow (`POST /workflows`) and send the respective command. The lifecycle cases send sequences of commands (`POST /components/{id}/commands`, binding, deleting) and record each one in `steps`, the preparing ones too. If a preparing step fails, the case is invalid, not a finding. What a case does exactly is in the docstring of its function in `cases/`.

## Test components

22 tools in `components/`. They process nothing, they only declare the port and format a case needs, and they run without a container (`sh`, `echo`, `wc`, `cp`).

| Component | Ports | Cases |
| --- | --- | --- |
| `produce-geotiff`, `produce-cog`, `produce-vector`, `produce-geojson` | one output `File` with `eo:GeoTIFF`, `eo:COG`, `eo:Vector`, `eo:GeoJSON` | Port |
| `produce-geotiff-list` | one output `File[]`, `eo:GeoTIFF` | P1 |
| `consume-raster`, `consume-shapefile`, `consume-geopackage`, `consume-geojson` | one input `File` with `eo:Raster`, `eo:Shapefile`, `eo:GeoPackage`, `eo:GeoJSON` | Port |
| `consume-any` | one input `File` without format | P4 |
| `produce-any` | one output `File` without format, like a packaged MoveApps application | P4b |
| `consume-bam` | one input `File` with `edam:format_2572` (another ontology) | P5 |
| `pass-geotiff` | input and output `eo:GeoTIFF` | C2 (cycle) |
| `produce-shapefile-as-geotiff` | output named `geotiff`, but `eo:Shapefile` | P7: when binding, the backend compares with the step's previous component by port name |
| `produce-string`, `consume-int` | one output `string` and one input `int`, no data ports | X1 |
| `produce-optional-geotiff` | one output `File?`, `eo:GeoTIFF`, never writes anything | X2 |
| `produce-dotted` | one output named `loc.err`, `eo:GeoTIFF` | X4 |
| `consume-raster-threshold` | input `raster` (`eo:Raster`) and `threshold` (`int`, no default) | X5 |
| `produce-geotiff-v10` | like `produce-geotiff`, but `cwlVersion: v1.0` | X7 |
| `consume-geotiff-aux` | one input `eo:GeoTIFF` with `secondaryFiles: [.aux.xml]` | X9 |
| `produce-string-js` | like `produce-string`, with JavaScript in `outputEval` | X10: the case uploads it itself, so `inject.py` does not expect it in the account. Needs Node.js in the backend image |

The EO components point in `$schemas` to the fixed version **1.1.0** of the SOS EO formats ontology (`https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl`). The backend maps it to the same ontology as the mutable URL (`format_service/ontology.py`). The Format Service always queries the mutable URL.

## Procedure

Prerequisite: a running instance (`docker compose up`), backend on `:8000`, Mailhog on `:8025`, cwltool in `backend-python/.venv`.

```bash
# 1. fresh data set, then upload the test components
python3 evaluation/fault-injection/seed_components.py

# 2. all cases, with P6 (stops the local Format Service for a while)
python3 evaluation/fault-injection/inject.py --outage

# single cases, e.g. to try something out
python3 evaluation/fault-injection/inject.py --group port --case P2
```

Another instance is chosen with `--api` and `--mailhog`. `--outage` works only locally, because it stops the container through `docker compose`.

## Result folders

```
results/<YYYYMMDD-hhmmss>/          one folder per run (not versioned)
├── results.json                    all answers per case: source of the analysis
└── <case>/                         per canvas case
    ├── reference/                  the case in plain CWL, with copies of the components
    │   ├── workflow.cwl            relative paths, runs on its own
    │   ├── job.json, inputs/       correct job file with placeholder files, if the workflow has inputs
    │   ├── validate.log, run.log   cwltool's output (run only if validate is valid)
    │   └── out/
    ├── export.zip                  only if the export went through
    └── exported/                   the unpacked archive, with job-filled.yaml, inputs/, validate.log, run.log, out/
```

`results.json` holds per case `connect` (status, reason, duration), `validation.problems` (type, `blocking`), HTTP status and message of `export`, `sync`, `import` or `assign`, and exit code and last message of cwltool (0 = valid or ran through). For an export it also holds the generated job file (`inputsYaml`) and the filled one (`filledJob`). The `.log` files are the evidence to cite. `out/` and the unpacked archives are only for tracing things back.

## Notes on repeating

- **Fresh data set.** Every run creates drafts, workflows and imports. If they stay, they affect later runs, e.g. through name conflicts or versions that are already published.
- **P6 needs a format pair of its own.** The backend keeps every answer of the Format Service per process and without expiry (`compatibility_service.py`, `_cache`). A pair that was asked before never reaches the stopped Format Service. P6 therefore uses GeoTIFF → GeoPackage, a pair no other case asks.
- **IPv4.** cwltool fetches the `$schemas` (eo-formats, EDAM) several times per call. On a network with broken IPv6, Python waits about 75 s for the timeout every time. `inject.py` therefore puts `ipv4/` on cwltool's `PYTHONPATH`. It does not change any result.
- **L9 needs a short window.** The default is 86400 s, and `docker-compose.yml` does not pass the variable through. For L9, restart the backend with `l9-window.override.yml`, run L9, then go back to the default. After every restart of the backend, restart the frontend too, otherwise nginx keeps the backend's old IP:

  ```bash
  docker compose -f docker-compose.yml -f evaluation/fault-injection/l9-window.override.yml up -d backend
  docker compose restart frontend
  python3 evaluation/fault-injection/inject.py --group lifecycle --case L9 --window 30
  docker compose up -d backend && docker compose restart frontend   # back to 86400 s
  ```

  This deviates from the production configuration and belongs to the result. A restart also empties the cache of format answers, so L9 runs after the other groups in the final run.
- **Record the ontology.** The Format Service queries the mutable URL. Every run therefore has to record which version was there.

# Results of the repeat run

`repeat-run-2026-11-24.zip` holds the run of the exported case study on two machines whose result goes into the thesis (RQ4, see `../README.md`).

| Folder/file in the archive | Contents |
| --- | --- |
| `export/` | the export: `archive.zip` (SHA-256 `6e1ffa50…`) and `export.json` (draft, commit `566e9ec`, time) |
| `run1-laptop/` | run 1: `summary.json`, `validate.log`, `run.log`, `workflow/` (unpacked archive with the filled `job.yaml`), `outputs/`, `max-line-length-env.txt` |
| `run2-load-generator/` | run 2, same layout, plus `console.txt` |
| `compare.json` | output of `run_case_study.py compare`, with one verdict per output file (`identical`, `same content`, `differs`, `not compared`, see `../README.md`) |

`outputs/` lacks `moveapps-shapefile_points.gpkg` (190 MB) and `data_points_shps.zip`. They are written because `pts` is on by default in write-shapefile-lines, and the case study does not need them. Their SHA-256 are in `summary.json`. `compare.json` was made from the complete run folders, so it judges them too (`same content`). Run on the unpacked archive, `compare` reports these two files as `not compared`. The paths recorded in `summary.json` are those at the time of the run (the export folder was called `archive/` then).

## Setup

| | Run 1 | Run 2 |
| --- | --- | --- |
| Machine | laptop, arm64, macOS | `load-generator`, x86_64, Ubuntu (Linux 7.0) |
| Docker | 29.1.2 | 29.1.3, freshly installed, empty cache |
| cwltool | 3.3.20261106131234 | 3.3.20261106131234 |
| App images | rebuilt (`--fresh`), with build cache | rebuilt, without cache |
| Duration | 106 s | 962 s (including pulling the R base image, 7 GB) |
| Date | 2026-11-24 | 2026-11-24 |

Input in both runs `automated-packaging/input-files/input1.rds` (SHA-256 `ad0f3c4a…`). The job file is changed in the same four lines: path to the input, `maxspeed: 10`, `lins: true`, `gpkg: true`.

## Result

| | Run 1 | Run 2 | Equal? |
| --- | --- | --- | --- |
| `--validate`, run | valid, exit 0 | valid, exit 0 | yes |
| `longestFeature` | 17 | 17 | yes |
| `maxLengthKm` | 10.130391273071478 | 10.130391273059677 | to 10 digits, difference 1.2 · 10⁻¹¹ km |
| `output.rds` (result of the MoveApps steps) | | | bit-identical |
| GeoPackages, shapefile ZIPs | | | `same content`: GeoPackages equal row by row in all 13 tables, ZIPs equal by name, CRC and size of every entry. Only the timestamps differ (`gpkg_contents.last_change`, dates of the ZIP entries) |
| R packages in both R images (307 each) | | | all equal |
| Python environment of max-line-length | Python 3.12.16, pyogrio 0.13.0, shapely 2.2.0, pyproj 3.8.0, numpy 2.5.5 | the same | equal, only architecture aarch64 vs x86_64 |
| Base images (FROM lines) | | | equal |

With the same versions of all packages, the difference of `maxLengthKm` in the 11th decimal place comes from floating-point arithmetic on two CPU architectures (native libraries for arm64 and x86_64).

## Findings

The first finding is not a result of the run. It comes from reading the Dockerfiles and is the counter-example for reproducibility (FR3, FR10) in the thesis.


- The base image of max-line-length (`FROM python:3.12-slim`, `eo-tools/`) is pinned neither by digest nor by platform. Its direct dependencies are pinned, the transitive ones (`numpy`, `certifi`, `packaging`) are not. On this day both machines got the same versions, a later build may get others. The packaged MoveApps, in contrast, pin their base image by digest and platform (`moveapps-r-base:r4.5.1-3@sha256:fabf5d09…`, `linux/amd64`).
- cwltool evaluates JavaScript expressions with Node.js. `load-generator` has none installed, so cwltool pulled `node:alpine` as a container itself.

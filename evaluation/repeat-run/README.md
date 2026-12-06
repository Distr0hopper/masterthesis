# Repeat run of the case study

This folder holds the run of the exported case study on two machines. The workflow of the case study "Longest flight path" (RemoveOutliers → write-shapefile-lines → max-line-length, `docs/masterarbeit/case-study.md`) is exported once from the repository and run with `cwltool` on two machines. The comparison checks whether the same export yields the same content: the same results, the same base images, the same R packages in the app images. In the thesis it is evidence for RQ4: a real exported workflow runs outside the system (run 1), and the archive needs nothing from the system's machine (run 2, empty Docker cache).

**Not evidence for reproducibility (FR3, FR10).** One archive run on two machines on the same day tests the portability of CWL and Docker, not the repository. It could not have failed even without the measures of the repository: max-line-length has no pinned base image and still gave the same result on both machines. The pinning (fixed commit, base image by digest, CRAN snapshot) only matters over time. The thesis therefore argues NFR2 from the design and uses max-line-length as the counter-example (see `results/README.md`, *Findings*).

## The script

`run_case_study.py`, standard library only, so that it runs on `load-generator` too:

| Command | Runs on | Does |
| --- | --- | --- |
| `export --out <dir>` | where the repository runs | exports, through the API, the draft `cross-domain-workflow` of `loadtest-0001@example.org`, an identical copy of the case study canvas. Writes `archive.zip` and `export.json` (draft, commit, SHA-256) |
| `run --archive … --input … --out <dir>` | any machine | unpacks the archive, fills in the job file (see below), checks with `cwltool --validate`, runs and writes `summary.json` |
| `compare <dir 1> <dir 2>` | anywhere | compares two runs: archive, input, job changes, values, output files, base images, R packages. Writes the differences of the values (`valueDifferences`) and one verdict per output file (see below) |

`run` takes `--keep-settings` (fill in only the input path and keep the settings of the job file, for an export whose settings were set in the builder's inspector; `results/builder-config/`), `--fresh` (first removes the app images `removeoutliers`, `write-shapefile`, `max-line-length`, so that cwltool builds them from the Dockerfiles in the archive and no local leftover is used), `--cwltool <path>` and `--ipv4` (cwltool over IPv4 only, see `../fault-injection/README.md`).

**Job file:** The generated job file is changed line by line, only where its comment says ("Replace each placeholder path …, adjust the step configuration"): the path to `input1.rds` and the three settings of the case study, `maxspeed: 10` (RemoveOutliers) and `lins: true` and `gpkg: true` (write-shapefile-lines, otherwise there is no GeoPackage for max-line-length). `summary.json` lists the changed lines (`jobChanges`).

**`summary.json`:** machine (architecture, OS, cwltool and Docker version), SHA-256 of archive and input, duration of validation and run, exit codes, the workflow's values (`maxLengthKm`, `longestFeature`), SHA-256 of every output file, id and architecture of the built app images, the base images from the Dockerfiles, the R packages with version in both R app images.

**Verdicts of `compare` per output file:** Two runs write files whose bytes differ even when their content does not, because GeoPackages and ZIP archives store the time they were written. `compare` therefore judges every output by its content:

| Verdict | Meaning |
| --- | --- |
| `identical` | same bytes (SHA-256) |
| `same content` | the bytes differ, the content does not. GeoPackage: all tables equal row by row, only `gpkg_contents.last_change` differs. ZIP: all entries equal by name, CRC and size, only their dates differ |
| `differs` | the content differs. The detail says where, e.g. the difference of a number in `result.json` |
| `not compared` | the file is missing from one run folder (left out of the archive), only its SHA-256 from `summary.json` is known |

## Procedure

```bash
# 1. export (local, data set of the stress test)
python3 evaluation/repeat-run/run_case_study.py export --out evaluation/repeat-run/results/export

# 2. run 1, laptop
python3 evaluation/repeat-run/run_case_study.py run --fresh --ipv4 \
  --archive evaluation/repeat-run/results/export/archive.zip \
  --input automated-packaging/input-files/input1.rds \
  --cwltool backend-python/.venv/bin/cwltool --out evaluation/repeat-run/results/run1-laptop

# 3. run 2, load-generator (copy the archive, input1.rds and the script first)
python3 run_case_study.py run --fresh --archive archive.zip --input input1.rds \
  --cwltool ~/cwl-venv/bin/cwltool --out run2-load-generator

# 4. compare
python3 evaluation/repeat-run/run_case_study.py compare \
  evaluation/repeat-run/results/run1-laptop evaluation/repeat-run/results/run2-load-generator
```

The same archive run with Toil instead of cwltool: `toil/` (script `toil/run_toil.py`, run and comparison in `toil/README.md`).

Prerequisites on each machine: Docker and cwltool (the same version on both, here 3.3.20261106131234). The export needs the running instance with the data set of the stress test (test user `loadtest-0001`).

# Thesis run, 2026-11-27

The run of `evaluate_movestore.py` that the thesis reports (RQ1). Method and procedure: `../README.md`.

Every number in this folder is written by the script. This README only points to them and adds what the script cannot know.

| File | Content | Written by |
| --- | --- | --- |
| `results.jsonl` | one line per repository, as the run recorded it | the run |
| `environment.json` | packager commit, default image by digest, cwltool, Docker, build cache, test input, timeouts, jobs | the run (see below) |
| `results.csv` | `results.jsonl` as a table, plus the `cause` of every failure | `--report-only` |
| `summary.md` | repositories, funnel, final statuses, times per stage, failures by cause, one line per failure | `--report-only` |

Recompute the reports without a new run:

```bash
# from the repo root
automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py --report-only --out evaluation/movestore/results
```

## The run

- `--jobs 1 --no-cache`, 137 repositories, results recorded 09:43–10:17 UTC, environment in `environment.json`
- **RoostSites again:** In the first pass `RoostSites` failed on a 429 from raw.githubusercontent.com (rate limit while fetching `RFunction.R`). That says nothing about the app. The script now treats such a failure as a harness error, and `RoostSites` was evaluated again with `--resume`.
- **Archived repositories and forks evaluated, then excluded:** The run predates `in_scope` and packaged, built and ran the 7 archived R function apps and the fork `Convert-Times-1` like every other app. The reports count them as `excluded`, as a new run would, so the funnel covers 83 apps. Their recorded results stay in `results.jsonl`. Leaving them out changes nothing for the other apps: every app is evaluated on its own.
- **`environment.json` written afterwards:** The run predates `environment.json`. Its environment was recorded in `summary.md`. The file was then written by `run_environment` with the same arguments, and it matches the recorded lines field by field.

## Reading the results

**Funnel and statuses:** `summary.md`, sections *Funnel* and *Final status*.

**Times:** `summary.md`, section *Times*. The builds are short even without cache, because the base image already holds the R environment of the MoveApps template and `install.packages` only installs what is missing. In each `output/apps/<repo>/build.log` (not committed), the `RUN R -e …` step has its own duration.

**Causes:** `summary.md`, section *Failures by cause*. Fixed rules (`CAUSE_RULES`) derive each cause from the status and the error. Two of them need a note:

- *probably expects a ctmm telemetry object (by repository name):* The errors of these apps have no common pattern, and `appspec.json` does not declare the input type (MoveApps keeps it with the registration of the app). The rule therefore goes by the repository name and comes after all rules on the error. The input type was not checked.
- *an R package the app declares cannot be installed:* The rule does not say why. Whether a package is no longer on CRAN or needs a system library was not checked in the run. The package is named in the error in `summary.md`.

**What a `run_failed` says:** The app does not run on `input1.rds` with its default settings. It does not say that the packaging is wrong. Most causes lie in the app or the input: the move API on move2, an expected telemetry object, a setting without default, internet, credentials.

Two causes do concern the packaged environment and could be relevant to the packager:

- an R package loaded at runtime but not declared in `appspec.json`, which the packager cannot know about
- `getAppFilePath()`, which the SDK of the image (moveapps 1.0.1) no longer exports; it has `getAuxiliaryFilePath()`. The SDK version was checked by hand in the image, not in the run.

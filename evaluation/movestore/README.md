# Evaluation of the packager on the MoveStore apps

This folder holds the evaluation of the packager against every repository of [github.com/movestore](https://github.com/orgs/movestore/repositories). For each R function app it measures how far the automated packaging gets without any manual step: CWL generated, image built, app ran. In the thesis it is the evidence for RQ1. The thesis run is in `results/`, see `results/README.md`.

## The script

`evaluate_movestore.py` sends every repository through five stages. Each app ends in exactly one status, so the counts form a funnel.

| Stage | Does | Status when it fails |
| --- | --- | --- |
| 1. discover | lists all repositories of the organisation (GitHub REST API) | – |
| 2. classify | decides from the files at the root of the default branch what the repository is: template (`is_template`), R function app (`RFunction.R`), Shiny app (`ShinyModule.R`), Python app (`app/app.py`), otherwise no app. Only R function apps are in scope, and of those only the ones that are neither archived nor a fork (`in_scope`): archiving hides a repository on purpose, it is most likely no longer maintained, and a fork repeats an app. The others are counted and get `excluded` | – |
| 3. package | `package_repo` generates the CWL CommandLineTool from `appspec.json` and the repository, pinned to the commit of the default branch | `package_failed` |
| 4. build | `docker build --platform linux/amd64` of the `dockerFile` embedded in the CWL. The script builds the image itself, before cwltool, so that an R package that no longer installs counts as a build failure and not as an app failure | `build_failed`, `build_timeout` |
| 5. run | `cwltool` runs the CWL on the test input `automated-packaging/input-files/input1.rds` (a move2 object). The job file holds only the input file, so every setting is at its `appspec.json` default, and a setting without a default is null, the same as the generated `inputs.yaml`. A run succeeds when cwltool exits with 0 and `output.rds` exists | `run_failed`, `run_timeout`, else `success` |

**What a failure says.** The stages test the packager, not the apps. A `run_failed` means only that the app does not run on this input with its default settings: many apps need a setting without a default (e.g. `DistanceMoved`), a different input type (moveStack, telemetry) or internet access (`OSM-Data`), or they still use the move API on a move2 object. The error column holds the R error from `error.log` (or from cwltool's log, when the app failed before the SDK took over), so every failure can be traced to its cause.

**Causes.** When it writes the reports, the script derives a cause for every failure from its status and error: `CAUSE_RULES` in `evaluate_movestore.py` is a list of rules (status, regular expression, optionally a condition), and the first matching rule wins, otherwise the cause is `other`. The rules only use what the error shows. One exception goes by the repository name, because `appspec.json` does not declare the input type: apps with `ctmm` or `telemetry` in the name are counted as "probably expects a ctmm telemetry object", after every rule on the error. A new error pattern means a new rule; `--report-only` then recomputes the causes of a finished run.

**File settings.** A file for a USER_FILE/LOCAL_FILE setting cannot be passed in, so these apps run without one (null, as without an upload). Only files the repository bundles through `appspec.json` `providedAppFiles` are in the image. The summary counts these apps separately for each status.

**Harness errors are not results.** When GitHub cannot be reached (after four attempts), when `docker build` cannot fetch a file the Dockerfile ADDs (e.g. a 429 from raw.githubusercontent.com), or when the script itself fails, the app is not recorded and `--resume` evaluates it again. Network failures therefore do not show up as app failures.

## Outputs

The script writes to `--out` (default `output/`, git-ignored):

| File | Content |
| --- | --- |
| `environment.json` | written at the start of the run: packager commit (marked dirty when its sources differ), default image by digest, cwltool, Docker, build cache, test input, timeouts, jobs. `--resume` keeps it and warns when the environment changed |
| `results.jsonl` | one line per repository, appended as it finishes (the basis for `--resume`) |
| `results.csv` | the same, sorted by name: category, archived/fork, status, commit SHA, number of settings (and of settings without a default), file settings, seconds for package/build/run, error, cause |
| `summary.md` | the environment, repositories by category, the funnel, the final statuses (with file settings, with a setting without default), times per stage (n, median, P25, P75, max, total), failures by cause and one line per failure |
| `comparison-<dir>.md` | with `--compare <dir>/results.jsonl`: every repository whose category, commit, status or R error differs from that run |
| `apps/<repo>/` | the generated CWL, `job.yaml`, `build.log`, `run.log`, the output of a successful run and the job directory of a failed one (with `error.log`) |

## Procedure

```bash
# from the repo root; the script imports the packager, so it runs with the packager's Python
(cd automated-packaging && .venv/bin/pip install -e .)
export GITHUB_TOKEN=...                           # ~5 API calls per app; here from ./.env
automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py --jobs 1 --no-cache \
  --cwltool backend-python/.venv/bin/cwltool      # the same cwltool as the other experiments
```

Then copy `environment.json`, `results.jsonl`, `results.csv` and `summary.md` from `output/` to `results/`.

`results.csv`, `summary.md` and the comparisons are derived from `results.jsonl` and `environment.json` only, so they can be recomputed without a new run, e.g. after a change of `CAUSE_RULES`:

```bash
automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py --report-only --out evaluation/movestore/results
```

- `--jobs 1`: one app at a time, so that the measured build and run times are not distorted by parallel builds. The thesis run took about 33 minutes.
- `--no-cache`: every app image is built without Docker's build cache, only the base image is reused. Without it, the layers of earlier runs are reused: the result is the same (the R packages come from the dated P3M snapshot of the base image), but a build time then says whether a layer was cached rather than how long the build takes. In practice the difference is small, because the base image already holds most packages.
- `--resume` continues an interrupted run, `--only <repo>` evaluates single apps (for debugging, not for the thesis).
- The per-app images are removed after the run (`--keep-images` keeps them). The base image stays, so only the first build pulls it.

**Not reproducible over time.** The organisation changes: repositories come and go (135 at the end of October, 140 on 3 November, 137 at the thesis run), and apps get new commits. `results.csv` therefore records the commit SHA of every packaged app. A later run compares with the same apps only at the same commits.

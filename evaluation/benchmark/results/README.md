# Results of the stress test (November 2026)

`stresstest-2026-11-20.zip` holds the raw data and results of the thesis' stress test, from which the figures and tables in chapter 6 are made. The file is committed once and not changed afterwards. A later measurement gets a ZIP of its own with its own date.

How the test runs and how to repeat it is in `evaluation/benchmark/README.md`, the decisions are in the changelog of the thesis. This README only describes the archive.

`latency-2026-12-10.zip` holds two later E2 runs with the backend's `Server-Timing` header, which explain the latency of the compatibility check (`../ffs-latency.md`). The fix measured there is merged into `main`, so **its run `special-20261210-0807` is the result of E2** and replaces `special-20261120-1127` of this archive. The E1 load series stays the result of E1. Its own README describes the archive.

## Setup of the measurement

| | |
| --- | --- |
| System under test | VM `registry-server` (8 vCPU, 15 GiB RAM, Ubuntu 26.04), `docker compose`, backend with 8 uvicorn workers |
| Load generator | VM `load-generator` (4 vCPU, 7.2 GiB RAM), Locust 2.47.0 with 4 processes |
| Data set | 90 published components (74 packaged MoveStore apps, 16 uploaded by hand), 1000 test users with a copy of the case study draft each (`dataset-2026-11-19.dump`) |
| Load model | closed, think time 1–5 s, search 40 / details 30 / compatibility 20 / download 5 / export 5 (`evaluation/benchmark/locustfile.py`) |

## Contents

```
stresstest-2026-11-20/
  series-8workers-nginx-20261120/         E1: load series, used in the thesis
  series-8workers-nginx-20261121-u450/    E1: repeat measurement with 450 users, discarded
  special-20261120-0912/                  E2: compatibility check, 1 worker, before the fix
  special-20261120-1005/                  E2: compatibility check, 1 worker, after the fix (pilot)
  special-20261120-1127/                  E2: compatibility check, 8 workers, before the client fix
  pilot-smoke-20261120/                   pilot: 10 users, 1 worker, directly against uvicorn
  pilot-check-1worker-u50-20261120/       pilot: 50 users, 1 worker, directly against uvicorn
  pilot-check-8workers-u250-20261120/     pilot: 250 users, 8 workers, directly against uvicorn
  pilot-check-8workers-nginx-u250-20261120/  pilot: 250 users, 8 workers, through nginx
  compat-cases.csv                        result of E2, all three passes (table tab:compat-cases)
  seed_movestore.csv                      log of packaging the MoveStore apps for the data set
  dataset-2026-11-19.dump(.sha256)        data set as pg_dump, restored before every run
  README.md                               this file
```

| Folder | Code commit | Role in the thesis |
| --- | --- | --- |
| `series-8workers-nginx-20261120` | `fe6a5c8` | **Result of E1**: figures `fig:stress-response-times` and `fig:stress-throughput` |
| `series-8workers-nginx-20261121-u450` | `fe6a5c8` | discarded, because the VM ran slower the next day. Kept only as evidence for variation between days (threats to validity) |
| `special-20261120-1127` | `000068c` | E2 before the client fix (`ffs-latency.md`). Was the result of E2 until 2026-12-10, replaced by `latency-2026-12-10/special-20261210-0807` |
| `special-20261120-0912` | `13aa02c` | before the fix of the Format Service timeout. Case E (hanging service) took 30 s per check and is in `E2.jsonl`. `E.jsonl` comes from `docker compose pause` and does not measure a hang |
| `special-20261120-1005`, `pilot-*` | `c0a192c`, `36c1471`, `000068c` | pilot runs to check the setup, no results in the thesis |

## Files of a run of the load series

A run is named `u<users>-r<run>`, e.g. `u400-r1`: 400 concurrent users, first of five runs.

| File | Contents |
| --- | --- |
| `_raw_0.csv` … `_raw_3.csv` | one line per request (`start,name,ms,ok`), one file per Locust worker. **Basis of the analysis** |
| `_stats.csv`, `_stats_history.csv` | Locust's percentiles over the whole run and per second, for checking only |
| `_failures.csv`, `_exceptions.csv`, `-locust.log` | failure types and Locust's output |
| `-docker-stats.log` | CPU and RAM per container on `registry-server`, about every 5 s |
| `-vmstat.log` | CPU utilisation of the load generator, every 5 s |
| `series.txt` | commit, levels, runs, duration and Locust version of the series |
| `summary.csv`, `resources.csv` | result of the analysis per level (main series only) |

The raw files of the pilot runs with commits `36c1471` and `000068c` are missing: the load script writes them only since `fe6a5c8`.

## Repeat the analysis

From the root directory of the code repository, after unpacking into `evaluation/benchmark/output/`:

```bash
unzip evaluation/benchmark/results/stresstest-2026-11-20.zip -d evaluation/benchmark/output/

# E1: summary.csv and resources.csv of the load series (120 s warm-up dropped)
python3 evaluation/benchmark/analyze_series.py evaluation/benchmark/output/stresstest-2026-11-20/series-8workers-nginx-20261120

# E2: compat-cases.csv
D=evaluation/benchmark/output/stresstest-2026-11-20
python3 evaluation/benchmark/analyze_special.py --out $D/compat-cases.csv \
  "1 worker, before fix=$D/special-20261120-0912" \
  "1 worker, after fix=$D/special-20261120-1005" \
  "8 workers, after fix=$D/special-20261120-1127" \
  --case-file "1 worker, before fix:E=E2"
```

Both scripts need only Python's standard library. The CSV files in `figures/data/` of the thesis repository are copies of these results.

## What is missing and why

- `users.json`: tokens of the 1000 test users. They expired after 24 h, but as credentials they do not belong in the repository. `evaluation/benchmark/seed_users.py tokens` creates them again.

The dump contains the email addresses of all accounts of the test instance. Remove or anonymise them before the repository is made public.

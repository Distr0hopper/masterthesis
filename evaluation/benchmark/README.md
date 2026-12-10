# Stress test

This folder holds everything needed to repeat the stress test of the thesis: build the data set, generate load, measure and analyse. The results of the November 2026 measurement are in `results/` (see `results/README.md`). The design decisions and their reasons are in the changelog of the thesis (`changelog/04_approach.md` A49/A50 for NFR5, `changelog/06_evaluation.md` E1/E2).

The stress test consists of two experiments:

- **E1, load series:** How does the repository scale under increasing load, and does it meet NFR3? Locust simulates N concurrent users of the builder, for N from 1 to 1000.
- **E2, compatibility check:** Does the check stay fast, and does an outage of the Format Service not block it? Single checks in five states (A–E), without background load.

## Setup

```
 load-generator                               registry-server (system under test)
 ┌──────────────────────────────┐   HTTP     ┌───────────────────────────────────────┐
 │ Locust / compat_probe.py     ├──────────▶ │ nginx ─▶ backend (8 workers)          │
 │ run_series.sh                │            │            │           │              │
 │ run_special_case.sh          │   ssh      │        Postgres   Format Service      │
 │                              ├──────────▶ │ restore_dataset.sh, stats_*.sh        │
 └──────────────────────────────┘            └───────────────────────────────────────┘
```

Load and control run on `load-generator`. It drives `registry-server` over ssh (restore, restarts, `docker stats`), so a dropped connection of your own does not end a run. Start long runs in `tmux`.

## The scripts

| Script | Runs on | Purpose |
| --- | --- | --- |
| `seed_movestore.py` | local | packages the MoveStore apps through the repository's API and publishes them (data set) |
| `seed_users.py seed` | local | creates the test users `loadtest-0001` … `loadtest-1000` and gives each a copy of the case study draft |
| `seed_users.py tokens` | `load-generator` | logs every test user in and writes `output/users.json` (token and draft id per account), valid for 24 h only! |
| `fixtures/cross-domain-workflow.canvas.json` | – | canvas of the case study, template for the test users' drafts |
| `restore_dataset.sh` | `registry-server` | restores the dump, restarts the backend, checks that nginx reaches the backend |
| `wait_healthy.sh` | `registry-server` | waits up to 90 s for the backend's `/health` |
| `stats_start.sh`, `stats_stop.sh` | `registry-server` | records `docker stats` about every 5 s with a timestamp |
| `locustfile.py` | `load-generator` | load model: closed, think time 1–5 s, search 40 / details 30 / compatibility 20 / download 5 / export 5, one raw line per request |
| `run_series.sh` | `load-generator` | **E1**: per level and run, restore, recording and Locust (2 min warm-up + 5 min measurement) |
| `compat_probe.py` | `load-generator` | single compatibility checks of the case study edge with formats, one JSON line per check |
| `run_special_case.sh` | `load-generator` | **E2**: sets up cases A–E on `registry-server` and measures each with `compat_probe.py` |
| `analyze_series.py` | local | analyses E1 from the raw data: `summary.csv` (percentiles, throughput, mean response time, error rate, NFR3 verdict in the column `nfr5`, named after the old numbering) and `resources.csv` (CPU) |
| `analyze_special.py` | local | analyses E2: `compat-cases.csv`, with `--steps` also `compat-steps.csv` (the backend's `Server-Timing` steps per case) |
| `profile_first_request.py` | `registry-server`, in the backend container | cProfile of the first `/compatibility` request of a fresh backend process (cold worker, as in E2 case B) |

Apart from `locustfile.py`, the Python scripts need only the standard library. Results go to `output/` (in `.gitignore`), archived results to `results/`.

## Procedure

### 1. Prepare the VMs

Two Linux VMs in the same network, for example `registry-server` (8 vCPU) and `load-generator` (4 vCPU).

- **Both:** clone the code repository to `~/2026-ma-julius-arzberger` (read-only deploy key) and check out a fixed commit. Write down the hash.
- **`registry-server`:** Docker and Docker Compose.
- **`load-generator`:** Python with `venv` (on Ubuntu `sudo apt install python3-venv`) and Locust in its own environment:
  ```bash
  python3 -m venv ~/locust-venv && ~/locust-venv/bin/pip install locust==2.47.0
  ```
- **ssh from `load-generator` to `registry-server`** under the alias `registry-server`, with a key of its own without passphrase:
  ```bash
  ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519_sut
  # add Host registry-server to ~/.ssh/config, append the .pub key to ~/.ssh/authorized_keys
  # on registry-server, then check:
  ssh registry-server hostname
  ```

### 2. Start the system on `registry-server`

```bash
cd ~/2026-ma-julius-arzberger
cp backend-python/.env.example backend-python/.env   # set JWT_SECRET: openssl rand -hex 64
docker compose up -d --build
curl localhost:8000/health        # {"status":"ok","database":"connected"}
curl localhost:8080/api/health    # the same through nginx
```

The `.env` must have the current values from `.env.example`, in particular `FORMAT_SERVICE_TIMEOUT=2` and `FORMAT_SERVICE_OUTAGE_COOLDOWN=30`. A value in the `.env` overrides the default in the code.

### 3. Data set

**Quick, with the archived dump:**

```bash
unzip results/stresstest-2026-11-20.zip -d output/
scp output/stresstest-2026-11-20/dataset-2026-11-19.dump registry-server:~/
ssh registry-server '~/2026-ma-julius-arzberger/evaluation/benchmark/restore_dataset.sh'
```

**Rebuild from scratch** (locally, against a fresh instance, then transfer as a dump):

1. Empty database: `docker compose down`, remove the volume `<project>_postgres_data`, `docker compose up -d`.
2. Package and publish the MoveStore apps. Needs a `GITHUB_TOKEN` in the `.env` of the root directory (read access to public repositories is enough):
   ```bash
   python3 evaluation/benchmark/seed_movestore.py     # log in output/seed_movestore.csv
   ```
   The input is the apps from `evaluation/movestore/output/results.csv` that could be packaged in the RQ1 evaluation.
3. By hand in the user interface: upload the EO components of the case study and the Africapolis workflow, build the workflow `cross-domain-workflow` in the builder and **publish everything**. Another user's draft counts as missing on export, so the test users need published components.
4. Save the canvas of the case study as the template, in case it has changed:
   ```bash
   docker compose exec -T postgres psql -U moveapps -d component_repository -tAc \
     "select canvas_state from workflow_drafts where name='cross-domain-workflow'" \
     > evaluation/benchmark/fixtures/cross-domain-workflow.canvas.json
   ```
5. Create the test users (about 2 min, the first three exports are checked along the way):
   ```bash
   python3 evaluation/benchmark/seed_users.py seed --count 1000
   ```
6. Take a dump and transfer it to `registry-server`:
   ```bash
   docker compose exec -T postgres pg_dump -U moveapps -d component_repository -Fc > dataset.dump
   scp dataset.dump registry-server:~/ && ssh registry-server '~/2026-ma-julius-arzberger/evaluation/benchmark/restore_dataset.sh ~/dataset.dump'
   ```

### 4. Create the tokens on `load-generator`

A token is signed with the `JWT_SECRET` of the instance that issues it and is valid for 24 h. So create them right before the measurement and directly against `registry-server` (about 9 min for 1000 accounts):

```bash
cd ~/2026-ma-julius-arzberger
python3 evaluation/benchmark/seed_users.py tokens \
  --api http://registry-server.cloud.descartes.tools:8000 \
  --mailhog http://registry-server.cloud.descartes.tools:8025
```

A restore between runs does not invalidate the tokens, because the user ids in the dump stay the same.

### 5. E2: compatibility check

Before E1, so that a finding that leads to a code change does not invalidate a finished load series. About 20 min.

```bash
tmux new -s special 'evaluation/benchmark/run_special_case.sh 2>&1 | tee ~/special.log'
```

Result in `output/special-<time>/`: one JSON file per case (`A.jsonl` … `E.jsonl`) and `commit.txt`. Case E replaces the Format Service with a container that accepts connections and never answers. `docker compose pause` does not work for this, because a paused container refuses connections immediately.

### 6. Smoke run

A short run checks the whole procedure before the series takes hours:

```bash
OUT=evaluation/benchmark/output/smoke evaluation/benchmark/run_series.sh 10 1
```

Then check: no failures in `u10-r1_failures.csv`, raw files `u10-r1_raw_*.csv` present, load generator mostly idle in `u10-r1-vmstat.log`.

### 7. E1: load series

```bash
tmux new -s series 'OUT=evaluation/benchmark/output/series-$(date +%Y%m%d) \
  evaluation/benchmark/run_series.sh "1 50 100 200 300 400 500 750 1000" 5 2>&1 | tee ~/series.log'
```

- **The load goes through nginx** (default `API=http://registry-server.cloud.descartes.tools:8080/api`), the way real clients reach the API. Do not measure directly against uvicorn (port 8000): uvicorn closes idle connections after 5 s, and with 1–5 s think time this causes dropped connections that do not occur in operation behind nginx.
- 9 levels × 5 runs × about 8 min ≈ 6 h. Measure the whole series in one go: the performance of a shared VM varies between days, runs from different days are not comparable.
- To follow along: `ssh load-generator`, then `tmux attach -r -t series` (detach with `Ctrl-b d`; without `-r`, `Ctrl-c` aborts the series). Progress: `grep -c '^==' ~/series.log`.

Variables of `run_series.sh` with their defaults: `API` (nginx, see above), `OUT` (`output/series-<time>`), `DURATION` (7m), `SPAWN_RATE` (10), `PROCESSES` (4), `SUT` (`registry-server`). `run_special_case.sh`, in contrast, goes directly to uvicorn (port 8000), because it sends single checks without reused connections.

### 8. Analyse

Fetch the results from `load-generator` and analyse them locally:

```bash
scp -r load-generator:2026-ma-julius-arzberger/evaluation/benchmark/output/series-<date> evaluation/benchmark/output/
python3 evaluation/benchmark/analyze_series.py evaluation/benchmark/output/series-<date>          # summary.csv, resources.csv

python3 evaluation/benchmark/analyze_special.py --out evaluation/benchmark/output/compat-cases.csv \
  "8 workers=evaluation/benchmark/output/special-<time>"                                # compat-cases.csv
```

`analyze_series.py` drops the first 120 s of every run (`--warmup`), computes p50/p95/p99 per operation from the raw data, averages over the runs of a level with a 95 % confidence interval and checks NFR3 (p95 ≤ 1 s for search, details and compatibility, ≤ 10 s for download and export, error rate < 1 %).

### 9. Clean up

- Remove the deploy keys in GitLab.
- On `registry-server`, delete the line with `load-generator`'s key from `~/.ssh/authorized_keys`.
- Delete `output/users.json` on `load-generator`.

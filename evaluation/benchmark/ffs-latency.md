# Why the compatibility check took ~500 ms

xE2 case B (format service warm, backend just restarted, cache empty) took a median of ~500 ms end to end, while the File Format Service (FFS) answers in ~40 ms on its own (Lorenz's measurement). This note records where the time went. The fix is merged into `main`, so the run after it (`special-20261210-0807`) is the E2 result of the thesis and replaces the run of 2026-11-20.

## What changed (branch `fix/format-service-latency`)

| Commit | Change |
| --- | --- |
| `693a7e4` | Every backend response carries a `Server-Timing` header: `total`, and for `/compatibility` `load` (components from the DB), `ffs-client` (creating the httpx client), `ffs` (the calls to the FFS), plus the FFS's own entries prefixed `ffs-`. `compat_probe.py` writes the header into each JSON line. The FFS image is pinned to `0.4.0@sha256:9a0f4f6d…` (the version on `registry-server`, commit `4cd2750`). |
| `b39b698` | One `httpx.AsyncClient` per process instead of one per FFS call. Creating a client builds an SSL context and loads the CA certificates, even for `http://`. |
| `186b25d` | The shared client is opened when a worker starts (lifespan), not by its first request. `auth` (token check, user lookup) is timed as well. |

FFS 0.4.0 sets `Server-Timing` only on `/validate/*`, not on `/format-info` or `/compatibility`, so the backend has to time the calls itself.

## Results

E2 on `registry-server` (8 workers, dataset `dataset-2026-11-19.dump`), one run before and one after the fix. Raw data, `compat-cases.csv`, `compat-steps.csv` and the profile are in `results/latency-2026-12-10.zip` (see the README in it).

How to read the tables:

- All values are medians in ms. *End to end* is measured by `compat_probe.py` on `load-generator`, the other columns come from the backend's `Server-Timing` header.
- *Rest* is `total` minus the measured steps, per check, then the median. It is the time no step covers. Medians do not add up exactly.
- **–** means the step does not occur in that run. **n/m** means it was not measured in that run yet.
- *(k/N)* after a value: the step occurred in only k of the N checks, and the median is over those k. In C, D and E the backend asks the format service only on the few checks that reach a worker with an empty cache.

**Before the fix** (`special-20261210-0753`, code `693a7e4`): a new httpx client per format service call

| Case | End to end | `total` | `auth` | `load` | `ffs-client` | `ffs` | Rest |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A: FFS and backend cold | 773 | 739 | n/m | 33 | 160 | 256 | 278 |
| B: backend freshly started | 519 | 501 | n/m | 40 | **193** | 9 | 280 |
| C: cache warm | 29 | 24 | n/m | 17 | 133 (6/100) | 9 (6/100) | 6 |
| D: FFS stopped | 55 | 50 | n/m | 18 | 24 | 7 (4/30) | 8 |
| E: FFS hangs | 64 | 58 | n/m | 21 | 25 | 2006 (4/10) | 12 |

`auth` was not measured yet, so its time is part of *Rest* here. `ffs-client` occurs in every check of D and E: the client was created before the backend saw that the format service was marked down.

**After the fix** (`special-20261210-0807`, code `186b25d`): one httpx client per worker, created when the worker starts

| Case | End to end | `total` | `auth` | `load` | `ffs-client` | `ffs` | Rest |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A: FFS and backend cold | 606 | 581 | 70 | 33 | – | 246 | 237 |
| B: backend freshly started | 383 | 352 | 89 | 32 | – | 10 | 233 |
| C: cache warm | 29 | 24 | 3 | 18 | – | 11 (5/100) | 4 |
| D: FFS stopped | 25 | 20 | 2 | 16 | – | 6 (5/30) | 3 |
| E: FFS hangs | 31 | 26 | 3 | 19 | – | 2009 (1/10) | 4 |

`ffs-client` no longer occurs because no request creates a client any more. That is the fix.

**Case B in detail.** B restarts the backend and then sends a single check. That check is the first request of a fresh worker (*cold worker*), and the restart has emptied the worker's cache (*empty cache*). The empty cache costs only the call to the format service. Everything else would be paid by any first request of a worker:

| Part of B after the fix | ms | Cause |
| --- | --- | --- |
| `ffs` | 10 | empty cache: asking the format service |
| `auth` | 89 | cold worker: first DB connection of the process |
| Rest | 233 | cold worker: FastAPI and pydantic build their state on first use (profile below) |
| `load` | 32 | loading the two components, also in a warm worker (C: 18) |

The run of 2026-11-20 (`special-20261120-1127`, B: 507 ms) used the same procedure. It had no `Server-Timing`, so the time could not be split, and it looked as if it were caused by the empty cache.

A cProfile of the first `/compatibility` request in a fresh backend process (`profile_first_request.py`) breaks down the remaining time in case B:

- ~140 ms: FastAPI 0.141 builds the state of the routes only when it routes the first request (`_populate_api_route_state`, `get_dependant`, pydantic `TypeAdapter`).
- ~75 ms: pydantic builds the models for validation and serialisation the first time they are used.
- ~90 ms in `auth`: the worker opens its first DB connection.

The first request took 338 ms (`total`), the second and third in the same process ~42 ms.

## Explanation

- **The FFS is not slow.** It answers in ~10 ms in case B. It costs ~250 ms only in case A, where it was itself restarted and first loads and parses the ontology.
- **Bug, fixed:** the backend created a new httpx client for every FFS call. That cost ~190 ms for the first one in a worker and ~20 ms for each after. The client was also created when the FFS was marked down, which is why D and E halve.
- **Case B measures a cold worker, not just an empty cache.** Every check in case B is the first request of a freshly restarted worker. Most of the remaining ~380 ms is the worker's cold start (FastAPI routing, pydantic, first DB connection). With a warm worker and an empty cache, the FFS adds ~10 ms.

# Why the compatibility check took ~500 ms

E2 case B (format service warm, backend just restarted, cache empty) took a median of ~500 ms end to end, while the File Format Service (FFS) answers in ~40 ms on its own (Lorenz's measurement). This note records where the time went. The E2 results of the thesis were not rerun for it.

## What changed (branch `fix/format-service-latency`)

| Commit | Change |
| --- | --- |
| `693a7e4` | Every backend response carries a `Server-Timing` header: `total`, and for `/compatibility` `load` (components from the DB), `ffs-client` (creating the httpx client), `ffs` (the calls to the FFS), plus the FFS's own entries prefixed `ffs-`. `compat_probe.py` writes the header into each JSON line. The FFS image is pinned to `0.4.0@sha256:9a0f4f6d…` (the version on `registry-server`, commit `4cd2750`). |
| `b39b698` | One `httpx.AsyncClient` per process instead of one per FFS call. Creating a client builds an SSL context and loads the CA certificates, even for `http://`. |
| `186b25d` | The shared client is opened when a worker starts (lifespan), not by its first request. `auth` (token check, user lookup) is timed as well. |

FFS 0.4.0 sets `Server-Timing` only on `/validate/*`, not on `/format-info` or `/compatibility`, so the backend has to time the calls itself.

## Results

E2 on `registry-server` (8 workers, dataset `dataset-2026-11-19.dump`). Medians in ms. "Rest" is `total` minus the measured steps, per check, then the median. Raw data, `compat-cases.csv`, `compat-steps.csv` and the profile are in `results/latency-2026-12-10.zip` (see the README in it).

| Case | End to end | `auth` | `load` | `ffs-client` | `ffs` | Rest |
| --- | --- | --- | --- | --- | --- | --- |
| A: FFS and backend cold | 773 → 606 | – → 70 | 33 → 33 | 160 → – | 256 → 246 | 278 → 237 |
| **B: backend fresh, cache empty** | **519 → 383** | – → 89 | 40 → 32 | **193 → –** | 9 → 10 | 280 → 233 |
| C: cache warm | 29 → 29 | – → 3 | 17 → 18 | | | 6 → 4 |
| D: FFS stopped | 55 → 25 | – → 2 | 18 → 16 | 24 → – | | 8 → 3 |
| E: FFS hangs | 64 → 31 | – → 3 | 21 → 19 | 25 → – | | 12 → 4 |

`auth` was measured only from `186b25d` on, so in the before run it is part of the rest. `ffs-client` and `ffs` in C and D occur only in the few checks that reached a worker with an empty cache. A cProfile of the first `/compatibility` request in a fresh backend process (`profile_first_request.py`) breaks down the remaining time in case B:

- ~140 ms: FastAPI 0.141 builds the state of the routes only when it routes the first request (`_populate_api_route_state`, `get_dependant`, pydantic `TypeAdapter`).
- ~75 ms: pydantic builds the models for validation and serialisation the first time they are used.
- ~90 ms in `auth`: the worker opens its first DB connection.

The first request took 338 ms (`total`), the second and third in the same process ~42 ms.

## Explanation

- **The FFS is not slow.** It answers in ~10 ms in case B. It costs ~250 ms only in case A, where it was itself restarted and first loads and parses the ontology.
- **Bug, fixed:** the backend created a new httpx client for every FFS call. That cost ~190 ms for the first one in a worker and ~20 ms for each after. The client was also created when the FFS was marked down, which is why D and E halve.
- **Case B measures a cold worker, not just an empty cache.** Every check in case B is the first request of a freshly restarted worker. Most of the remaining ~380 ms is the worker's cold start (FastAPI routing, pydantic, first DB connection). With a warm worker and an empty cache, the FFS adds ~10 ms.

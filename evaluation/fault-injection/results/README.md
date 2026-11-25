# Results of the fault injection

`fault-injection-2026-11-24.zip` holds the final run whose result goes into the thesis. The summary per case is in the column "Final run result" of `../CASES.md`.

| Folder in the archive | Contents |
| --- | --- |
| `main-run/` | all groups with `--outage` (P6), 50 cases. `results.json` and one folder per canvas case (layout see `../README.md`, section Result folders) |
| `l9-run/` | L9 only, backend with `UNPUBLISH_WINDOW_SECONDS=30` (`../l9-window.override.yml`), then back to 86400 s |

## Setup of the final run

| | |
| --- | --- |
| Code | code repository `50b3b21` (all three fixes included) |
| Instance | local, `docker compose`, backend with 8 workers, Node.js 20 in the backend image |
| Data set | `evaluation/benchmark/output/dataset-2026-11-19.dump` (SHA-256 `96491d06…`), the same as in the stress test, restored with `evaluation/benchmark/restore_dataset.sh`, then `seed_components.py` |
| cwltool | 3.3.20261106131234 |
| Ontology | The test components point to the fixed version 1.1.0. Under the mutable URL the Format Service loads, version **1.2.0** was published (SHA-256 `1447b444aa56c49e…`). Its `subClassOf` hierarchy is identical to 1.1.0, only metadata and an imported vocabulary changed |
| Date | 2026-11-24 |

## Before the final run

Pilot runs found three faults that were fixed before the final run: the job file wrote no `format` (`9a7417c`), exported workflow inputs lost `secondaryFiles` (`50b3b21`), the backend image had no Node.js (`9a7417c`).

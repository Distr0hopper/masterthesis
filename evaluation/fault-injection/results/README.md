# Results of the fault injection

`fault-injection-2026-11-24.zip` holds the final run whose result goes into the thesis. `fault-injection-2026-12-11-p4b.zip` holds case P4b, added after the final run, and two reruns of the group Port (see below). The summary per case is in the column "Final run result" of `../CASES.md`.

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

## After the final run: P4b (2026-12-11)

While writing the Background of the thesis, reading `cwl_utils/file_formats.py` (`check_format`) showed that cwltool rejects a file without a format at an input that declares one. P4 had tested a missing format only on the input side, so case P4b (Produce Any → Consume Raster) was added, with its expectation fixed before it ran. It revealed that the connection is rated *unverified* although cwltool rejects the file. A rule rating it *incompatible* was tried (branch `fix/missing-output-format`) and taken back the next day (branch `fix/unverified-missing-output-format`), see `../CASES.md`.

| Folder in `fault-injection-2026-12-11-p4b.zip` | Contents |
| --- | --- |
| `p4b-before-fix/` | P4b alone (`inject.py --case P4b`), before the fix: *unverified*, export 200, the exported and the reference workflow fail when they run |
| `port-after-fix/` | the whole group Port (`inject.py --group port`, without P6) with the rule *incompatible*: P4b *incompatible*, export/sync 400, all other cases as in the final run |
| `port-after-rollback/` | the whole group Port after taking the rule back: P4b *unverified* with a message that names the cwltool behaviour, export 200, run fails; all other cases as in the final run. This is the state the thesis reports |

Both runs used the running local instance with the data set of the final run plus the test component `produce-any` (`seed_components.py --only produce-any`), and cwltool 3.3.20261106131234.


# Evaluation

The experiments of the thesis, one folder per method, each with its own README: what the scripts do, how to repeat them, where the results are.

| Folder | Method | Evidence for |
| --- | --- | --- |
| `benchmark/` | Stress test following Kounev's benchmarking methodology: load series (E1) and the compatibility check special case (E2) | NFR5 (RQ2), latency of the compatibility check (RQ3) |
| `fault-injection/` | Fault injection through the API, compared with `cwltool` | RQ4, RQ3 (group Port), RQ2 (group Lifecycle) |
| `repeat-run/` | Repeat run of the case study on two machines | NFR2, RQ4 (a real exported workflow runs outside the system) |

Outside this folder:

- **RQ1, evaluation of the MoveStore apps:** `automated-packaging/evaluation/`. It belongs to the packager: it imports it, uses its test data (`automated-packaging/input-files/`) and runs in its environment.
- **Case study:** `docs/masterarbeit/case-study.md`

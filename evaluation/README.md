# Evaluation

The experiments of the thesis, one folder per method, each with its own README: what the scripts do, how to repeat them, where the results are.

| Folder | Method | Evidence for |
| --- | --- | --- |
| `movestore/` | Every repository of github.com/movestore through the packager: classify, package, build, run. Runs with the packager's Python (`automated-packaging/.venv`), since it imports it | RQ1 |
| `benchmark/` | Stress test following Kounev's benchmarking methodology: load series (E1) and the compatibility check special case (E2) | NFR3 (RQ2), latency of the compatibility check (RQ3) |
| `fault-injection/` | Fault injection through the API, compared with `cwltool` | RQ4, RQ3 (group Port), RQ2 (group Lifecycle) |
| `repeat-run/` | The exported case study run on two machines | RQ4 (a real exported workflow runs outside the system, the archive needs nothing from the system's machine). Not evidence for reproducibility (FR3, FR10), see `repeat-run/README.md` |

Outside this folder:

- **Case study:** `docs/masterarbeit/case-study.md`

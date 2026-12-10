"""Evaluates the special case of the compatibility check (cases A-E, run_special_case.sh).

Takes one directory per configuration as label=directory and writes, per case and
configuration, the number of checks, median, maximum, how many took longer than 1 s, and
the verdicts. Case E of the first run before the fix was measured with `docker compose pause`,
which does not hang; its replacement is E2.jsonl, used through --case-file E=E2.
With --steps it also writes, per case, configuration and step of the backend's Server-Timing
header (`auth`, `load`, `ffs-client`, `ffs`, `total`), in how many checks the step occurred and
its median, plus `rest`: `total` minus the other steps. Runs before 693a7e4 have no header.
Standard library only:
  python3 evaluation/benchmark/analyze_special.py --out compat-cases.csv [--steps compat-steps.csv] \\
      "1 worker, before fix=evaluation/benchmark/output/special-20261120-0912" ... [--case-file E=E2]
"""

import argparse
import csv
import json
import statistics

CASES = {
    "A": "format service and backend cold",
    "B": "format service warm, backend cache empty",
    "C": "backend cache warm",
    "D": "format service stopped",
    "E": "format service hangs",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("configs", nargs="+", help="label=directory")
    parser.add_argument("--out", required=True)
    parser.add_argument("--steps", help="CSV of the Server-Timing steps per case")
    parser.add_argument("--case-file", action="append", default=[],
                        help="label:case=file for one configuration, e.g. '1 worker, before fix:E=E2'")
    args = parser.parse_args()
    overrides = {}
    for item in args.case_file:
        label, mapping = item.rsplit(":", 1)
        case, file = mapping.split("=")
        overrides[(label, case)] = file

    rows = []
    step_rows = []
    for config in args.configs:
        label, directory = config.split("=", 1)
        commit = open(f"{directory}/commit.txt").read().split()[0][:7]
        for case, condition in CASES.items():
            file = overrides.get((label, case), case)
            checks = [json.loads(line) for line in open(f"{directory}/{file}.jsonl")]
            ms = [c["ms"] for c in checks]
            rows.append({
                "config": label, "commit": commit, "case": case, "condition": condition, "file": f"{file}.jsonl",
                "n": len(ms), "median_ms": round(statistics.median(ms), 1), "max_ms": round(max(ms), 1),
                "over_1s": sum(1 for m in ms if m > 1000),
                "verdicts": "/".join(sorted({c["verdict"] for c in checks})),
            })
            for step, durations in steps_of(checks).items():
                step_rows.append({
                    "config": label, "commit": commit, "case": case, "step": step,
                    "n": len(durations), "median_ms": round(statistics.median(durations), 1),
                })
    with open(args.out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for r in rows:
        print(f"{r['config']:22} {r['case']} n={r['n']:3} median={r['median_ms']:8.1f} max={r['max_ms']:8.1f} >1s={r['over_1s']:2} {r['verdicts']}")
    if args.steps:
        with open(args.steps, "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["config", "commit", "case", "step", "n", "median_ms"])
            writer.writeheader()
            writer.writerows(step_rows)
        for r in step_rows:
            print(f"{r['config']:22} {r['case']} {r['step']:10} n={r['n']:3} median={r['median_ms']:8.1f}")


def steps_of(checks: list[dict]) -> dict[str, list[float]]:
    """Durations per Server-Timing step over all checks that report it, and `rest` per check:
    `total` minus the other steps, the time no step covers."""
    steps: dict[str, list[float]] = {}
    for check in checks:
        timing = parse_timing(check.get("timing"))
        for step, ms in timing.items():
            steps.setdefault(step, []).append(ms)
        if "total" in timing:
            steps.setdefault("rest", []).append(timing["total"] - sum(ms for s, ms in timing.items() if s != "total"))
    return steps


def parse_timing(header: str | None) -> dict[str, float]:
    """`load;dur=17.4, total;dur=23.9` -> {"load": 17.4, "total": 23.9}"""
    timing = {}
    for entry in (header or "").split(","):
        name, _, duration = entry.strip().partition(";dur=")
        if name and duration:
            timing[name] = float(duration)
    return timing


if __name__ == "__main__":
    main()

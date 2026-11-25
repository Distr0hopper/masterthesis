"""Evaluates a load series from the raw request logs (<run>_raw_<worker>.csv).

Per run: drops the warm-up (the first WARMUP seconds after the run's first request) and the
setup requests, then computes per operation p50/p95/p99, the error rate and the throughput.
Per load level: mean over the runs with a 95 % confidence interval (t-distribution), and
the NFR5 verdict - p95 within the operation's limit and error rate below 1 % over all
requests. The mean response time per level (mean_ms) is R in the response time law
X = N / (R + Z); at one user it is R1 of the model line in the throughput figure. Writes
summary.csv next to the runs and prints a table. From the docker stats of the system under test and the vmstat of the load generator it also writes resources.csv:
mean CPU per container and idle CPU of the load generator per level, warm-up dropped.
Several series directories (e.g. a main series and a refinement) are merged by load level.
Standard library only:  python3 evaluation/benchmark/analyze_series.py <series dir> [<series dir> ...] [--out summary.csv]
"""

import argparse
import csv
import glob
import json
import math
import os
import re
import statistics
from collections import defaultdict

LIMITS_MS = {"search": 1000, "details": 1000, "compatibility": 1000, "download": 10000, "export": 10000}
MAX_ERROR_RATE = 0.01
SERVICES = ("backend", "postgres", "frontend", "format-service", "packaging-service", "mailhog", "login-code-purge")
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def percentile(sorted_values: list[float], q: float) -> float:
    """Linear interpolation between closest ranks (like numpy's default)."""
    if not sorted_values:
        return math.nan
    k = (len(sorted_values) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def mean_ci(values: list[float]) -> tuple[float, float]:
    values = [v for v in values if not math.isnan(v)]
    if not values:
        return math.nan, math.nan
    if len(values) == 1:
        return values[0], math.nan
    return statistics.mean(values), T95.get(len(values) - 1, 1.96) * statistics.stdev(values) / math.sqrt(len(values))


def analyze_run(files: list[str], warmup: float, duration: float) -> dict:
    rows = []
    for f in files:
        with open(f) as fh:
            for r in csv.DictReader(fh):
                if r["name"] != "_setup":
                    rows.append((float(r["start"]), r["name"], float(r["ms"]), r["ok"] == "1"))
    if not rows:
        return {}
    t0 = min(r[0] for r in rows)
    steady = [r for r in rows if warmup <= r[0] - t0 < duration]
    span = (max(r[0] for r in steady) - min(r[0] for r in steady)) if steady else 0
    # mean_ms over all requests (failed ones too, like rps): R in the response time law X = N / (R + Z)
    result = {"_all": {"n": len(steady), "errors": sum(1 for r in steady if not r[3]),
                       "rps": len(steady) / span if span else math.nan,
                       "mean_ms": statistics.mean(r[2] for r in steady) if steady else math.nan}}
    for name in LIMITS_MS:
        ok_ms = sorted(r[2] for r in steady if r[1] == name and r[3])
        n = sum(1 for r in steady if r[1] == name)
        result[name] = {"n": n, "errors": n - len(ok_ms), "p50": percentile(ok_ms, 0.5),
                        "p95": percentile(ok_ms, 0.95), "p99": percentile(ok_ms, 0.99)}
    return result


def analyze_resources(name_prefix: str, warmup: float, duration: float) -> dict:
    """Mean CPU per container (docker stats, % of one core) and mean idle CPU of the load
    generator (vmstat), both over the measurement window of one run."""
    cpu: dict[str, list[float]] = defaultdict(list)
    lines = []
    for f in glob.glob(f"{name_prefix}-docker-stats.log"):
        lines = [l.split(" ", 1) for l in open(f) if " " in l]
    if lines:
        t0 = int(lines[0][0])
        for t, payload in lines:
            if warmup <= int(t) - t0 < duration:
                d = json.loads(payload)
                # compose names containers <project>-<service>-<n>
                container = next((s for s in SERVICES if f"-{s}-" in d["Name"]), d["Name"])
                cpu[container].append(float(d["CPUPerc"].rstrip("%")))
    idle = []
    for f in glob.glob(f"{name_prefix}-vmstat.log"):
        rows = [l.split() for l in open(f)][2:]
        rows = rows[int(len(rows) * warmup / duration):]
        idle = [int(r[14]) for r in rows if len(r) > 14 and r[14].isdigit()]
    result = {c: statistics.mean(v) for c, v in cpu.items()}
    if idle:
        result["loadgen_idle"] = statistics.mean(idle)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("series", nargs="+")
    parser.add_argument("--out", help="default: summary.csv in the first series directory")
    parser.add_argument("--warmup", type=float, default=120)
    parser.add_argument("--duration", type=float, default=420)
    args = parser.parse_args()

    runs: dict[int, list[dict]] = defaultdict(list)
    resources: dict[int, list[dict]] = defaultdict(list)
    for series in args.series:
        names = sorted({re.sub(r"_raw_\w+\.csv$", "", os.path.basename(f)) for f in glob.glob(f"{series}/u*-r*_raw_*.csv")})
        for name in names:
            users = int(re.match(r"u(\d+)-r\d+", name).group(1))
            result = analyze_run(glob.glob(f"{series}/{name}_raw_*.csv"), args.warmup, args.duration)
            if result:
                runs[users].append(result)
                resources[users].append(analyze_resources(f"{series}/{name}", args.warmup, args.duration))

    out_rows = []
    print(f"{'users':>5} {'runs':>4} {'req/s':>7} {'errors':>7}  " + "  ".join(f"{n:>17}" for n in LIMITS_MS) + "  NFR5")
    for users in sorted(runs):
        rs = runs[users]
        rps, rps_ci = mean_ci([r["_all"]["rps"] for r in rs])
        err = sum(r["_all"]["errors"] for r in rs) / max(1, sum(r["_all"]["n"] for r in rs))
        cells, passed = [], err < MAX_ERROR_RATE
        mean_ms, mean_ms_ci = mean_ci([r["_all"]["mean_ms"] for r in rs])
        row = {"users": users, "runs": len(rs), "rps": round(rps, 2), "rps_ci": round(rps_ci, 2),
               "mean_ms": round(mean_ms, 1), "mean_ms_ci": round(mean_ms_ci, 1), "error_rate": round(err, 5)}
        for name, limit in LIMITS_MS.items():
            for q in ("p50", "p95", "p99"):
                m, ci = mean_ci([r[name][q] for r in rs])
                row[f"{name}_{q}"], row[f"{name}_{q}_ci"] = round(m, 1), round(ci, 1)
            p95 = row[f"{name}_p95"]
            passed = passed and p95 <= limit
            cells.append(f"{p95:7.0f}±{row[f'{name}_p95_ci']:<5.0f}{'✓' if p95 <= limit else '✗'}  ")
        row["nfr5"] = passed
        out_rows.append(row)
        print(f"{users:>5} {len(rs):>4} {rps:7.1f} {err:7.2%}  " + "".join(f"{c:>19}" for c in cells) + ("  ✓" if passed else "  ✗"))

    out = args.out or os.path.join(args.series[0], "summary.csv")
    with open(out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(out_rows[0]))
        writer.writeheader()
        writer.writerows(out_rows)
    res_rows = []
    for users in sorted(resources):
        row = {"users": users}
        for key in ("backend", "postgres", "frontend", "loadgen_idle"):
            m, ci = mean_ci([r[key] for r in resources[users] if key in r])
            row[key], row[f"{key}_ci"] = round(m, 1), round(ci, 1)
        res_rows.append(row)
    res_out = os.path.join(os.path.dirname(out), "resources.csv")
    with open(res_out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(res_rows[0]))
        writer.writeheader()
        writer.writerows(res_rows)

    print(f"\np95 in ms (mean ± 95 % CI over runs), warm-up {args.warmup:.0f} s dropped; written to {out} and {res_out}")


if __name__ == "__main__":
    main()

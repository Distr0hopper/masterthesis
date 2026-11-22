"""Evaluates a load series from the raw request logs (<run>_raw_<worker>.csv).

Per run: drops the warm-up (the first WARMUP seconds after the run's first request) and the
setup requests, then computes per operation p50/p95/p99, the error rate and the throughput.
Per load level: mean over the runs with a 95 % confidence interval (t-distribution), and
the NFR5 verdict - p95 within the operation's limit and error rate below 1 % over all
requests. Writes summary.csv next to the runs and prints a table.
Several series directories (e.g. a main series and a refinement) are merged by load level.
Standard library only:  python3 benchmark/analyze_series.py <series dir> [<series dir> ...] [--out summary.csv]
"""

import argparse
import csv
import glob
import math
import os
import re
import statistics
from collections import defaultdict

LIMITS_MS = {"search": 1000, "details": 1000, "compatibility": 1000, "download": 10000, "export": 10000}
MAX_ERROR_RATE = 0.01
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
    result = {"_all": {"n": len(steady), "errors": sum(1 for r in steady if not r[3]),
                       "rps": len(steady) / span if span else math.nan}}
    for name in LIMITS_MS:
        ok_ms = sorted(r[2] for r in steady if r[1] == name and r[3])
        n = sum(1 for r in steady if r[1] == name)
        result[name] = {"n": n, "errors": n - len(ok_ms), "p50": percentile(ok_ms, 0.5),
                        "p95": percentile(ok_ms, 0.95), "p99": percentile(ok_ms, 0.99)}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("series", nargs="+")
    parser.add_argument("--out", help="default: summary.csv in the first series directory")
    parser.add_argument("--warmup", type=float, default=120)
    parser.add_argument("--duration", type=float, default=420)
    args = parser.parse_args()

    runs: dict[int, list[dict]] = defaultdict(list)
    for series in args.series:
        names = sorted({re.sub(r"_raw_\w+\.csv$", "", os.path.basename(f)) for f in glob.glob(f"{series}/u*-r*_raw_*.csv")})
        for name in names:
            users = int(re.match(r"u(\d+)-r\d+", name).group(1))
            result = analyze_run(glob.glob(f"{series}/{name}_raw_*.csv"), args.warmup, args.duration)
            if result:
                runs[users].append(result)

    out_rows = []
    print(f"{'users':>5} {'runs':>4} {'req/s':>7} {'errors':>7}  " + "  ".join(f"{n:>17}" for n in LIMITS_MS) + "  NFR5")
    for users in sorted(runs):
        rs = runs[users]
        rps, rps_ci = mean_ci([r["_all"]["rps"] for r in rs])
        err = sum(r["_all"]["errors"] for r in rs) / max(1, sum(r["_all"]["n"] for r in rs))
        cells, passed = [], err < MAX_ERROR_RATE
        row = {"users": users, "runs": len(rs), "rps": round(rps, 2), "rps_ci": round(rps_ci, 2), "error_rate": round(err, 5)}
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
    print(f"\np95 in ms (mean ± 95 % CI over runs), warm-up {args.warmup:.0f} s dropped; written to {out}")


if __name__ == "__main__":
    main()

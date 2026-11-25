"""Runs the cases of the fault injection (evaluation/fault-injection/CASES.md) through the API and
records, per case, when and how the repository reacts - and what cwltool makes of the same
workflow in plain CWL.

Only the entry point: the cases live in cases/<group>.py, what they share in lib/ (api.py
for the repository, cwl.py for cwltool). One run, all groups or some, writes one folder
evaluation/fault-injection/results/<run>/ (results.json, one folder per case). Needs the test
components of the account fault-injection@example.org (seed_components.py).
Standard library only:
  python3 evaluation/fault-injection/inject.py [--group port] [--case P2] [--outage] [--window 30]
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from cases import canvas, graph, ingestion, lifecycle, outside, port
from lib.api import Context

HERE = Path(__file__).resolve().parent

#: in the order they run - a later group may depend on what an earlier one left behind
GROUPS = {"port": port, "canvas": canvas, "graph": graph, "ingestion": ingestion, "lifecycle": lifecycle, "outside": outside}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--mailhog", default="http://localhost:8025")
    parser.add_argument("--group", choices=list(GROUPS), action="append")
    parser.add_argument("--case", action="append", help="only these case ids, e.g. P2")
    parser.add_argument("--outage", action="store_true", help="also P6: stops the local format service for a while")
    parser.add_argument(
        "--window", type=int, help="also L9: UNPUBLISH_WINDOW_SECONDS of the instance (set short for the run)"
    )
    args = parser.parse_args()

    out = HERE / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    ctx = Context(args.api, args.mailhog, out, args.window)
    results = []
    for name, group in GROUPS.items():
        if args.group and name not in args.group:
            continue
        cases = {**group.CASES, **(getattr(group, "OUTAGE_CASES", {}) if args.outage else {})}
        for case_id, run in cases.items():
            if args.case and case_id not in args.case:
                continue
            print(f"--- {case_id}", flush=True)
            result = run(ctx)
            results.append(result)
            print(json.dumps(summary(result), ensure_ascii=False), flush=True)
    (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"results: {out}")


def summary(result: dict) -> dict:
    """One line per case: what happened at each moment, without the raw bodies."""
    s = {"case": result["case"]}
    if "connect" in result:
        s["connect"] = [(c.get("status"), c.get("reason"), c.get("seconds")) for c in result["connect"]]
    if "validation" in result:
        s["problems"] = [(p["type"], "block" if p["blocking"] else "warn") for p in result["validation"]["problems"]]
        s["export"] = result["export"]["httpStatus"]
    if "sync" in result:
        s["sync"] = result["sync"]["httpStatus"]
    if "save" in result:
        s["save"] = result["save"]["httpStatus"]
    if "setup" in result and "httpStatus" in result["setup"]:
        s["setup"] = result["setup"]["httpStatus"]
    if "upload" in result:
        s["upload"] = result["upload"]["httpStatus"]
    if "import" in result:
        s["import"] = result["import"]["httpStatus"]
        if "parse" in result["import"]:
            s["parse"] = result["import"]["parse"]["httpStatus"]
    if "assign" in result:
        s["assign"] = {label: a["httpStatus"] for label, a in result["assign"].items()}
    for sub in ("X9a", "X9b"):
        if sub in result:
            s[sub] = summary(result[sub])
    if "steps" in result:
        s["steps"] = [f"{st['label']}: {st['httpStatus']}" for st in result["steps"]]
    if "skipped" in result:
        s["skipped"] = result["skipped"]
    tool = result.get("cwltool", {})
    for where in ("reference", "exported"):
        if where in tool:
            s[f"cwltool.{where}"] = {
                k: v.get("exitCode") if isinstance(v, dict) else "skipped"
                for k, v in tool[where].items()
                if k in ("validate", "run")
            }
    return s


if __name__ == "__main__":
    main()

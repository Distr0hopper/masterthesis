"""Single compatibility checks of the one edge whose ports both declare a format, so that the
backend has to ask the format service: write-shapefile-lines.lines_gpkg (eo:GeoPackage) ->
max-line-length.lines (eo:Vector), the second edge of the case study.

Sends the checks one after another, without background load, and writes one JSON line per
check (milliseconds, HTTP status, the verdict and its reason, and the backend's Server-Timing
header: `load`, `ffs-client`, `ffs`, `total`) to stdout.
Standard library only:  python3 evaluation/benchmark/compat_probe.py --api URL --count 10
"""

import argparse
import json
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANVAS = json.loads((HERE / "fixtures/cross-domain-workflow.canvas.json").read_text())
SOURCE, SOURCE_PORT, TARGET, TARGET_PORT = "write-shapefile-lines", "lines_gpkg", "max-line-length", "lines"


def component_id(name: str) -> str:
    return next(n["data"]["componentId"] for n in CANVAS["nodes"] if n["data"]["label"] == name)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", required=True)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--users", default=str(HERE / "output/users.json"))
    parser.add_argument("--case", default="")
    args = parser.parse_args()

    token = json.loads(Path(args.users).read_text())[0]["token"]
    body = json.dumps({"connections": [{
        "sourceComponentId": component_id(SOURCE), "sourcePort": SOURCE_PORT,
        "targetComponentId": component_id(TARGET), "targetPort": TARGET_PORT,
    }]}).encode()
    for i in range(1, args.count + 1):
        request = urllib.request.Request(f"{args.api}/compatibility", data=body, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("Authorization", f"Bearer {token}")
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read())["results"][0]
            status = response.status
            timing = response.headers.get("Server-Timing")
        ms = (time.perf_counter() - started) * 1000
        print(json.dumps({"case": args.case, "i": i, "ms": round(ms, 1), "http": status,
                          "verdict": result["status"], "reason": result.get("reason"), "timing": timing}), flush=True)


if __name__ == "__main__":
    main()

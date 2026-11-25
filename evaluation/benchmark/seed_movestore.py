"""Seed the data set of the stress test with the packaged MoveStore apps.

Packages every R function app that the RQ1 evaluation could package (status success,
run_failed or build_failed in automated-packaging/evaluation/output/results.csv) through
the repository's own API, then publishes it. Writes one line per app to
evaluation/benchmark/output/seed_movestore.csv, including the commit that was packaged.

Needs the whole compose running (backend, packaging-service with GITHUB_TOKEN, mailhog).
Standard library only:  python3 evaluation/benchmark/seed_movestore.py [--api http://localhost:8000]
"""

import argparse
import csv
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS = ROOT / "automated-packaging/evaluation/output/results.csv"
OUTPUT = ROOT / "evaluation/benchmark/output/seed_movestore.csv"
PACKAGED = {"success", "run_failed", "build_failed"}
SEED_EMAIL = "seed-movestore@example.org"


def call(method: str, url: str, body: dict | None = None, token: str | None = None, timeout: float = 300):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            return error.code, json.loads(raw)
        except ValueError:
            return error.code, raw.decode(errors="replace")


def login(api: str, mailhog: str, email: str) -> str:
    status, body = call("POST", f"{api}/auth/otp/request", {"email": email})
    if status != 200:
        raise SystemExit(f"OTP request failed: {status} {body}")
    for _ in range(20):
        _, messages = call("GET", f"{mailhog}/api/v2/search?kind=to&query={email}")
        for item in (messages or {}).get("items", []):
            match = re.search(r"login code is (\d{6})", item["Content"]["Body"])
            if match:
                status, auth = call("POST", f"{api}/auth/otp/verify", {"email": email, "code": match.group(1)})
                if status != 200:
                    raise SystemExit(f"OTP verify failed: {status} {auth}")
                return auth["accessToken"]
        time.sleep(0.5)
    raise SystemExit(f"no login code for {email} in Mailhog")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--mailhog", default="http://localhost:8025")
    args = parser.parse_args()

    apps = [row for row in csv.DictReader(RESULTS.open()) if row["status"] in PACKAGED]
    print(f"{len(apps)} apps to package")
    token = login(args.api, args.mailhog, SEED_EMAIL)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["repo", "rq1_status", "rq1_commit", "packaged_commit", "same_commit", "package", "publish", "seconds", "error"])
        for i, app in enumerate(apps, 1):
            started = time.monotonic()
            status, tool = call("POST", f"{args.api}/tools/package", {"repoUrl": app["url"], "domains": ["animal_behavior"]}, token)
            publish, error, commit = "", "", ""
            if status == 201:
                commit = tool.get("repoCommitSha") or ""
                publish_status, body = call(
                    "POST", f"{args.api}/components/{tool['id']}/commands", {"command": "PUBLISH"}, token
                )
                publish = str(publish_status)
                if publish_status >= 300:
                    error = json.dumps(body)[:300]
            else:
                error = json.dumps(tool)[:300]
            seconds = round(time.monotonic() - started, 1)
            writer.writerow([
                app["repo"], app["status"], app["commit_sha"], commit,
                commit == app["commit_sha"] if commit and app["commit_sha"] else "",
                status, publish, seconds, error,
            ])
            out.flush()
            print(f"[{i:3}/{len(apps)}] {app['repo']:45} package={status} publish={publish or '-'} {seconds}s {error[:80]}")


if __name__ == "__main__":
    main()

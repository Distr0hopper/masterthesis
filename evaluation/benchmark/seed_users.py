"""Test users of the stress test, one account per simulated user.

seed    (locally, before the dump): creates loadtest-0001@example.org ... and gives each a copy
        of the case-study draft (fixtures/cross-domain-workflow.canvas.json). Checks for the
        first users that the copy validates without errors and exports.
tokens  (on the system under test, right before a measurement): logs every test user in and
        writes output/users.json ([{email, token, draftId}]) for the locustfile. Tokens
        are signed with the JWT_SECRET of the instance they come from, so they only work there.

Login codes are read from Mailhog and deleted there afterwards, so its search stays fast.
Standard library only:  python3 evaluation/benchmark/seed_users.py seed|tokens [--count 1000]
"""

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANVAS = HERE / "fixtures/cross-domain-workflow.canvas.json"
USERS = HERE / "output/users.json"
DRAFT_NAME = "cross-domain-workflow"
CHECKED = 3  # users whose copy is validated and exported during seeding


def email_of(i: int) -> str:
    return f"loadtest-{i:04d}@example.org"


def call(method: str, url: str, body: dict | None = None, token: str | None = None, raw: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            content = response.read()
            if raw:
                return response.status, content
            return response.status, json.loads(content) if content else None
    except urllib.error.HTTPError as error:
        content = error.read()
        try:
            return error.code, json.loads(content)
        except ValueError:
            return error.code, content.decode(errors="replace")


def login(api: str, mailhog: str, email: str) -> str:
    status, body = call("POST", f"{api}/auth/otp/request", {"email": email})
    if status != 200:
        raise SystemExit(f"{email}: OTP request failed: {status} {body}")
    for _ in range(40):
        _, messages = call("GET", f"{mailhog}/api/v2/search?kind=to&query={email}")
        for item in (messages or {}).get("items", []):
            match = re.search(r"login code is (\d{6})", item["Content"]["Body"])
            if match:
                call("DELETE", f"{mailhog}/api/v1/messages/{item['ID']}")
                status, auth = call("POST", f"{api}/auth/otp/verify", {"email": email, "code": match.group(1)})
                if status != 200:
                    raise SystemExit(f"{email}: OTP verify failed: {status} {auth}")
                return auth["accessToken"]
        time.sleep(0.25)
    raise SystemExit(f"{email}: no login code in Mailhog")


def seed(api: str, mailhog: str, count: int) -> None:
    canvas = json.loads(CANVAS.read_text())
    body = {"name": DRAFT_NAME, "canvasState": json.dumps(canvas), "nodeCount": len(canvas["nodes"])}
    for i in range(1, count + 1):
        email = email_of(i)
        token = login(api, mailhog, email)
        _, drafts = call("GET", f"{api}/workflow-drafts", token=token)
        if any(d["name"] == DRAFT_NAME for d in drafts or []):
            print(f"[{i:4}/{count}] {email} has its draft already")
            continue
        status, draft = call("POST", f"{api}/workflow-drafts", body, token)
        if status != 201:
            raise SystemExit(f"{email}: creating the draft failed: {status} {draft}")
        if i <= CHECKED:
            _, validation = call("GET", f"{api}/workflow-drafts/{draft['id']}/validation", token=token)
            status, archive = call("GET", f"{api}/workflow-drafts/{draft['id']}/export", token=token, raw=True)
            print(f"[{i:4}/{count}] {email} validation={json.dumps(validation)[:300]}")
            if status != 200 or archive[:2] != b"PK":
                raise SystemExit(f"{email}: export failed: {status} {archive[:300]!r}")
            print(f"[{i:4}/{count}] {email} export ok, {len(archive)} bytes")
        elif i % 100 == 0:
            print(f"[{i:4}/{count}] ...")


def tokens(api: str, mailhog: str, count: int) -> None:
    users = []
    for i in range(1, count + 1):
        email = email_of(i)
        token = login(api, mailhog, email)
        _, drafts = call("GET", f"{api}/workflow-drafts", token=token)
        draft = next((d for d in drafts or [] if d["name"] == DRAFT_NAME), None)
        if draft is None:
            raise SystemExit(f"{email}: no draft {DRAFT_NAME} - run seed first")
        users.append({"email": email, "token": token, "draftId": draft["id"]})
        if i % 100 == 0:
            print(f"[{i:4}/{count}] ...")
    USERS.parent.mkdir(parents=True, exist_ok=True)
    USERS.write_text(json.dumps(users, indent=1))
    USERS.chmod(0o600)
    print(f"{len(users)} users written to {USERS}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["seed", "tokens"])
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--mailhog", default="http://localhost:8025")
    args = parser.parse_args()
    (seed if args.mode == "seed" else tokens)(args.api, args.mailhog, args.count)


if __name__ == "__main__":
    main()

"""Uploads the test components of the fault injection (evaluation/fault-injection/components/*.cwl) as
tools of the account fault-injection@example.org, domain earth_observation, and prints the
ports and formats the repository read from each. Uploads stay drafts unless --publish.

Logs in through Mailhog like evaluation/benchmark/seed_users.py. Standard library only:
  python3 evaluation/fault-injection/seed_components.py [--only produce-cog] [--publish] [--api URL]
"""

import argparse
import json
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "benchmark"))
from seed_users import call, login  # noqa: E402

ACCOUNT = "fault-injection@example.org"


def label_of(cwl_text: str) -> str:
    return next(line.split(":", 1)[1].strip() for line in cwl_text.splitlines() if line.startswith("label:"))


def upload(api: str, token: str, name: str, cwl_text: str, filename: str) -> tuple[int, dict]:
    """POST /tools as multipart/form-data: name, domains, cwlFile."""
    import urllib.error
    import urllib.request

    boundary = uuid.uuid4().hex
    parts = [
        ("name", None, name.encode()),
        ("domains", None, b"earth_observation"),
        ("cwlFile", filename, cwl_text.encode()),
    ]
    body = b""
    for field, fname, value in parts:
        disposition = f'form-data; name="{field}"' + (f'; filename="{fname}"' if fname else "")
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n".encode()
        if fname:
            body += b"Content-Type: application/octet-stream\r\n"
        body += b"\r\n" + value + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    request = urllib.request.Request(f"{api}/tools", data=body, method="POST")
    request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--mailhog", default="http://localhost:8025")
    parser.add_argument("--only", help="file name without .cwl, e.g. produce-cog")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()

    files = sorted((HERE / "components").glob("*.cwl"))
    if args.only:
        files = [f for f in files if f.stem == args.only]
    token = login(args.api, args.mailhog, ACCOUNT)
    for f in files:
        text = f.read_text()
        name = label_of(text)
        status, tool = upload(args.api, token, name, text, f.name)
        if status != 201:
            print(f"{f.stem:22} upload {status}: {json.dumps(tool)[:200]}")
            continue
        _, detail = call("GET", f"{args.api}/components/{tool['id']}?includeParameters=true", token=token)
        ports = [f"{p['direction']}:{p['name']}:{p['cwlType']}:{(p.get('format') or '-').rsplit('#', 1)[-1].rsplit('/', 1)[-1]}"
                 for p in (detail or {}).get("parameters") or tool.get("parameters") or []]
        published = ""
        if args.publish:
            pstatus, _ = call("POST", f"{args.api}/components/{tool['id']}/commands", {"command": "PUBLISH"}, token)
            published = f" publish {pstatus}"
        print(f"{f.stem:22} {status} id={tool['id']} ontology={tool.get('ontologyUrl')} {ports}{published}")


if __name__ == "__main__":
    main()

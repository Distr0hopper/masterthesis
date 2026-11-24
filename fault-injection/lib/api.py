"""The repository side of a case: the account and its test components, drafts with a canvas
as the builder writes it, and the moments a case is checked at (connect, validate, export,
sync, import). Standard library only."""

import io
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path

from lib import cwl
from lib.cwl import COMPONENTS, Edge

sys.path.insert(0, str(cwl.HERE.parent / "benchmark"))
from seed_users import call, login  # noqa: E402

from seed_components import ACCOUNT, upload  # noqa: E402  (one place for the account)

#: test components a case uploads itself instead of finding them in the account: X10
#: uploads produce-string-js to see whether the repository accepts it (refused until the
#: backend image had Node.js, 2026-11-24)
UPLOAD_REFUSED = frozenset({"produce-string-js"})

#: account B: owns what account A must not see (someone else's draft)
ACCOUNT_B = "fault-injection-b@example.org"


class Context:
    """One run: the API, account A's token, the test components and the results folder."""

    def __init__(self, api: str, mailhog: str, out: Path, window: int | None = None):
        self.api, self.mailhog, self.out = api, mailhog, out
        #: UNPUBLISH_WINDOW_SECONDS of the instance, if a case may wait it out (L9)
        self.window = window
        self.token = login(api, mailhog, ACCOUNT)
        self.run_id = out.name
        self.components = self._my_components()

    def _my_components(self) -> dict[str, dict]:
        """{file stem: component with parameters} for the test components of account A."""
        _, me = call("GET", f"{self.api}/users/me", token=self.token)
        _, page = call(
            "GET",
            f"{self.api}/components?createdBy={me['id']}&includeMyDrafts=true&includeParameters=true&limit=50",
            token=self.token,
        )
        by_label = {c["name"]: c for c in page["content"]}
        found = {}
        for f in sorted(COMPONENTS.glob("*.cwl")):
            label = next(line.split(":", 1)[1].strip() for line in f.read_text().splitlines() if line.startswith("label:"))
            if label in by_label:
                found[f.stem] = by_label[label]
        missing = [f.stem for f in COMPONENTS.glob("*.cwl") if f.stem not in found and f.stem not in UPLOAD_REFUSED]
        if missing:
            raise SystemExit(f"not uploaded yet (seed_components.py --only ...): {missing}")
        return found

    def id_of(self, ref: str) -> str:
        """The component id of a test component's file stem - anything else is an id already."""
        return self.components[ref]["id"] if ref in self.components else ref

    @property
    def token_b(self) -> str:
        """Account B, logged in on first use."""
        if not hasattr(self, "_token_b"):
            self._token_b = login(self.api, self.mailhog, ACCOUNT_B)
        return self._token_b

    def upload_copy(self, stem: str, name: str, token: str | None = None) -> str:
        """A test component uploaded again under another name (as a draft) - for cases that
        delete it or need it to belong to account B. Returns its id."""
        f = COMPONENTS / f"{stem}.cwl"
        status, tool = upload(self.api, token or self.token, name, f.read_text(), f.name)
        if status != 201:
            raise RuntimeError(f"upload of {name} failed: {status} {tool}")
        return tool["id"]


# ---------------------------------------------------------------- canvas


def edge_case(producer: str, out: str, consumer: str, inp: str) -> tuple[dict[str, str], list[Edge]]:
    """Two nodes a -> b and the one edge between them."""
    return {"a": producer, "b": consumer}, [("a", out, "b", inp)]


def canvas(ctx: Context, nodes: dict[str, str | None], edges: list[Edge]) -> dict:
    """A canvas in the shape the builder saves (lib/canvasState.ts), so it also opens there.
    nodes: {node id: component file stem, or a raw componentId, or None for no component}."""
    flow_nodes = []
    for i, (node_id, ref) in enumerate(nodes.items()):
        component = ctx.components.get(ref) if ref else None
        data = {
            "componentId": component["id"] if component else ref,
            "kind": "tool",
            "label": component["name"] if component else node_id,
            "domains": ["earth_observation"],
            "parameters": component.get("parameters", []) if component else [],
            "parameterValues": {},
        }
        if ref is None:
            del data["componentId"]
        flow_nodes.append({"id": node_id, "type": "componentNode", "position": {"x": 300 * i, "y": 100}, "data": data})
    flow_edges = [
        {"id": f"e-{s}-{sp}-{t}-{tp}", "type": "componentEdge", "source": s, "sourceHandle": sp, "target": t, "targetHandle": tp}
        for s, sp, t, tp in edges
    ]
    return {"nodes": flow_nodes, "edges": flow_edges}


def create_draft(ctx: Context, name: str, state: dict, token: str | None = None) -> str:
    body = {"name": name, "canvasState": json.dumps(state), "nodeCount": len(state["nodes"])}
    status, draft = call("POST", f"{ctx.api}/workflow-drafts", body, token or ctx.token)
    if status != 201:
        raise RuntimeError(f"draft not created: {status} {draft}")
    return draft["id"]


# ---------------------------------------------------------------- moments


def connect(ctx: Context, nodes: dict[str, str | None], edges: list[Edge]) -> list[dict]:
    """What the builder asks when the edges are drawn - for every edge between two nodes that
    name a component, also one that is deleted or someone else's (the builder only sends
    what is on the canvas, the API takes any id)."""
    connections = [
        {
            "sourceComponentId": ctx.id_of(nodes[s]),
            "sourcePort": sp,
            "targetComponentId": ctx.id_of(nodes[t]),
            "targetPort": tp,
        }
        for s, sp, t, tp in edges
        if nodes.get(s) and nodes.get(t)
    ]
    if not connections:
        return []
    start = time.monotonic()
    status, body = call("POST", f"{ctx.api}/compatibility", {"connections": connections}, ctx.token)
    elapsed = round(time.monotonic() - start, 2)
    if status != 200:
        return [{"httpStatus": status, "body": body}]
    return [{**r, "seconds": elapsed} for r in body["results"]]


def check_draft(ctx: Context, case_dir: Path, draft_id: str, sync: bool = True) -> dict:
    """validate, export (the archive lands in case_dir/export.zip) and, unless sync=False, sync."""
    _, validation = call("GET", f"{ctx.api}/workflow-drafts/{draft_id}/validation", token=ctx.token)
    status, content = call("GET", f"{ctx.api}/workflow-drafts/{draft_id}/export", token=ctx.token, raw=True)
    export = {"httpStatus": status}
    if status == 200:
        (case_dir / "export.zip").write_bytes(content)
    else:
        export["body"] = content if isinstance(content, dict) else content.decode(errors="replace")
    result = {"validation": validation, "export": export}
    if sync:
        status, body = call("POST", f"{ctx.api}/workflow-drafts/{draft_id}/sync", token=ctx.token)
        result["sync"] = {"httpStatus": status, "body": body}
    return result


def run_canvas_case(
    ctx: Context,
    case_id: str,
    nodes: dict,
    edges: list[Edge],
    name: str | None = None,
    after_create: Callable[[], dict] | None = None,
) -> dict:
    """A draft with this canvas, checked at every moment, and cwltool on the same workflow.
    after_create runs between saving the draft and the checks (e.g. deleting a component
    on it) and its return value lands in the result under "setup"."""
    case_dir = ctx.out / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    draft_id = create_draft(ctx, f"fi-{case_id.lower()}-{ctx.run_id}" if name is None else name, canvas(ctx, nodes, edges))
    result = {"case": case_id, "draftId": draft_id}
    if after_create:
        result["setup"] = after_create()
    result["connect"] = connect(ctx, nodes, edges)
    result.update(check_draft(ctx, case_dir, draft_id))
    # cwltool needs a file for every node - not there for a node without, or with a foreign, component
    if all(stem in ctx.components for stem in nodes.values()):
        result["cwltool"] = cwl.check(case_dir, nodes, edges)
    return result


# ---------------------------------------------------------------- import


def reference_archive(nodes: dict, edges: list[Edge]) -> dict[str, str]:
    """{file name: content} of the reference workflow and its component files - what an
    import uploads. Cases that need a broken archive change it before."""
    files = {"workflow.cwl": json.dumps(cwl.reference_workflow(nodes, edges), indent=2)}
    for stem in set(nodes.values()):
        files[f"{stem}.cwl"] = (COMPONENTS / f"{stem}.cwl").read_text()
    return files


def zipped(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buffer.getvalue()


def import_archive(
    ctx: Context,
    files: dict[str, str],
    reuse: dict[str, str],
    name: str | None = None,
    new_version_of: str | None = None,
    parse_first: bool = False,
) -> dict:
    """Import a workflow: POST /workflows, or with new_version_of POST /workflows/{id}/versions.
    Every step reuses an existing component (reuse: {step id: file stem or component id}).
    With parse_first, POST /workflows/parse comes before - the preview the upload dialog shows.
    Returns {"parse"?, "httpStatus", "body"}."""
    archive = zipped(files)
    result = {}
    if parse_first:
        status, body = multipart(ctx, "/workflows/parse", [("file", "workflow.zip", archive)])
        result["parse"] = {"httpStatus": status, "body": body}
    configs = [{"stepId": step, "reuseComponentId": ctx.id_of(ref)} for step, ref in reuse.items()]
    parts = [("componentConfigs", None, json.dumps(configs).encode()), ("file", "workflow.zip", archive)]
    if new_version_of:
        path = f"/workflows/{new_version_of}/versions"
    else:
        path = "/workflows"
        parts = [("name", None, (name or "").encode()), ("domains", None, b"earth_observation"), *parts]
    status, body = multipart(ctx, path, parts)
    result.update({"httpStatus": status, "body": body})
    return result


def import_workflow(ctx: Context, name: str, nodes: dict, edges: list[Edge], reuse: dict[str, str]) -> tuple[int, dict]:
    """The reference workflow of nodes/edges imported as a new workflow (POST /workflows)."""
    result = import_archive(ctx, reference_archive(nodes, edges), reuse, name=name)
    return result["httpStatus"], result["body"]


def update_draft(ctx: Context, draft_id: str, name: str, state: dict, token: str | None = None) -> int:
    body = {"name": name, "canvasState": json.dumps(state), "nodeCount": len(state["nodes"])}
    status, _ = call("PUT", f"{ctx.api}/workflow-drafts/{draft_id}", body, token or ctx.token)
    return status


def sync(ctx: Context, draft_id: str, token: str | None = None) -> tuple[int, dict]:
    return call("POST", f"{ctx.api}/workflow-drafts/{draft_id}/sync", token=token or ctx.token)


# ---------------------------------------------------------------- lifecycle


def command(ctx: Context, component_id: str, name: str, token: str | None = None, **payload) -> dict:
    """POST /components/{id}/commands, e.g. command(ctx, id, "PUBLISH", publishComponents=True).
    Returns {"command", "httpStatus", "body"} - what a lifecycle case records."""
    status, body = call(
        "POST", f"{ctx.api}/components/{component_id}/commands", {"command": name, **payload}, token or ctx.token
    )
    return {"command": name, "httpStatus": status, "body": body if status >= 400 else (body or {}).get("status")}


def published_copy(ctx: Context, stem: str, name: str, token: str | None = None) -> str:
    """A test component uploaded under its own name and published - for the cases that need
    something public. Returns its id."""
    component_id = ctx.upload_copy(stem, name, token)
    result = command(ctx, component_id, "PUBLISH", token)
    if result["httpStatus"] != 200:
        raise RuntimeError(f"publish of {name} failed: {result}")
    return component_id


def synced_workflow(ctx: Context, name: str, state: dict, token: str | None = None, domain: bool = True) -> tuple[str, str]:
    """A builder workflow: draft saved and synced, with domain earth_observation unless
    domain=False (a sync leaves it without one). Returns (draft id, workflow id)."""
    draft_id = create_draft(ctx, name, state, token)
    status, body = sync(ctx, draft_id, token)
    if status != 201:
        raise RuntimeError(f"sync of {name} failed: {status} {body}")
    if domain:
        command(ctx, body["workflowId"], "UPDATE_DOMAIN", token, domains=["earth_observation"])
    return draft_id, body["workflowId"]


def multipart(ctx: Context, path: str, parts: list[tuple[str, str | None, bytes]]) -> tuple[int, dict]:
    """POST multipart/form-data: parts are (field, file name or None, content)."""
    boundary = uuid.uuid4().hex
    body = b""
    for field, fname, value in parts:
        disposition = f'form-data; name="{field}"' + (f'; filename="{fname}"' if fname else "")
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n".encode()
        if fname:
            body += b"Content-Type: application/octet-stream\r\n"
        body += b"\r\n" + value + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    request = urllib.request.Request(f"{ctx.api}{path}", data=body, method="POST")
    request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    request.add_header("Authorization", f"Bearer {ctx.token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        content = error.read()
        try:
            return error.code, json.loads(content)
        except ValueError:
            return error.code, {"raw": content.decode(errors="replace")}

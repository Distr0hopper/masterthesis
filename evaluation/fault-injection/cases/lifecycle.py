"""Group Status lifecycle (RQ2): sequences of commands against the rules of who may run,
publish, withdraw and delete what. Each case builds what it needs under its own names, so
the cases stay independent. Every case records each command it sends (result["steps"]),
the setup ones too: a setup command that fails makes the case invalid, not a finding.
See CASES.md.

What the cases use:
- published copies of Produce/Consume GeoJSON (published_copy), so a workflow of them
  can go public;
- workflows from the builder (synced_workflow) or imported (import_workflow);
- account B for what belongs to someone else.
"""

import time

from lib.api import (
    Context,
    call,
    canvas,
    command,
    create_draft,
    import_workflow,
    multipart,
    published_copy,
    sync,
    synced_workflow,
    update_draft,
)
from lib.cwl import COMPONENTS

EDGES = [("a", "geojson", "b", "geojson")]
FILES = {"a": "produce-geojson", "b": "consume-geojson"}


def _name(ctx: Context, case_id: str, what: str) -> str:
    return f"fi-{case_id.lower()}-{what}-{ctx.run_id}"


def _step(label: str, result: dict) -> dict:
    return {"label": label, **result}


def _pair(ctx: Context, case_id: str, token: str | None = None) -> dict[str, str]:
    """{node: component id} of a published Produce GeoJSON (a) and Consume GeoJSON (b)."""
    return {
        "a": published_copy(ctx, "produce-geojson", _name(ctx, case_id, "pg"), token),
        "b": published_copy(ctx, "consume-geojson", _name(ctx, case_id, "cg"), token),
    }


def _imported(ctx: Context, case_id: str, bind: dict[str, str]) -> dict:
    """The P0a workflow imported, its steps bound to `bind` ({step: component id})."""
    status, workflow = import_workflow(ctx, _name(ctx, case_id, "wi"), FILES, EDGES, bind)
    if status != 201:
        raise RuntimeError(f"import failed: {status} {workflow}")
    return workflow


def _assign(ctx: Context, workflow: dict, step_id: str, component_id: str | None, token: str | None = None) -> dict:
    step = next(s for s in workflow["steps"] if s["stepId"] == step_id)
    status, body = call(
        "PATCH", f"{ctx.api}/workflows/steps/{step['id']}", {"componentId": component_id}, token or ctx.token
    )
    return {"command": "ASSIGN", "httpStatus": status, "body": body if status >= 400 else body.get("matchStatus")}


def _case(case_id: str, steps: list[dict], **extra) -> dict:
    return {"case": case_id, "steps": steps, **extra}


# ---------------------------------------------------------------- binding


def l1(ctx: Context) -> dict:
    """Binding a step to something it may not run: L1a a draft of account B, L1b a
    deprecated version. The step originally runs A's own published Produce GeoJSON."""
    pair = _pair(ctx, "L1")
    workflow = _imported(ctx, "L1", pair)
    of_b = ctx.upload_copy("produce-geojson", _name(ctx, "L1", "pg-of-b"), ctx.token_b)
    deprecated = published_copy(ctx, "produce-geojson", _name(ctx, "L1", "pg-deprecated"))
    steps = [
        _step("deprecate", command(ctx, deprecated, "DEPRECATE")),
        _step("L1a assign draft of B", _assign(ctx, workflow, "a", of_b)),
        _step("L1b assign deprecated", _assign(ctx, workflow, "a", deprecated)),
    ]
    return _case("L1", steps)


def l2(ctx: Context) -> dict:
    """A step of a public workflow gets another component - here another published
    Produce GeoJSON, which would fit."""
    workflow = _imported(ctx, "L2", _pair(ctx, "L2"))
    other = published_copy(ctx, "produce-geojson", _name(ctx, "L2", "pg-other"))
    steps = [
        _step("publish workflow", command(ctx, workflow["id"], "PUBLISH")),
        _step("assign", _assign(ctx, workflow, "a", other)),
    ]
    return _case("L2", steps)


# ---------------------------------------------------------------- publish


def l3(ctx: Context) -> dict:
    """PUBLISH of a builder workflow that has no domain yet (a sync sets none). Counter-check:
    with a domain, the same workflow publishes."""
    _, workflow = synced_workflow(ctx, _name(ctx, "L3", "w"), canvas(ctx, _pair(ctx, "L3"), EDGES), domain=False)
    steps = [
        _step("publish without domain", command(ctx, workflow, "PUBLISH")),
        _step("set domain", command(ctx, workflow, "UPDATE_DOMAIN", domains=["earth_observation"])),
        _step("counter-check: publish with domain", command(ctx, workflow, "PUBLISH")),
    ]
    return _case("L3", steps)


def l4(ctx: Context) -> dict:
    """The canvas of a published workflow is renamed and saved again (sync)."""
    nodes = _pair(ctx, "L4")
    name = _name(ctx, "L4", "w")
    draft_id, workflow = synced_workflow(ctx, name, canvas(ctx, nodes, EDGES))
    steps = [_step("publish", command(ctx, workflow, "PUBLISH"))]
    update_draft(ctx, draft_id, name + "-renamed", canvas(ctx, nodes, EDGES))
    status, body = sync(ctx, draft_id)
    steps.append(_step("rename + sync", {"command": "SYNC", "httpStatus": status, "body": body}))
    return _case("L4", steps)


def l5(ctx: Context) -> dict:
    """PUBLISH while a step is not settled: L5a suggested (bound again, not confirmed), L5b
    unmatched (binding cleared), L5c the suggested step one level down, in a workflow
    nested in a builder workflow that is published together with it."""
    pair = _pair(ctx, "L5")
    suggested = _imported(ctx, "L5a", pair)
    unmatched = _imported(ctx, "L5b", pair)
    nested = _imported(ctx, "L5c", pair)
    steps = [
        _step("L5a bind again -> suggested", _assign(ctx, suggested, "a", pair["a"])),
        _step("L5a publish", command(ctx, suggested["id"], "PUBLISH")),
        _step("L5b clear -> unmatched", _assign(ctx, unmatched, "a", None)),
        _step("L5b publish", command(ctx, unmatched["id"], "PUBLISH")),
        _step("L5c bind again -> suggested", _assign(ctx, nested, "a", pair["a"])),
    ]
    state = canvas(ctx, {"w": nested["id"]}, [])
    state["nodes"][0]["data"]["kind"] = "workflow"
    _, outer = synced_workflow(ctx, _name(ctx, "L5c", "outer"), state)
    steps.append(_step("L5c publish outer with components", command(ctx, outer, "PUBLISH", publishComponents=True)))
    return _case("L5", steps)


def l6(ctx: Context) -> dict:
    """A workflow that runs a draft of another user. B publishes Produce GeoJSON, A builds
    a workflow with it, then B takes it back within the window - allowed, A's workflow is
    only a draft. L6a A publishes that workflow; L6b A publishes a workflow nesting it,
    together with its components."""
    of_b = published_copy(ctx, "produce-geojson", _name(ctx, "L6", "pg-of-b"), ctx.token_b)
    consumer = published_copy(ctx, "consume-geojson", _name(ctx, "L6", "cg"))
    _, workflow = synced_workflow(ctx, _name(ctx, "L6a", "w"), canvas(ctx, {"a": of_b, "b": consumer}, EDGES))
    state = canvas(ctx, {"w": workflow}, [])
    state["nodes"][0]["data"]["kind"] = "workflow"
    _, outer = synced_workflow(ctx, _name(ctx, "L6b", "outer"), state)
    steps = [
        _step("B unpublishes its component", command(ctx, of_b, "UNPUBLISH", ctx.token_b)),
        _step("L6a publish", command(ctx, workflow, "PUBLISH")),
        _step("L6b publish outer with components", command(ctx, outer, "PUBLISH", publishComponents=True)),
    ]
    return _case("L6", steps)


def l7(ctx: Context) -> dict:
    """A workflow runs a version that is deprecated after it was built, then is published."""
    pair = _pair(ctx, "L7")
    _, workflow = synced_workflow(ctx, _name(ctx, "L7", "w"), canvas(ctx, pair, EDGES))
    steps = [
        _step("deprecate component", command(ctx, pair["a"], "DEPRECATE", deprecationNote="fault injection L7")),
        _step("publish workflow", command(ctx, workflow, "PUBLISH")),
    ]
    return _case("L7", steps)


def _new_tool_version(ctx: Context, tool_id: str, stem: str) -> str:
    f = COMPONENTS / f"{stem}.cwl"
    status, body = multipart(ctx, f"/tools/{tool_id}/versions", [("cwlFile", f.name, f.read_bytes())])
    if status != 201:
        raise RuntimeError(f"new version failed: {status} {body}")
    return body["id"]


def l8(ctx: Context) -> dict:
    """A newer version of the lineage is already published. L8a: v1 and v2 drafts, v2 is
    published, then v1. L8b: v1 published, v2 published (v1 is deprecated by it), then v1
    UNDEPRECATE."""
    v1a = ctx.upload_copy("produce-geojson", _name(ctx, "L8a", "tool"))
    v2a = _new_tool_version(ctx, v1a, "produce-geojson")
    v1b = published_copy(ctx, "produce-geojson", _name(ctx, "L8b", "tool"))
    v2b = _new_tool_version(ctx, v1b, "produce-geojson")
    steps = [
        _step("L8a publish v2", command(ctx, v2a, "PUBLISH")),
        _step("L8a publish v1", command(ctx, v1a, "PUBLISH")),
        _step("L8b publish v2", command(ctx, v2b, "PUBLISH")),
    ]
    _, v1b_now = call("GET", f"{ctx.api}/components/{v1b}", token=ctx.token)
    steps.append(_step("L8b v1 status now", {"command": "GET", "httpStatus": 200, "body": v1b_now.get("status")}))
    steps.append(_step("L8b undeprecate v1", command(ctx, v1b, "UNDEPRECATE")))
    return _case("L8", steps)


# ---------------------------------------------------------------- withdraw and delete


def l9(ctx: Context) -> dict:
    """UNPUBLISH after the window. Needs an instance with a short UNPUBLISH_WINDOW_SECONDS and
    --window set to it; otherwise skipped. Counter-check: within the window it works."""
    if ctx.window is None:
        return {"case": "L9", "skipped": "needs --window (instance with a short UNPUBLISH_WINDOW_SECONDS)"}
    late = published_copy(ctx, "produce-geojson", _name(ctx, "L9", "late"))
    early = published_copy(ctx, "produce-geojson", _name(ctx, "L9", "early"))
    steps = [_step("counter-check: unpublish within the window", command(ctx, early, "UNPUBLISH"))]
    time.sleep(ctx.window + 5)
    steps.append(_step(f"unpublish after {ctx.window + 5} s", command(ctx, late, "UNPUBLISH")))
    return _case("L9", steps, windowSeconds=ctx.window)


def l10(ctx: Context) -> dict:
    """UNPUBLISH of a deprecated version (within the window)."""
    component = published_copy(ctx, "produce-geojson", _name(ctx, "L10", "pg"))
    steps = [
        _step("deprecate", command(ctx, component, "DEPRECATE")),
        _step("unpublish", command(ctx, component, "UNPUBLISH")),
    ]
    return _case("L10", steps)


def l11(ctx: Context) -> dict:
    """A public workflow of B runs A's component, then A takes it back - without and with
    unpublishParents, which only ever covers one's own workflows."""
    pair = _pair(ctx, "L11")
    _, of_b = synced_workflow(ctx, _name(ctx, "L11", "w-of-b"), canvas(ctx, pair, EDGES), ctx.token_b)
    steps = [
        _step("B publishes its workflow", command(ctx, of_b, "PUBLISH", ctx.token_b)),
        _step("A unpublishes", command(ctx, pair["a"], "UNPUBLISH")),
        _step("A unpublishes with parents", command(ctx, pair["a"], "UNPUBLISH", unpublishParents=True)),
    ]
    return _case("L11", steps)


def l12(ctx: Context) -> dict:
    """DELETE of a published version."""
    component = published_copy(ctx, "produce-geojson", _name(ctx, "L12", "pg"))
    status, body = call("DELETE", f"{ctx.api}/components/{component}", token=ctx.token)
    return _case("L12", [_step("delete", {"command": "DELETE", "httpStatus": status, "body": body})])


CASES = {
    "L1": l1,
    "L2": l2,
    "L3": l3,
    "L4": l4,
    "L5": l5,
    "L6": l6,
    "L7": l7,
    "L8": l8,
    "L9": l9,
    "L10": l10,
    "L11": l11,
    "L12": l12,
}

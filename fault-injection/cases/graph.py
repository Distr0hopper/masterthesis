"""Group Component graph (RQ4): a workflow that would run itself through nesting. The
backend checks this on three paths - sync from the builder, binding a step, importing a
new version - so G1 tries all three. See CASES.md."""

import json

from lib import cwl
from lib.api import Context, call, canvas, create_draft, edge_case, import_archive, import_workflow, sync, update_draft

FINE = edge_case("produce-geojson", "geojson", "consume-geojson", "geojson")


def _nested(ctx: Context, nodes: dict, edges: list, workflows: set[str]) -> dict:
    """A canvas whose nodes in `workflows` run a workflow - marked as such for the builder."""
    state = canvas(ctx, nodes, edges)
    for node in state["nodes"]:
        if node["id"] in workflows:
            node["data"]["kind"] = "workflow"
    return state


def g1a(ctx: Context) -> dict:
    """Sync: W1 (P0a) is saved as a workflow, W2 runs W1, then W1's canvas gets W2 as a node
    and is saved again - W1 would run W2, which runs W1."""
    result = {"case": "G1a"}
    name_w1, name_w2 = f"fi-g1a-w1-{ctx.run_id}", f"fi-g1a-w2-{ctx.run_id}"
    draft_w1 = create_draft(ctx, name_w1, canvas(ctx, *FINE))
    status, w1 = sync(ctx, draft_w1)
    result["syncW1"] = {"httpStatus": status, "workflowId": w1.get("workflowId")}
    draft_w2 = create_draft(ctx, name_w2, _nested(ctx, {"w": w1["workflowId"]}, [], {"w"}))
    status, w2 = sync(ctx, draft_w2)
    result["syncW2"] = {"httpStatus": status, "workflowId": w2.get("workflowId")}

    nodes, edges = FINE
    update_draft(ctx, draft_w1, name_w1, _nested(ctx, {**nodes, "w": w2["workflowId"]}, edges, {"w"}))
    _, validation = call("GET", f"{ctx.api}/workflow-drafts/{draft_w1}/validation", token=ctx.token)
    export_status, export_body = call("GET", f"{ctx.api}/workflow-drafts/{draft_w1}/export", token=ctx.token, raw=True)
    case_dir = ctx.out / "G1a"
    case_dir.mkdir(parents=True, exist_ok=True)
    if export_status == 200:
        (case_dir / "export.zip").write_bytes(export_body)
    status, body = sync(ctx, draft_w1)
    result.update(
        draftId=draft_w1,
        validation=validation,
        export={"httpStatus": export_status, "body": export_body if export_status != 200 else None},
        sync={"httpStatus": status, "body": body},
    )
    # the export is what W1's canvas holds now: W1 -> W2 -> the stored, older W1
    result["cwltool"] = {**_mutual_recursion(ctx), **cwl.check_exported(case_dir)}
    return result


def _imported_and_container(ctx: Context, case_id: str) -> tuple[dict, str]:
    """An imported workflow Wi (P0a, steps a and b) and a builder workflow W3 that runs Wi."""
    nodes, edges = FINE
    status, wi = import_workflow(
        ctx, f"fi-{case_id.lower()}-wi-{ctx.run_id}", nodes, edges, {"a": nodes["a"], "b": nodes["b"]}
    )
    if status != 201:
        raise RuntimeError(f"import of Wi failed: {status} {wi}")
    draft_w3 = create_draft(ctx, f"fi-{case_id.lower()}-w3-{ctx.run_id}", _nested(ctx, {"w": wi["id"]}, [], {"w"}))
    status, w3 = sync(ctx, draft_w3)
    if status != 201:
        raise RuntimeError(f"sync of W3 failed: {status} {w3}")
    return wi, w3["workflowId"]


def g1b(ctx: Context) -> dict:
    """Assign: step a of the imported Wi is bound to W3, which runs Wi."""
    wi, w3 = _imported_and_container(ctx, "G1b")
    step = next(s for s in wi["steps"] if s["stepId"] == "a")
    status, body = call("PATCH", f"{ctx.api}/workflows/steps/{step['id']}", {"componentId": w3}, ctx.token)
    return {"case": "G1b", "setup": {"wi": wi["id"], "w3": w3}, "assign": {"G1b": {"httpStatus": status, "body": body}}}


def g1c(ctx: Context) -> dict:
    """Import: a new version of Wi whose step a reuses W3, which runs Wi."""
    wi, w3 = _imported_and_container(ctx, "G1c")
    nodes, edges = FINE
    files = {"workflow.cwl": json.dumps(cwl.reference_workflow(nodes, edges), indent=2)}
    for stem in set(nodes.values()):
        files[f"{stem}.cwl"] = (cwl.COMPONENTS / f"{stem}.cwl").read_text()
    result = import_archive(ctx, files, {"a": w3, "b": nodes["b"]}, new_version_of=wi["id"])
    return {"case": "G1c", "setup": {"wi": wi["id"], "w3": w3}, "import": result}


def _mutual_recursion(ctx: Context) -> dict:
    """Plain CWL: w1.cwl runs w2.cwl, which runs w1.cwl."""
    def workflow(other: str) -> str:
        return json.dumps(
            {
                "cwlVersion": "v1.2",
                "class": "Workflow",
                "requirements": {"SubworkflowFeatureRequirement": {}},
                "inputs": {},
                "outputs": {},
                "steps": {"inner": {"run": other, "in": {}, "out": []}},
            },
            indent=2,
        )

    case_dir = ctx.out / "G1a"
    return cwl.check_files(case_dir, {"w1.cwl": workflow("w2.cwl"), "w2.cwl": workflow("w1.cwl")}, main="w1.cwl")


CASES = {"G1a": g1a, "G1b": g1b, "G1c": g1c}

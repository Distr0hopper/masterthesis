"""Group Ingestion (RQ4): broken files uploaded or imported. The path "package" (MoveApps
from GitHub) is covered by the RQ1 evaluation and not injected here. See CASES.md."""

import json

from lib import cwl
from lib.api import Context, edge_case, import_archive, reference_archive, upload


#: a workflow that is valid CWL on its own: its one step runs a tool written inline, so a
#: single-file upload has nothing missing and only the class can be what is refused
SELF_CONTAINED_WORKFLOW = {
    "cwlVersion": "v1.2",
    "class": "Workflow",
    "inputs": {},
    "outputs": {},
    "steps": {
        "a": {
            "run": {"class": "CommandLineTool", "baseCommand": ["echo", "placeholder"], "inputs": {}, "outputs": {}},
            "in": {},
            "out": [],
        }
    },
}


def i1a(ctx: Context) -> dict:
    """A workflow uploaded as a tool (POST /tools) - valid CWL on its own (see
    SELF_CONTAINED_WORKFLOW), so the class is the only thing wrong with it."""
    workflow = json.dumps(SELF_CONTAINED_WORKFLOW, indent=2)
    status, body = upload(ctx.api, ctx.token, f"fi-i1a-{ctx.run_id}", workflow, "workflow.cwl")
    return {
        "case": "I1a",
        "upload": {"httpStatus": status, "body": body},
        "cwltool": cwl.check_files(ctx.out / "I1a", {"workflow.cwl": workflow}),
    }


def i1b(ctx: Context) -> dict:
    """A tool imported as a workflow (POST /workflows), bare .cwl."""
    files = {"workflow.cwl": (cwl.COMPONENTS / "produce-geotiff.cwl").read_text()}
    result = import_archive(ctx, files, {}, name=f"fi-i1b-{ctx.run_id}", parse_first=True)
    return {"case": "I1b", "import": result}


def i2(ctx: Context) -> dict:
    """Not valid CWL: a workflow in which a File[] output feeds a File input (P1 written by hand)."""
    nodes, edges = edge_case("produce-geotiff-list", "geotiffs", "consume-raster", "raster")
    files = reference_archive(nodes, edges)
    result = import_archive(ctx, files, {"a": nodes["a"], "b": nodes["b"]}, name=f"fi-i2-{ctx.run_id}", parse_first=True)
    return {"case": "I2", "import": result, "cwltool": cwl.check_files(ctx.out / "I2", files)}


def i3(ctx: Context) -> dict:
    """An archive whose workflow runs consume-raster.cwl, which is not in it."""
    nodes, edges = edge_case("produce-geotiff", "geotiff", "consume-raster", "raster")
    files = reference_archive(nodes, edges)
    del files["consume-raster.cwl"]
    result = import_archive(ctx, files, {"a": nodes["a"], "b": nodes["b"]}, name=f"fi-i3-{ctx.run_id}", parse_first=True)
    return {"case": "I3", "import": result, "cwltool": cwl.check_files(ctx.out / "I3", files)}


CASES = {"I1a": i1a, "I1b": i1b, "I2": i2, "I3": i3}

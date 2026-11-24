"""Cases outside the catalog (X1-X10): candidates from the CWL specification and cwltool,
from the thesis' own history, and from what the generator writes - so the injection does
not only test the system against its own specification. Each ends one of three ways: the
system catches it (catalog to extend), it lets it through and cwltool --validate refuses
(a gap), or only the run fails (the limit of checking while composing). See CASES.md."""

from lib import cwl
from lib.api import Context, canvas, edge_case, run_canvas_case, synced_workflow, upload
from lib.cwl import COMPONENTS


def _exported_main(ctx: Context, case_id: str) -> str:
    """The exported main workflow of a case, as text - empty if there was no export."""
    main = cwl._main_workflow(ctx.out / case_id / "exported") if (ctx.out / case_id / "exported").exists() else None
    return main.read_text() if main else ""


def _lines_with(text: str, *needles: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines() if any(n in line for n in needles)]


def x1(ctx: Context) -> dict:
    """A string output into an int input - ports that are not data ports."""
    return run_canvas_case(ctx, "X1", *edge_case("produce-string", "text", "consume-int", "count"))


def x2(ctx: Context) -> dict:
    """An optional output (File?) into a required input (File)."""
    return run_canvas_case(ctx, "X2", *edge_case("produce-optional-geotiff", "geotiff", "consume-raster", "raster"))


def x3(ctx: Context) -> dict:
    """The same component twice on one canvas, each feeding its own Consume Raster - do the
    generated step ids collide?"""
    nodes = {"a1": "produce-geotiff", "b1": "consume-raster", "a2": "produce-geotiff", "b2": "consume-raster"}
    edges = [("a1", "geotiff", "b1", "raster"), ("a2", "geotiff", "b2", "raster")]
    result = run_canvas_case(ctx, "X3", nodes, edges)
    result["exportedSteps"] = _lines_with(_exported_main(ctx, "X3"), "run:")
    return result


def x4(ctx: Context) -> dict:
    """An output named loc.err - a name with a dot, as MoveApps settings have them."""
    result = run_canvas_case(ctx, "X4", *edge_case("produce-dotted", "loc.err", "consume-raster", "raster"))
    result["exportedLines"] = _lines_with(_exported_main(ctx, "X4"), "loc.err", "loc_err")
    return result


def x5(ctx: Context) -> dict:
    """A required int setting without a default that nothing feeds."""
    return run_canvas_case(ctx, "X5", *edge_case("produce-geotiff", "geotiff", "consume-raster-threshold", "raster"))


def x6(ctx: Context) -> dict:
    """A nested workflow: does the export declare SubworkflowFeatureRequirement?"""
    nodes, edges = edge_case("produce-geojson", "geojson", "consume-geojson", "geojson")
    _, inner = synced_workflow(ctx, f"fi-x6-inner-{ctx.run_id}", canvas(ctx, nodes, edges), domain=False)
    result = run_canvas_case(ctx, "X6", {"w": inner}, [])
    result["cwltool"] = cwl.check_exported(ctx.out / "X6")
    result["exportedRequirements"] = _lines_with(_exported_main(ctx, "X6"), "Requirement")
    return result


def x7(ctx: Context) -> dict:
    """A component in CWL v1.0 wired to one in v1.2."""
    result = run_canvas_case(ctx, "X7", *edge_case("produce-geotiff-v10", "geotiff", "consume-raster", "raster"))
    result["exportedVersions"] = sorted({line.strip() for f in (ctx.out / "X7").rglob("exported/*.cwl") for line in f.read_text().splitlines() if line.startswith("cwlVersion")})
    return result


def x8(ctx: Context) -> dict:
    """An output of type stdout that becomes an output of the workflow."""
    result = run_canvas_case(ctx, "X8", *edge_case("produce-geojson", "geojson", "consume-geojson", "geojson"))
    result["exportedOutputTypes"] = _lines_with(_exported_main(ctx, "X8"), "type:")
    return result


def x9(ctx: Context) -> dict:
    """An input with secondaryFiles (.aux.xml). X9a unconnected - does the workflow input
    carry the side file? X9b fed by Produce GeoTIFF, which writes none."""
    a = run_canvas_case(ctx, "X9a", {"b": "consume-geotiff-aux"}, [])
    a["exportedLines"] = _lines_with(_exported_main(ctx, "X9a"), "secondaryFiles", ".aux.xml")
    b = run_canvas_case(ctx, "X9b", *edge_case("produce-geotiff", "geotiff", "consume-geotiff-aux", "geotiff"))
    return {"case": "X9", "X9a": a, "X9b": b}


def x10(ctx: Context) -> dict:
    """Not planned, found while building X1: a tool with a JavaScript expression in
    outputEval. Valid CWL, but cwltool needs Node.js to validate it."""
    f = COMPONENTS / "produce-string-js.cwl"
    status, body = upload(ctx.api, ctx.token, f"fi-x10-{ctx.run_id}", f.read_text(), f.name)
    return {
        "case": "X10",
        "upload": {"httpStatus": status, "body": body},
        "cwltool": cwl.check_files(ctx.out / "X10", {f.name: f.read_text()}, main=f.name),
    }


CASES = {"X1": x1, "X2": x2, "X3": x3, "X4": x4, "X5": x5, "X6": x6, "X7": x7, "X8": x8, "X9": x9, "X10": x10}

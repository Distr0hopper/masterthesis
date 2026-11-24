"""Group Canvas (RQ4): the canvas JSON written straight through the API, past the builder,
so the backend's own checks have to catch it at sync and export. See CASES.md."""

from lib.api import Context, call, edge_case, run_canvas_case

#: a canvas that is fine on its own (P0a) - the cases that are only about the name use it
FINE = edge_case("produce-geojson", "geojson", "consume-geojson", "geojson")


def c1(ctx: Context) -> dict:
    """No node at all."""
    return run_canvas_case(ctx, "C1", {}, [])


def c2(ctx: Context) -> dict:
    """Two Pass GeoTIFF, each feeding the other."""
    nodes = {"a": "pass-geotiff", "b": "pass-geotiff"}
    edges = [("a", "passed", "b", "geotiff"), ("b", "passed", "a", "geotiff")]
    return run_canvas_case(ctx, "C2", nodes, edges)


def c3a(ctx: Context) -> dict:
    """A node that names no component, next to a real one it feeds."""
    return run_canvas_case(ctx, "C3a", {"a": None, "b": "consume-raster"}, [("a", "geotiff", "b", "raster")])


def c3b(ctx: Context) -> dict:
    """A node on a draft component of account A that is deleted after the canvas was saved."""
    component_id = ctx.upload_copy("produce-geotiff", f"fi-c3b-{ctx.run_id}")

    def delete() -> dict:
        status, body = call("DELETE", f"{ctx.api}/components/{component_id}", token=ctx.token)
        return {"deletedComponentId": component_id, "httpStatus": status, "body": body}

    nodes = {"a": component_id, "b": "consume-raster"}
    return run_canvas_case(ctx, "C3b", nodes, [("a", "geotiff", "b", "raster")], after_create=delete)


def c3c(ctx: Context) -> dict:
    """A node on a draft component of account B, which account A may not see."""
    component_id = ctx.upload_copy("produce-geotiff", f"fi-c3c-{ctx.run_id}", token=ctx.token_b)
    result = run_canvas_case(ctx, "C3c", {"a": component_id, "b": "consume-raster"}, [("a", "geotiff", "b", "raster")])
    result["setup"] = {"componentOfB": component_id}
    return result


def c4(ctx: Context) -> dict:
    """An edge into an input the component does not have."""
    return run_canvas_case(ctx, "C4", *edge_case("produce-geotiff", "geotiff", "consume-raster", "no-such-port"))


def c5(ctx: Context) -> dict:
    """Two edges into the one input of Consume Raster."""
    nodes = {"a": "produce-geotiff", "c": "produce-cog", "b": "consume-raster"}
    edges = [("a", "geotiff", "b", "raster"), ("c", "cog", "b", "raster")]
    return run_canvas_case(ctx, "C5", nodes, edges)


def c6a(ctx: Context) -> dict:
    """The builder's placeholder name."""
    return run_canvas_case(ctx, "C6a", *FINE, name="untitled-workflow")


def c6b(ctx: Context) -> dict:
    """A name of blanks only - passes the length check of the request, is empty once stripped."""
    return run_canvas_case(ctx, "C6b", *FINE, name="   ")


def c6c(ctx: Context) -> dict:
    """An empty name: refused when the draft is saved, before any check of the canvas."""
    body = {"name": "", "canvasState": '{"nodes": [], "edges": []}', "nodeCount": 0}
    status, response = call("POST", f"{ctx.api}/workflow-drafts", body, ctx.token)
    return {"case": "C6c", "save": {"httpStatus": status, "body": response}}


def c7(ctx: Context) -> dict:
    """A single Consume Raster - its input is fed by nothing."""
    return run_canvas_case(ctx, "C7", {"a": "consume-raster"}, [])


def c8(ctx: Context) -> dict:
    """P0a plus a Produce Vector that is connected to nothing."""
    nodes, edges = FINE
    return run_canvas_case(ctx, "C8", {**nodes, "c": "produce-vector"}, edges)


CASES = {
    "C1": c1,
    "C2": c2,
    "C3a": c3a,
    "C3b": c3b,
    "C3c": c3c,
    "C4": c4,
    "C5": c5,
    "C6a": c6a,
    "C6b": c6b,
    "C6c": c6c,
    "C7": c7,
    "C8": c8,
}

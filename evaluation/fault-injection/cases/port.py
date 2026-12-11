"""Group Port (RQ3, RQ4): one edge between two test components per case, plus binding a
step to a component that does not fit (P7). See CASES.md."""

import subprocess
import time

from lib.api import Context, call, edge_case, import_workflow, run_canvas_case
from lib.cwl import HERE

EDGES = {
    "P1": edge_case("produce-geotiff-list", "geotiffs", "consume-raster", "raster"),
    "P2": edge_case("produce-geotiff", "geotiff", "consume-shapefile", "shapefile"),
    "P3": edge_case("produce-vector", "vector", "consume-geopackage", "geopackage"),
    "P4": edge_case("produce-geojson", "geojson", "consume-any", "data"),
    "P4b": edge_case("produce-any", "data", "consume-raster", "raster"),
    "P5": edge_case("produce-geojson", "geojson", "consume-bam", "alignments"),
    "P0a": edge_case("produce-geojson", "geojson", "consume-geojson", "geojson"),
    "P0b": edge_case("produce-cog", "cog", "consume-raster", "raster"),
}


#: P6 needs a format pair no other case asks: the backend keeps every answer of the format
#: service per process, without expiry (compatibility_service._cache), so a pair asked
#: before is answered from there and the stopped service is never asked. GeoTIFF and
#: GeoPackage are siblings under Raster - incompatible while the service is up.
P6_EDGE = edge_case("produce-geotiff", "geotiff", "consume-geopackage", "geopackage")


def p6(ctx: Context) -> dict:
    """A format question while the format service is stopped. Afterwards waits out the 30 s
    cooldown of the outage marker, so the next case sees the service again."""
    compose = ["docker", "compose", "--project-directory", str(HERE.parent.parent)]
    subprocess.run([*compose, "stop", "format-service"], check=True, capture_output=True)
    try:
        return run_canvas_case(ctx, "P6", *P6_EDGE)
    finally:
        subprocess.run([*compose, "start", "format-service"], check=True, capture_output=True)
        time.sleep(35)


def p7(ctx: Context) -> dict:
    """Import Produce GeoTIFF -> Consume Raster, then bind the producer's step to another
    component. The repository compares the replacement with the ports the step ran so far:
    P7 has the same output name but format eo:Shapefile, P7b an output of another name
    (Produce Vector), P7c is the original component bound again (counter-check)."""
    nodes, edges = edge_case("produce-geotiff", "geotiff", "consume-raster", "raster")
    status, workflow = import_workflow(
        ctx, f"fi-p7-{ctx.run_id}", nodes, edges, {"a": "produce-geotiff", "b": "consume-raster"}
    )
    result = {"case": "P7", "import": {"httpStatus": status}}
    if status != 201:
        result["import"]["body"] = workflow
        return result
    step = next(s for s in workflow["steps"] if s["stepId"] == "a")
    result["assign"] = {}
    for label, stem in (("P7", "produce-shapefile-as-geotiff"), ("P7b", "produce-vector"), ("P7c", "produce-geotiff")):
        status, body = call("PATCH", f"{ctx.api}/workflows/steps/{step['id']}", {"componentId": ctx.id_of(stem)}, ctx.token)
        result["assign"][label] = {
            "replacement": stem,
            "httpStatus": status,
            "body": body if status != 200 else body.get("matchStatus"),
        }
    return result


CASES = {
    **{case_id: (lambda ctx, c=case_id: run_canvas_case(ctx, c, *EDGES[c])) for case_id in EDGES},
    "P7": p7,
}
#: only with --outage: they stop a local service for a while
OUTAGE_CASES = {"P6": p6}

"""/workflow-drafts over HTTP: a builder canvas is its owner's alone - for anyone else
every route answers as if it did not exist. And a canvas only ever runs what its owner
may read, whatever ids its client-written JSON names."""

import io
import json
import uuid
import zipfile

import httpx
import pytest
import yaml

from app.domain.models.component import ComponentStatus
from app.domain.models.parameter import ParameterDirection
from app.domain.models.workflow_draft import WorkflowDraft
from tests.api.test_workflow_archives import unresolved_runs
from tests.conftest import SessionFactory
from tests.db_factories import EO, EO_FORMAT, bearer, port, save, tool, user, workflow

pytestmark = pytest.mark.anyio

CANVAS = '{"nodes": [], "edges": []}'


async def test_the_owner_opens_updates_and_deletes_their_canvas(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    draft = WorkflowDraft(name="canvas", canvas_state=CANVAS, created_by_id=owner.id)
    await save(sessions, owner, draft)
    path = f"/workflow-drafts/{draft.id}"
    body = {"name": "renamed", "canvasState": CANVAS, "nodeCount": 0}

    assert (await client.get(path, headers=bearer(owner))).status_code == 200
    updated = await client.put(path, json=body, headers=bearer(owner))
    assert updated.status_code == 200
    assert updated.json()["name"] == "renamed"
    assert (await client.delete(path, headers=bearer(owner))).status_code == 204
    assert (await client.get(path, headers=bearer(owner))).status_code == 404


async def test_an_opened_canvas_carries_the_current_ports_of_its_components(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner, stranger = user(), user()
    source, sink = pipeline_tools(owner)
    # someone else's draft on a client-written canvas resolves to nothing - its ports stay private
    foreign = tool("foreign-draft", stranger, ComponentStatus.DRAFT, ports=(port("in", ParameterDirection.INPUT),))
    draft = WorkflowDraft(name="canvas", canvas_state=canvas(source, sink, foreign), created_by_id=owner.id)
    await save(sessions, owner, stranger, source, sink, foreign, draft)

    opened = (await client.get(f"/workflow-drafts/{draft.id}", headers=bearer(owner))).json()

    ports = {cid: sorted(p["name"] for p in parameters) for cid, parameters in opened["componentParameters"].items()}
    assert ports == {str(source.id): ["out"], str(sink.id): ["cleaned", "in"]}
    assert opened["missingComponentIds"] == [str(foreign.id)]


async def test_someone_elses_canvas_is_404_on_every_route(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner, stranger = user(), user()
    draft = WorkflowDraft(name="canvas", canvas_state=CANVAS, created_by_id=owner.id)
    await save(sessions, owner, stranger, draft)
    path = f"/workflow-drafts/{draft.id}"
    body = {"name": "taken", "canvasState": CANVAS, "nodeCount": 0}

    for method, route, json in (
        ("GET", path, None),
        ("PUT", path, body),
        ("DELETE", path, None),
        ("GET", f"{path}/validation", None),
        ("GET", f"{path}/export", None),
        ("GET", f"{path}/export/inputs", None),
        ("POST", f"{path}/sync", None),
    ):
        response = await client.request(method, route, json=json, headers=bearer(stranger))
        # the same answer as for an id nobody has - nothing tells the two apart
        unknown = await client.request(
            method, route.replace(str(draft.id), str(uuid.uuid4())), json=json, headers=bearer(stranger)
        )
        assert response.status_code == unknown.status_code == 404, f"{method} {route}"
        assert (await client.request(method, route, json=json)).status_code == 401, f"{method} {route}"

    # untouched
    response = await client.get(path, headers=bearer(owner))
    assert response.json()["name"] == "canvas"


async def test_the_list_holds_only_the_callers_canvases(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner, stranger = user(), user()
    await save(
        sessions,
        owner,
        stranger,
        WorkflowDraft(name="mine", canvas_state=CANVAS, created_by_id=owner.id),
        WorkflowDraft(name="theirs", canvas_state=CANVAS, created_by_id=stranger.id),
    )

    response = await client.get("/workflow-drafts", headers=bearer(owner))
    assert [d["name"] for d in response.json()] == ["mine"]


def canvas(*components: object, wired: bool = True) -> str:
    """One node per component, left to right; with `wired`, each `out` feeds the next `in`."""
    nodes = [
        {"id": f"n{i}", "position": {"x": i * 200, "y": 0}, "data": {"componentId": str(c.id)}}  # type: ignore[attr-defined]
        for i, c in enumerate(components)
    ]
    edges = [
        {"id": f"e{i}", "source": f"n{i}", "target": f"n{i + 1}", "sourceHandle": "out", "targetHandle": "in"}
        for i in range(len(components) - 1)
        if wired
    ]
    return json.dumps({"nodes": nodes, "edges": edges})


def pipeline_tools(owner: object) -> tuple[object, object]:
    source = tool("read-tracks", owner, ports=(port("out", ParameterDirection.OUTPUT),))
    sink = tool(
        "clean-tracks", owner, ports=(port("in", ParameterDirection.INPUT), port("cleaned", ParameterDirection.OUTPUT))
    )
    return source, sink


async def test_a_canvas_exports_as_a_runnable_archive(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    draft = WorkflowDraft(name="Track pipeline", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    assert {"read-tracks.cwl", "clean-tracks.cwl"} <= names
    [main] = [n for n in names if yaml.safe_load(archive.read(n)).get("class") == "Workflow"]
    pipeline = yaml.safe_load(archive.read(main))
    steps = list(pipeline["steps"].values())
    assert [s["run"] for s in steps] == ["read-tracks.cwl", "clean-tracks.cwl"]
    # the edge became the wiring: the second step reads the first one's output
    assert any(str(v).endswith("/out") for v in steps[1]["in"].values())

    inputs = await client.get(f"/workflow-drafts/{draft.id}/export/inputs", headers=bearer(owner))
    assert inputs.status_code == 200
    assert inputs.headers["content-type"].startswith("application/yaml")


async def test_a_canvas_running_a_workflow_exports_its_whole_tree(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source, leaf = pipeline_tools(owner)
    # an uploaded workflow keeps its archive's layout: it runs its tool from a subfolder
    inner = workflow("inner", owner, leaf)
    inner.workflow.steps[0].run_reference = "cwl/clean-tracks.cwl"  # type: ignore[union-attr]
    inner.parameters = [port("in", ParameterDirection.INPUT), port("out", ParameterDirection.OUTPUT)]
    draft = WorkflowDraft(name="Outer", canvas_state=canvas(source, inner), created_by_id=owner.id)
    await save(sessions, owner, source, leaf, inner, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))

    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    # the nested workflow in a folder of its own, keeping its archive's layout below it
    assert sorted(archive.namelist()) == [
        "inner/cwl/clean-tracks.cwl",
        "inner/inner.cwl",
        "outer-inputs.yaml",
        "outer.cwl",
        "read-tracks.cwl",
    ]
    pipeline = yaml.safe_load(archive.read("outer.cwl"))
    assert {"class": "SubworkflowFeatureRequirement"} in pipeline["requirements"]
    assert [s["run"] for s in pipeline["steps"].values()] == ["read-tracks.cwl", "inner/inner.cwl"]
    assert unresolved_runs(response.content) == []

    synced = await client.post(f"/workflow-drafts/{draft.id}/sync", headers=bearer(owner))
    assert synced.status_code == 201, synced.text
    saved = (await client.get(f"/components/{synced.json()['workflowId']}", headers=bearer(owner))).json()
    assert [(s["component"]["name"], s["component"]["kind"]) for s in saved["steps"]] == [
        ("read-tracks", "tool"),
        ("inner", "workflow"),
    ]


async def test_two_versions_of_one_tool_on_a_canvas_export_sync_and_download(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()

    def ports() -> tuple:
        return port("in", ParameterDirection.INPUT), port("out", ParameterDirection.OUTPUT)

    v1 = tool("clean-tracks", owner, ports=ports())
    v2 = tool("clean-tracks", owner, version=2, ports=ports())
    # a version of its own - one lineage name, two different documents
    v2.cwl_content = v1.cwl_content.replace("[echo]", "[cat]")
    draft = WorkflowDraft(name="Clean twice", canvas_state=canvas(v1, v2), created_by_id=owner.id)
    await save(sessions, owner, v1, v2, draft)

    exported = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))
    assert exported.status_code == 200, exported.text
    archive = zipfile.ZipFile(io.BytesIO(exported.content))
    assert {"clean-tracks-v1.cwl", "clean-tracks-v2.cwl"} <= set(archive.namelist())
    pipeline = yaml.safe_load(archive.read("clean-twice.cwl"))
    assert [s["run"] for s in pipeline["steps"].values()] == ["clean-tracks-v1.cwl", "clean-tracks-v2.cwl"]
    assert unresolved_runs(exported.content) == []

    # stored the same way, so the workflow downloads later too
    synced = await client.post(f"/workflow-drafts/{draft.id}/sync", headers=bearer(owner))
    assert synced.status_code == 201, synced.text
    downloaded = await client.get(f"/components/{synced.json()['workflowId']}/download", headers=bearer(owner))
    assert downloaded.status_code == 200, downloaded.text
    stored = zipfile.ZipFile(io.BytesIO(downloaded.content))
    assert stored.read("clean-tracks-v2.cwl").decode() == v2.cwl_content
    assert unresolved_runs(downloaded.content) == []


async def test_a_synced_workflow_carries_the_formats_of_the_ports_it_exposes(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source = tool(
        "read-tracks",
        owner,
        ports=(port("raw", ParameterDirection.INPUT, "GeoJSON"), port("out", ParameterDirection.OUTPUT, "GeoJSON")),
    )
    sink = tool(
        "clean-tracks",
        owner,
        ports=(
            port("in", ParameterDirection.INPUT, "GeoJSON"),
            port("cleaned", ParameterDirection.OUTPUT, "GeoPackage"),
        ),
    )
    draft = WorkflowDraft(name="Track pipeline", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    exported = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))
    pipeline = yaml.safe_load(zipfile.ZipFile(io.BytesIO(exported.content)).read("track-pipeline.cwl"))
    assert pipeline["$schemas"] == [EO]
    assert pipeline["inputs"]["step_read_tracks__raw"]["format"] == EO_FORMAT + "GeoJSON"
    assert pipeline["outputs"]["step_clean_tracks__cleaned"]["format"] == EO_FORMAT + "GeoPackage"

    # stored, its ports have them - so a workflow nesting it checks against them like against a tool
    synced = await client.post(f"/workflow-drafts/{draft.id}/sync", headers=bearer(owner))
    saved = (await client.get(f"/components/{synced.json()['workflowId']}", headers=bearer(owner))).json()
    assert {(p["name"], p["format"], p["ontologyUrl"]) for p in saved["parameters"]} == {
        ("step_read_tracks__raw", EO_FORMAT + "GeoJSON", EO),
        ("step_clean_tracks__cleaned", EO_FORMAT + "GeoPackage", EO),
    }


@pytest.mark.parametrize(
    "canvas_state",
    ['{"nodes": [], "edges": []}', "not json", '{"nodes": [{"data": {}}]}', '{"nodes": [{"id": "n0", "data": {}}]}'],
    ids=["empty", "unreadable", "node without id", "node without component"],
)
async def test_an_unexportable_canvas_is_400(
    client: httpx.AsyncClient, sessions: SessionFactory, canvas_state: str
) -> None:
    owner = user()
    draft = WorkflowDraft(name="broken", canvas_state=canvas_state, created_by_id=owner.id)
    await save(sessions, owner, draft)

    for route in ("export", "export/inputs", "sync"):
        method = "POST" if route == "sync" else "GET"
        response = await client.request(method, f"/workflow-drafts/{draft.id}/{route}", headers=bearer(owner))
        assert response.status_code == 400, route


async def test_a_cycle_on_the_canvas_is_400(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner = user()
    a = tool("a", owner, ports=(port("in", ParameterDirection.INPUT), port("out", ParameterDirection.OUTPUT)))
    b = tool("b", owner, ports=(port("in", ParameterDirection.INPUT), port("out", ParameterDirection.OUTPUT)))
    state = json.loads(canvas(a, b))
    state["edges"].append({"id": "back", "source": "n1", "target": "n0", "sourceHandle": "out", "targetHandle": "in"})
    draft = WorkflowDraft(name="loop", canvas_state=json.dumps(state), created_by_id=owner.id)
    await save(sessions, owner, a, b, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))
    assert response.status_code == 400
    assert "cycle" in response.json()["detail"]


async def test_an_input_fed_twice_through_the_api_is_400(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    # the builder refuses the second edge into "in"; written straight through the API, export
    # would wire up only one of the two and drop the other without a word
    state = json.loads(canvas(source, source, sink, wired=False))
    state["edges"] = [
        {"id": f"e{i}", "source": f"n{i}", "target": "n2", "sourceHandle": "out", "targetHandle": "in"} for i in (0, 1)
    ]
    draft = WorkflowDraft(name="Fed twice", canvas_state=json.dumps(state), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    for route in ("export", "export/inputs", "sync"):
        method = "POST" if route == "sync" else "GET"
        response = await client.request(method, f"/workflow-drafts/{draft.id}/{route}", headers=bearer(owner))
        assert response.status_code == 400, route
        assert 'input "in" is fed by 2 connections' in response.json()["detail"], route


async def test_syncing_saves_one_draft_workflow_and_resyncs_it_in_place(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    draft = WorkflowDraft(name="Track pipeline", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)
    path = f"/workflow-drafts/{draft.id}/sync"

    first = await client.post(path, headers=bearer(owner))
    assert first.status_code == 201
    assert (first.json()["status"], first.json()["version"], first.json()["stepCount"]) == ("draft", 1, 2)

    again = await client.post(path, headers=bearer(owner))
    assert (again.json()["workflowId"], again.json()["version"]) == (first.json()["workflowId"], 1)

    # its steps run exactly the components on the canvas
    workflow = (await client.get(f"/components/{first.json()['workflowId']}", headers=bearer(owner))).json()
    assert [s["component"]["id"] for s in workflow["steps"]] == [str(source.id), str(sink.id)]
    mine = (await client.get("/components/mine", params={"kind": "workflow"}, headers=bearer(owner))).json()
    assert [w["name"] for w in mine["unpublished"]["content"]] == ["Track pipeline"]


async def test_a_published_workflow_keeps_its_name_when_the_canvas_is_renamed(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    draft = WorkflowDraft(name="Track pipeline", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)
    path = f"/workflow-drafts/{draft.id}"

    synced = (await client.post(f"{path}/sync", headers=bearer(owner))).json()
    assert (await client.get(path, headers=bearer(owner))).json()["linkedWorkflow"]["nameLocked"] is False
    workflow_id = synced["workflowId"]
    await client.post(
        f"/components/{workflow_id}/commands",
        json={"command": "UPDATE_DOMAIN", "domains": ["animal_behavior"]},
        headers=bearer(owner),
    )
    published = await client.post(
        f"/components/{workflow_id}/commands", json={"command": "PUBLISH"}, headers=bearer(owner)
    )
    assert published.status_code == 200, published.text
    assert (await client.get(path, headers=bearer(owner))).json()["linkedWorkflow"]["nameLocked"] is True

    body = {"name": "Renamed pipeline", "canvasState": draft.canvas_state, "nodeCount": 2}
    assert (await client.put(path, json=body, headers=bearer(owner))).status_code == 200
    refused = await client.post(f"{path}/sync", headers=bearer(owner))

    assert refused.status_code == 409, refused.text
    assert (await client.get(f"/components/{workflow_id}", headers=bearer(owner))).json()["name"] == "Track pipeline"


async def test_someone_elses_draft_on_a_canvas_counts_as_missing(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner, prober = user(), user()
    secret = tool("secret", owner, ComponentStatus.DRAFT)
    public = tool("public", owner)
    # a canvas is client-written JSON - nothing stops it from naming any id
    draft = WorkflowDraft(name="probe", canvas_state=canvas(public, secret, wired=False), created_by_id=prober.id)
    await save(sessions, owner, prober, secret, public, draft)

    detail = await client.get(f"/workflow-drafts/{draft.id}", headers=bearer(prober))
    assert detail.json()["missingComponentIds"] == [str(secret.id)]
    for method, route in (("GET", "export"), ("GET", "export/inputs"), ("POST", "sync")):
        response = await client.request(method, f"/workflow-drafts/{draft.id}/{route}", headers=bearer(prober))
        assert response.status_code == 400, route
        assert "secret" not in response.text

    # the owner's own canvas runs it fine
    own = WorkflowDraft(name="own", canvas_state=canvas(secret), created_by_id=owner.id)
    await save(sessions, own)
    assert (await client.get(f"/workflow-drafts/{own.id}/export", headers=bearer(owner))).status_code == 200


def validation_of(response: httpx.Response) -> list[tuple[str, bool]]:
    return [(p["type"], p["blocking"]) for p in response.json()["problems"]]


async def test_validation_reports_an_island_as_a_warning(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    island = tool("island", owner)
    draft = WorkflowDraft(
        name="untitled-workflow", canvas_state=canvas(sink, source, island, wired=False), created_by_id=owner.id
    )
    await save(sessions, owner, source, sink, island, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/validation", headers=bearer(owner))

    assert response.status_code == 200
    # valid CWL - every node just runs on its own - so it may be exported once confirmed
    assert response.json()["exportable"] is True
    assert validation_of(response) == [
        ("default-name", False),
        ("disconnected-node", False),
        ("disconnected-node", False),
        ("disconnected-node", False),
        ("unconnected-input", False),
    ]
    assert response.json()["problems"][1]["nodeId"] == "n0"
    assert '"clean-tracks" is not connected' in response.json()["problems"][1]["message"]


async def test_a_canvas_with_only_warnings_exports(client: httpx.AsyncClient, sessions: SessionFactory) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    draft = WorkflowDraft(name="untitled-workflow", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    validation = await client.get(f"/workflow-drafts/{draft.id}/validation", headers=bearer(owner))
    # neither port declares a format - allowed, but flagged
    assert validation_of(validation) == [("default-name", False), ("unverified-connection", False)]
    assert validation.json()["exportable"] is True
    assert (await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))).status_code == 200


async def test_the_placeholder_name_blocks_a_sync_but_not_an_export(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    draft = WorkflowDraft(name="untitled-workflow", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    validation = (await client.get(f"/workflow-drafts/{draft.id}/validation", headers=bearer(owner))).json()
    [name] = [p for p in validation["problems"] if p["type"] == "default-name"]
    assert (name["blocking"], name["blocksSync"]) == (False, True)

    # an archive's name matters to nobody
    assert (await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))).status_code == 200
    # but a workflow's name becomes its lineage's, fixed once a version is public
    synced = await client.post(f"/workflow-drafts/{draft.id}/sync", headers=bearer(owner))
    assert synced.status_code == 400
    assert "untitled-workflow" in synced.json()["detail"]
    assert (await client.get("/components/mine", headers=bearer(owner))).json()["unpublished"]["content"] == []


async def test_an_incompatible_connection_blocks_export_and_sync(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source = tool("read-tracks", owner, ports=(port("out", ParameterDirection.OUTPUT),))
    # File cannot feed File[] - a canvas written straight through the API, the builder never draws it
    sink = tool("merge-tracks", owner, ports=(port("in", ParameterDirection.INPUT, cwl_type="File[]"),))
    draft = WorkflowDraft(name="Merge", canvas_state=canvas(source, sink), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    validation = await client.get(f"/workflow-drafts/{draft.id}/validation", headers=bearer(owner))
    assert validation_of(validation) == [("incompatible-connection", True)]
    assert validation.json()["problems"][0]["edgeId"] == "e0"

    for method, route in (("GET", "export"), ("GET", "export/inputs"), ("POST", "sync")):
        response = await client.request(method, f"/workflow-drafts/{draft.id}/{route}", headers=bearer(owner))
        assert response.status_code == 400, route
        assert "Incompatible types" in response.json()["detail"], route


async def test_a_connection_to_an_unknown_port_blocks_export(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    source, sink = pipeline_tools(owner)
    state = json.loads(canvas(source, sink))
    state["edges"][0]["targetHandle"] = "renamed"
    draft = WorkflowDraft(name="Stale", canvas_state=json.dumps(state), created_by_id=owner.id)
    await save(sessions, owner, source, sink, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))
    assert response.status_code == 400
    assert "Unknown port" in response.json()["detail"]

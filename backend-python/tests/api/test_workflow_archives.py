"""A workflow's archive - its download and the builder's export - holds its whole tree,
each nested workflow in a folder of its own: every `run:` must resolve next to the
document that writes it, even where a nested workflow runs another version of a tool its
parent runs too."""

import io
import json
import posixpath
import zipfile

import httpx
import pytest
import yaml

from app.domain.models.component import ComponentStatus
from app.domain.models.parameter import ParameterDirection
from app.domain.models.workflow_draft import WorkflowDraft
from tests.conftest import SessionFactory
from tests.db_factories import TOOL_CWL, bearer, port, save, tool, user, workflow

pytestmark = pytest.mark.anyio


def pipeline(*children: str) -> str:
    """A pipeline in the shape db_factories.workflow binds: step_<name> runs <name>.cwl."""
    steps = "".join(f"  step_{c}:\n    run: {c}.cwl\n    in: {{}}\n    out: []\n" for c in children)
    return f"cwlVersion: v1.2\nclass: Workflow\ninputs: {{}}\noutputs: {{}}\nsteps:\n{steps}"


def unresolved_runs(content: bytes) -> list[str]:
    """Every `run:` in the archive that names no file next to its document."""
    archive = zipfile.ZipFile(io.BytesIO(content))
    names = set(archive.namelist())
    missing = []
    for name in names:
        document = yaml.safe_load(archive.read(name))
        if not isinstance(document, dict) or document.get("class") != "Workflow":
            continue
        for step in document["steps"].values():
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), step["run"]))
            if target not in names:
                missing.append(f"{name}: {step['run']}")
    return missing


async def test_a_workflow_downloads_although_a_nested_one_runs_another_version_of_its_tool(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    v1 = tool("clean", owner, ComponentStatus.DEPRECATED)
    v1.cwl_content = TOOL_CWL + "# v1\n"
    v2 = tool("clean", owner, version=2)
    v2.cwl_content = TOOL_CWL + "# v2\n"
    inner = workflow("inner", owner, v1)
    inner.cwl_content = pipeline("clean")
    outer = workflow("outer", owner, v2, inner)
    outer.cwl_content = pipeline("clean", "inner")
    await save(sessions, owner, v1, v2)
    await save(sessions, inner)
    await save(sessions, outer)

    response = await client.get(f"/components/{outer.id}/download")

    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == [
        "clean.cwl",
        "inner/clean.cwl",
        "inner/inner.cwl",
        "outer-inputs.yaml",
        "outer.cwl",
    ]
    assert archive.read("clean.cwl").decode().endswith("# v2\n")
    assert archive.read("inner/clean.cwl").decode().endswith("# v1\n")
    assert unresolved_runs(response.content) == []
    # the stored pipeline is untouched - only the archive's copy points into the folder
    assert "run: inner.cwl" in outer.cwl_content


async def test_a_canvas_running_a_workflow_exports_it_in_its_own_folder(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    owner = user()
    clean = tool("clean", owner)
    inner = workflow("inner", owner, clean)
    inner.cwl_content = pipeline("clean")
    inner.parameters = [port("in", ParameterDirection.INPUT)]
    other = tool("other", owner, ports=(port("out", ParameterDirection.OUTPUT),))
    await save(sessions, owner, clean, other)
    await save(sessions, inner)
    nodes = [
        {"id": f"n{i}", "position": {"x": i * 200, "y": 0}, "data": {"componentId": str(c.id)}}
        for i, c in enumerate((other, inner))
    ]
    edges = [{"id": "e0", "source": "n0", "target": "n1", "sourceHandle": "out", "targetHandle": "in"}]
    draft = WorkflowDraft(
        name="Outer", canvas_state=json.dumps({"nodes": nodes, "edges": edges}), created_by_id=owner.id
    )
    await save(sessions, draft)

    response = await client.get(f"/workflow-drafts/{draft.id}/export", headers=bearer(owner))

    assert response.status_code == 200, response.text
    names = sorted(zipfile.ZipFile(io.BytesIO(response.content)).namelist())
    assert names == ["inner/clean.cwl", "inner/inner.cwl", "other.cwl", "outer-inputs.yaml", "outer.cwl"]
    assert unresolved_runs(response.content) == []


async def test_a_workflow_downloads_with_the_current_descriptions_of_its_tree(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    # descriptions stay editable after publishing - the archive must carry the edited ones,
    # like a tool's own download, not the doc: stored with the CWL
    owner = user()
    clean = tool("clean", owner)
    clean.cwl_content = TOOL_CWL + "doc: Old tool text\n"
    clean.description = "New tool text"
    outer = workflow("outer", owner, clean)
    outer.cwl_content = pipeline("clean") + "doc: Old workflow text\n"
    outer.description = "New workflow text"
    await save(sessions, owner, clean)
    await save(sessions, outer)

    response = await client.get(f"/components/{outer.id}/download")

    assert response.status_code == 200, response.text
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert yaml.safe_load(archive.read("outer.cwl"))["doc"] == "New workflow text"
    assert yaml.safe_load(archive.read("clean.cwl"))["doc"] == "New tool text"


async def test_a_workflow_downloads_with_a_job_file_for_its_inputs(
    client: httpx.AsyncClient, sessions: SessionFactory
) -> None:
    # like a tool's bundle carries an inputs.yaml - here for a hand-written workflow, whose
    # inputs aren't the builder's `<step>__<port>` ids
    owner = user()
    clean = tool("clean", owner)
    outer = workflow("outer", owner, clean)
    outer.cwl_content = pipeline("clean").replace(
        "inputs: {}", "inputs:\n  tracks: File\n  maxspeed: {type: double, default: 20}\n  label: string?"
    )
    await save(sessions, owner, clean)
    await save(sessions, outer)

    response = await client.get(f"/components/{outer.id}/download")

    assert response.status_code == 200, response.text
    job_file = zipfile.ZipFile(io.BytesIO(response.content)).read("outer-inputs.yaml").decode()
    assert yaml.safe_load(job_file) == {
        "tracks": {"class": "File", "path": "/path/to/tracks"},
        "maxspeed": 20,
        "label": None,
    }
    assert "cwltool outer.cwl outer-inputs.yaml" in job_file
    assert "# tracks (File)" in job_file
    assert "# maxspeed (double)" in job_file

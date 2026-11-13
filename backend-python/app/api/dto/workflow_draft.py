import uuid
from datetime import datetime

from pydantic import Field

from app.api.dto.base import CamelModel
from app.api.dto.component import ParameterDto
from app.domain.canvas.validation import CanvasProblemType
from app.domain.models.component import ComponentStatus

MAX_NAME_LENGTH = 200
# generous but bounded - a canvas is a few KB in practice; the cap stops a runaway
# client from writing an unbounded blob into the TEXT column
MAX_CANVAS_STATE_LENGTH = 1_000_000


class LinkedWorkflowDto(CamelModel):
    """The newest version a draft's Save synced into My Components - what the next Save
    overwrites while it is a draft, and builds the next version on once it isn't."""

    id: uuid.UUID
    version: int
    status: ComponentStatus
    # a version of its lineage is public, so the name is fixed - renaming the canvas would
    # be refused on Save
    name_locked: bool = False


class WorkflowDraftListItemDto(CamelModel):
    id: uuid.UUID
    name: str
    node_count: int
    updated_at: datetime
    # the Workflow this draft has been synced to in My Components, if any - drives the
    # "also delete its versions in My Components?" prompt on delete
    linked_workflow: LinkedWorkflowDto | None = None


class WorkflowDraftDetailDto(CamelModel):
    id: uuid.UUID
    name: str
    # raw JSON string, opaque to the backend - the frontend parses it back into
    # React Flow nodes/edges
    canvas_state: str
    node_count: int
    updated_at: datetime
    created_at: datetime
    linked_workflow: LinkedWorkflowDto | None = None
    # componentIds on the canvas whose component has since been deleted - the builder
    # flags those nodes on open instead of failing later on connect/save/export
    missing_component_ids: list[str] = []
    #: {componentId: its ports now} for every component on the canvas the caller may read.
    #: canvas_state holds a copy from when each node was dropped, and a never-published
    #: workflow changes its ports in place on every sync - the builder takes these instead
    component_parameters: dict[str, list[ParameterDto]] = {}


class WorkflowDraftWriteRequestDto(CamelModel):
    """Body for both create and update - the editor always sends the full canvas."""

    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    canvas_state: str = Field(max_length=MAX_CANVAS_STATE_LENGTH)
    node_count: int = Field(ge=0)


class SyncedWorkflowDto(CamelModel):
    workflow_id: uuid.UUID
    name: str
    step_count: int
    version: int
    status: ComponentStatus


class CanvasProblemDto(CamelModel):
    type: CanvasProblemType
    #: ready-to-show, naming the component it is about
    message: str
    #: blocking problems stop export and sync; the rest are warnings to confirm
    blocking: bool
    #: stops a sync, though maybe not an export: the placeholder name may not become a lineage's
    blocks_sync: bool
    node_id: str | None = None
    edge_id: str | None = None


class CanvasValidationDto(CamelModel):
    """What export would make of the saved canvas - the builder shows it before downloading."""

    #: no blocking problem - export and sync go through
    exportable: bool
    problems: list[CanvasProblemDto]

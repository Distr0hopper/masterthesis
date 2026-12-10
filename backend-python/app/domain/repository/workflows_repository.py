import uuid
from dataclasses import dataclass
from typing import Protocol

from app.domain.models.component import Component, ComponentStatus
from app.domain.models.workflow_step import WorkflowStep


@dataclass(frozen=True)
class ComponentUsageRow:
    """One workflow version using a component lineage - one row per child version it uses."""

    workflow_id: uuid.UUID
    workflow_name: str
    workflow_version: int
    workflow_status: ComponentStatus
    component_version: int


class WorkflowsRepository(Protocol):
    """What only the composite side has: steps (the edges to child components), the
    builder-draft link, and the reverse lookup from a child to the workflows using it.
    Workflows themselves are Components - listing and loading them is ComponentsRepository's."""

    async def find_usages_of_lineage(self, name: str, visible_to: uuid.UUID | None) -> list[ComponentUsageRow]:
        """Every workflow version with a step bound to any version of the lineage `name` -
        a tool, or a nested workflow - restricted to what `visible_to` may see (public
        workflows, deprecated ones included, plus their own drafts)."""
        ...

    async def find_latest_by_draft_id(self, draft_id: uuid.UUID) -> Component | None:
        """The newest workflow version synced from this builder draft."""
        ...

    async def find_all_synced_from_draft(self, draft_id: uuid.UUID) -> list[Component]:
        """Every workflow version synced from this builder draft."""
        ...

    async def find_all_by_draft_ids(self, draft_ids: set[uuid.UUID]) -> list[Component]:
        """The newest workflow version per draft, for every draft in the set."""
        ...

    async def find_step_by_id(self, step_id: uuid.UUID) -> WorkflowStep | None: ...

    async def find_steps_by_component_id(self, component_id: uuid.UUID) -> list[WorkflowStep]:
        """Every step pinned to exactly this component version (not its whole lineage -
        that is find_usages_of_lineage), with its parent workflow loaded."""
        ...

    async def add_steps(self, steps: list[WorkflowStep], workflows: list[Component]) -> None:
        """Step edits together with the workflows they touch."""
        ...

    async def add_step(self, step: WorkflowStep) -> WorkflowStep: ...

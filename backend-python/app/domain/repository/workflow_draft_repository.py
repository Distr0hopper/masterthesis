import uuid
from typing import Protocol

from app.domain.models.workflow_draft import WorkflowDraft


class WorkflowDraftRepository(Protocol):
    async def find_all_by_user(self, user_id: uuid.UUID) -> list[WorkflowDraft]:
        """Most-recently-saved first."""
        ...

    async def find_all_mentioning(self, needle: str) -> list[WorkflowDraft]:
        """Drafts whose raw canvas text contains `needle` - a cheap pre-filter only, since
        canvas_state is opaque text; callers parse the canvas to confirm a real match."""
        ...

    async def find_by_id(self, draft_id: uuid.UUID) -> WorkflowDraft | None: ...

    async def add(self, draft: WorkflowDraft) -> WorkflowDraft: ...

    async def delete(self, draft: WorkflowDraft) -> None: ...

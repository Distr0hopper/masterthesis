from app.api.dto.workflow_draft import (
    CanvasProblemDto,
    CanvasValidationDto,
    LinkedWorkflowDto,
    SyncedWorkflowDto,
    WorkflowDraftDetailDto,
    WorkflowDraftListItemDto,
)
from app.api.transformer.parameter_transformer import ParameterTransformer
from app.domain.canvas.validation import CanvasProblem
from app.domain.models.component import Component, ComponentStatus
from app.domain.models.workflow_draft import WorkflowDraft


class WorkflowDraftTransformer:
    @staticmethod
    def to_validation(problems: list[CanvasProblem]) -> CanvasValidationDto:
        return CanvasValidationDto(
            exportable=not any(p.blocking for p in problems),
            problems=[
                CanvasProblemDto(
                    type=p.type,
                    message=p.message,
                    blocking=p.blocking,
                    blocks_sync=p.blocks_sync,
                    node_id=p.node_id,
                    edge_id=p.edge_id,
                )
                for p in problems
            ],
        )

    @staticmethod
    def to_linked_workflow(workflow: Component | None, locked_names: set[str]) -> LinkedWorkflowDto | None:
        if workflow is None:
            return None
        return LinkedWorkflowDto(
            id=workflow.id,
            version=workflow.version,
            status=ComponentStatus(workflow.status),
            name_locked=workflow.name in locked_names,
        )

    @staticmethod
    def to_list_item(
        draft: WorkflowDraft, linked_workflow: Component | None = None, locked_names: set[str] | None = None
    ) -> WorkflowDraftListItemDto:
        return WorkflowDraftListItemDto(
            id=draft.id,
            name=draft.name,
            node_count=draft.node_count,
            updated_at=draft.updated_at,
            linked_workflow=WorkflowDraftTransformer.to_linked_workflow(linked_workflow, locked_names or set()),
        )

    @staticmethod
    def to_detail(
        draft: WorkflowDraft,
        linked_workflow: Component | None = None,
        missing_component_ids: list[str] | None = None,
        locked_names: set[str] | None = None,
        components: dict[str, Component] | None = None,
    ) -> WorkflowDraftDetailDto:
        return WorkflowDraftDetailDto(
            id=draft.id,
            name=draft.name,
            canvas_state=draft.canvas_state,
            node_count=draft.node_count,
            updated_at=draft.updated_at,
            created_at=draft.created_at,
            linked_workflow=WorkflowDraftTransformer.to_linked_workflow(linked_workflow, locked_names or set()),
            missing_component_ids=missing_component_ids or [],
            component_parameters={
                component_id: [
                    ParameterTransformer.to_parameter(p, component.ontology_url) for p in component.parameters
                ]
                for component_id, component in (components or {}).items()
            },
        )

    @staticmethod
    def to_synced(workflow: Component) -> SyncedWorkflowDto:
        return SyncedWorkflowDto(
            workflow_id=workflow.id,
            name=workflow.name,
            step_count=len(workflow.steps),
            version=workflow.version,
            status=ComponentStatus(workflow.status),
        )

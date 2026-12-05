from datetime import UTC, datetime
from typing import Any

from app.api.dto.component import (
    ComponentCommandExecuteRequestDto,
    ComponentAncestorDto,
    ComponentCreatorDto,
    ComponentImpactDraftDto,
    ComponentImpactDto,
    ComponentMatchDto,
    ComponentUsageDto,
    ExistingComponentDto,
    PublishImpactDto,
    SupersededVersionDto,
    SupersedingVersionDto,
)
from app.api.dto.tool import ToolDetailDto, ToolListItemDto
from app.api.dto.workflow import WorkflowDetailDto, WorkflowListItemDto
from app.api.link.component import ComponentLinkBuilder
from app.api.permission.component_permission_validator import ComponentPermissionValidator
from app.api.transformer.parameter_transformer import ParameterTransformer
from app.api.transformer.workflow_transformer import WorkflowTransformer
from app.application.commands.commands import ComponentCommand
from app.application.commands.registry import unpublish_window
from app.application.service.compatibility_service import RankedComponent
from app.application.service.components_service import ComponentImpact, ComponentUsage, SupersededVersion
from app.domain.composite import lifecycle
from app.domain.models.component import Component
from app.domain.models.user import User
from app.infrastructure.cwl.cwl_parser import inject_description


class ComponentTransformer:
    """The polymorphic view: one entry point per shape, dispatching on the component's
    kind to the matching variant DTO."""

    @staticmethod
    def to_domain_command(dto: ComponentCommandExecuteRequestDto) -> ComponentCommand:
        return ComponentCommand(
            type=dto.command,
            note=dto.note,
            description=dto.description,
            domains=dto.domains,
            publish_components=dto.publish_components,
            unpublish_parents=dto.unpublish_parents,
            deprecation_note=dto.deprecation_note,
        )

    @staticmethod
    def to_domains(component: Component) -> list[str]:
        return sorted(d.domain for d in component.domains)

    @staticmethod
    def to_creator(component: Component) -> ComponentCreatorDto | None:
        creator = component.created_by
        if creator is None:
            return None
        return ComponentCreatorDto(
            id=creator.id, email=creator.email, first_name=creator.first_name, last_name=creator.last_name
        )

    @staticmethod
    def to_list_item(
        component: Component,
        is_favorite: bool,
        current_user: User | None,
        include_parameters: bool = False,
        version_count: int | None = None,
    ) -> ToolListItemDto | WorkflowListItemDto:
        shared: dict[str, Any] = dict(
            id=component.id,
            name=component.name,
            description=component.description,
            author_name=component.author_name,
            created_by=ComponentTransformer.to_creator(component),
            version=component.version,
            domains=ComponentTransformer.to_domains(component),
            status=component.status,
            deprecation_note=component.deprecation_note,
            first_published_at=component.first_published_at,
            created_at=component.created_at,
            is_favorite=is_favorite,
            version_count=version_count,
            parameters=(
                [ParameterTransformer.to_parameter(p, component.ontology_url) for p in component.parameters]
                if include_parameters
                else None
            ),
        )
        if component.is_tool:
            dto = ToolListItemDto(**shared, repo_url=component.repo_url)
        else:
            dto = WorkflowListItemDto(
                **shared,
                step_count=len(component.steps),
                source=component.source,
                draft_id=component.workflow.draft_id if component.workflow is not None else None,
            )
        return ComponentLinkBuilder(current_user).attach_links(dto, component)

    @staticmethod
    def to_ranked_list_item(
        ranked: RankedComponent, is_favorite: bool, current_user: User | None
    ) -> ToolListItemDto | WorkflowListItemDto:
        dto = ComponentTransformer.to_list_item(ranked.component, is_favorite, current_user, include_parameters=True)
        match = ranked.match
        dto.match = ComponentMatchDto(
            score=match.score,
            status=match.status,
            component_id=match.frame.component_id if match.frame else None,
            component_name=match.frame.component_name if match.frame else None,
        )
        return dto

    @staticmethod
    def to_detail(
        component: Component, is_favorite: bool, current_user: User | None
    ) -> ToolDetailDto | WorkflowDetailDto:
        shared: dict[str, Any] = dict(
            id=component.id,
            name=component.name,
            author_name=component.author_name,
            created_by=ComponentTransformer.to_creator(component),
            description=component.description,
            repo_url=component.repo_url,
            repo_commit_sha=component.repo_commit_sha,
            doi=component.doi,
            version=component.version,
            ontology_url=component.ontology_url,
            domains=ComponentTransformer.to_domains(component),
            source=component.source,
            status=component.status,
            deprecation_note=component.deprecation_note,
            first_published_at=component.first_published_at,
            unpublishable_until=(
                lifecycle.unpublishable_until(component, unpublish_window())
                if lifecycle.within_unpublish_window(component, datetime.now(UTC), unpublish_window())
                else None
            ),
            superseded_by=(
                SupersedingVersionDto(id=component.superseded_by[0], version=component.superseded_by[1])
                if component.superseded_by is not None
                else None
            ),
            parameters=[ParameterTransformer.to_parameter(p, component.ontology_url) for p in component.parameters],
            created_at=component.created_at,
            updated_at=component.updated_at,
            is_favorite=is_favorite,
        )
        if component.is_tool:
            tool = component.tool
            dto = ToolDetailDto(
                **shared,
                cwl_content=inject_description(component.cwl_content, component.description),
                cwl_type=tool.cwl_type if tool is not None else None,
                dockerfile_content=tool.dockerfile_content if tool is not None else None,
                docker_pull_reference=tool.docker_pull_reference if tool is not None else None,
            )
        else:
            dto = WorkflowDetailDto(
                **shared,
                cwl_content=inject_description(component.cwl_content, component.description),
                steps=[WorkflowTransformer.to_step(s, current_user) for s in component.steps],
                draft_id=component.workflow.draft_id if component.workflow is not None else None,
            )
        return ComponentLinkBuilder(current_user).attach_links(dto, component)

    @staticmethod
    def to_existing(component: Component, current_user: User | None) -> ExistingComponentDto:
        return ExistingComponentDto(
            id=component.id,
            kind=component.kind,
            name=component.name,
            version=component.version,
            domains=ComponentTransformer.to_domains(component),
            status=component.status,
            created_at=component.created_at,
            created_by=ComponentTransformer.to_creator(component),
            can_add_version=ComponentPermissionValidator(current_user).can_update(component)
            and (component.is_tool or not lifecycle.edited_in_builder(component)),
        )

    @staticmethod
    def to_usage(usage: ComponentUsage) -> ComponentUsageDto:
        return ComponentUsageDto(
            id=usage.workflow_id,
            name=usage.workflow_name,
            version=usage.workflow_version,
            status=usage.workflow_status,
            component_versions=usage.component_versions,
        )

    @staticmethod
    def to_ancestor(component: Component, unpublishable: bool = False) -> ComponentAncestorDto:
        return ComponentAncestorDto(
            id=component.id,
            name=component.name,
            version=component.version,
            status=component.status,
            created_by=ComponentTransformer.to_creator(component),
            unpublishable=unpublishable,
        )

    @staticmethod
    def to_publish_impact(superseded: list[SupersededVersion]) -> PublishImpactDto:
        return PublishImpactDto(
            supersedes=[
                SupersededVersionDto(
                    id=s.component.id,
                    kind=s.component.kind,
                    name=s.component.name,
                    version=s.component.version,
                    superseded_by_version=s.superseded_by.version,
                    workflow_count=s.workflow_count,
                )
                for s in superseded
            ],
            unpublish_window_seconds=int(unpublish_window().total_seconds()),
        )

    @staticmethod
    def to_impact(impact: ComponentImpact) -> ComponentImpactDto:
        return ComponentImpactDto(
            own_public_ancestors=[
                ComponentTransformer.to_ancestor(a, unpublishable=a.id in impact.unpublishable_ancestor_ids)
                for a in impact.own_public_ancestors
            ],
            foreign_public_ancestors=[ComponentTransformer.to_ancestor(a) for a in impact.foreign_public_ancestors],
            workflows=[ComponentTransformer.to_usage(u) for u in impact.workflows],
            hidden_workflow_count=impact.hidden_workflow_count,
            drafts=[ComponentImpactDraftDto(id=d.draft_id, name=d.name) for d in impact.own_drafts],
            other_draft_count=impact.other_draft_count,
        )

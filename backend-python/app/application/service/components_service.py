import io
import uuid
import zipfile
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends

from app.application.commands.commands import ComponentCommand, ComponentCommandType
from app.application.commands.registry import (
    CommandSpec,
    is_deprecatable,
    is_logged_in,
    is_owner,
    is_publishable,
    is_readable_by,
    is_undeprecatable,
    unpublish_window,
    within_unpublish_window_now,
)
from app.application.exception.component_exceptions import (
    ComponentHasDeprecatedParentsError,
    ComponentHasLockedParentsError,
    ComponentHasPublicParentsError,
    ComponentNameAlreadyExistsError,
    ComponentNotFoundError,
    ComponentsWithoutDomainsError,
    ComponentUsedByOthersError,
    InvalidCwlError,
    MissingCommandPayloadError,
    OnlyDraftsCanBeDeletedError,
    SupersededVersionError,
    UnpublishWindowClosedError,
)
from app.application.exception.workflow_exceptions import (
    ConflictingAuxiliaryFileError,
    ConflictingStepFileError,
    NestedWorkflowsNotReadyError,
    UnpublishableWorkflowComponentsError,
    WorkflowHasUnpublishedComponentsError,
    WorkflowNotReadyToPublishError,
    WorkflowRunsDeprecatedComponentsError,
)
from app.application.unit_of_work import UnitOfWork
from app.domain.composite import lifecycle
from app.domain.composite.tree import ArchiveLayout, ConflictingTreeFileError
from app.domain.models.component import (
    MAX_DESCRIPTION_LENGTH,
    Component,
    ComponentKind,
    ComponentSource,
    ComponentStatus,
)
from app.domain.models.component_domain import ComponentDomain
from app.domain.models.parameter import Parameter
from app.domain.models.user import User
from app.domain.pagination.pagination import PaginatedList
from app.domain.repository.components_repository import ComponentListFilter
from app.infrastructure.cwl.canvas_graph import canvas_component_ids
from app.infrastructure.cwl.cwl_parser import (
    extract_input_declarations,
    extract_parameters,
    extract_schema_urls,
    generate_inputs_yaml,
    inject_description,
)
from app.infrastructure.cwl.workflow_generator import assemble_cwl_zip, generate_workflow_inputs_yaml
from app.infrastructure.cwl.workflow_parser import retarget_steps
from app.infrastructure.db.unit_of_work import SqlUnitOfWork
from app.infrastructure.format_service.format_service_client import FormatServiceClient
from app.infrastructure.format_service.ontology import resolve_ontology_url


@dataclass
class ComponentStats:
    tools_published: int
    workflows_published: int
    contributors: int


@dataclass
class ComponentUsage:
    """A workflow version that uses some version(s) of a component lineage."""

    workflow_id: uuid.UUID
    workflow_name: str
    workflow_version: int
    workflow_status: ComponentStatus
    #: the lineage versions its steps are bound to - usually one, ascending
    component_versions: list[int]


@dataclass(frozen=True)
class DraftRef:
    draft_id: uuid.UUID
    name: str


@dataclass(frozen=True)
class SupersededVersion:
    """An older version that publishing would deprecate - shown before the publish."""

    component: Component
    #: the newer version that replaces it
    superseded_by: Component
    #: workflows whose steps run exactly this version - they keep working; only counted,
    #: since other users' private ones must not be named
    workflow_count: int


@dataclass
class ComponentImpact:
    """What unpublishing or deleting one component version would touch - shown before either.

    Only what the actor may see is named: other users' draft workflows and their builder
    drafts are private, so those are just counted. Public workflows are visible to everyone,
    so the ones above it are named with their owner."""

    #: the actor's public workflows running it at any depth - published ones within their
    #: unpublish window become drafts with it; deprecated ones and those past it block it
    own_public_ancestors: list[Component] = field(default_factory=list)
    #: those of own_public_ancestors still within their unpublish window
    unpublishable_ancestor_ids: set[uuid.UUID] = field(default_factory=set)
    #: other users' public workflows running it at any depth - they block it
    foreign_public_ancestors: list[Component] = field(default_factory=list)
    #: the workflows whose steps use exactly this version - what a delete unmatches
    workflows: list[ComponentUsage] = field(default_factory=list)
    hidden_workflow_count: int = 0
    own_drafts: list[DraftRef] = field(default_factory=list)
    other_draft_count: int = 0


def _label(component: Component) -> str:
    return f"{component.name} v{component.version}"


def _label_with_note(component: Component) -> str:
    note = component.deprecation_note
    return f"{_label(component)}{f' ({note})' if note else ''}"


def _owner_name(component: Component) -> str:
    owner = component.created_by
    if owner is None:
        return "a former user"
    # same rule as the frontend's getCreatorDisplay, so the 409 names people like the dialog
    return f"{owner.first_name} {owner.last_name}" if owner.first_name and owner.last_name else owner.email


@dataclass(frozen=True)
class Ports:
    """A document's ports, format labels resolved - see ComponentsService.read_ports."""

    parameters: list[Parameter]
    ontology_url: str | None


@dataclass(frozen=True)
class Download:
    filename: str
    content: bytes | str
    media_type: str


class ComponentsService:
    """Everything that treats a Component uniformly, whatever its kind - the composite's
    shared operations. Kind-specific behaviour lives in ToolsService and WorkflowsService.

    Transactions: the methods a router calls for a write (execute_command, remove) are
    use cases - each opens the unit of work and commits once. Every other writing method -
    the command handlers of COMPONENT_COMMANDS included - runs inside its caller's unit and
    never commits."""

    def __init__(self, uow: UnitOfWork, format_service_client: FormatServiceClient):
        self.uow = uow
        self.format_service_client = format_service_client

    @staticmethod
    def get_service(
        uow: Annotated[UnitOfWork, Depends(SqlUnitOfWork.get_unit_of_work)],
        format_service_client: Annotated[FormatServiceClient, Depends(FormatServiceClient.get_client)],
    ) -> "ComponentsService":
        return ComponentsService(uow, format_service_client)

    # --- listing -------------------------------------------------------------------------

    async def list_components(
        self, filter: ComponentListFilter, pagination: PaginatedList
    ) -> tuple[list[Component], int]:
        # browse-list callers always see only PUBLISHED components - enforced here rather
        # than trusted from an arbitrary caller-supplied filter, so a public browse request
        # can never leak drafts regardless of what the router builds. The one addition is
        # `drafts_of`, which the router only ever sets to the authenticated caller.
        # `created_by` only narrows that listed set (a user's profile), so it is kept
        filter = replace(filter, statuses=lifecycle.LISTED_STATUSES)
        return await self.uow.components.find_paginated(filter, pagination)

    async def list_my_components_by_status(
        self,
        created_by_id: uuid.UUID,
        statuses: frozenset[ComponentStatus],
        kind: ComponentKind | None,
        source: ComponentSource | None,
        search: str | None,
        pagination: PaginatedList,
    ) -> tuple[list[Component], int]:
        filter = ComponentListFilter(
            created_by=created_by_id, statuses=statuses, kind=kind, source=source, search=search
        )
        return await self.uow.components.find_paginated(filter, pagination)

    async def version_counts(self, components: list[Component]) -> dict[str, int]:
        """{lineage name: its number of versions} - for an owner's own list rows, where a row
        stands for its lineage and offers the other versions. Every version of an own lineage
        is the owner's, so nothing hidden is counted."""
        return await self.uow.components.count_versions_by_name(sorted({c.name for c in components}))

    async def list_all_components(self, filter: ComponentListFilter) -> list[Component]:
        """Every component list_components would page through, unpaged - for callers that
        must order the whole set themselves before paging (the builder palette's ranking)."""
        filter = replace(filter, statuses=lifecycle.LISTED_STATUSES)
        return await self.uow.components.find_all_filtered(filter)

    async def lineages_containing(self, workflow: Component) -> frozenset[str]:
        """`workflow`'s lineage, and every lineage with a version that runs one of its
        versions at any depth - none of them can become a step of it, or the workflow would
        contain itself (see tree.would_create_cycle, which compares lineages too).

        Whole lineages, so a list never falls back to an older version that happens not to
        run it."""
        names = {workflow.name}
        for version in await self.uow.components.find_versions_by_name(workflow.name):
            names.update(ancestor.name for ancestor in await self.uow.components.find_ancestors(version.id))
        return frozenset(names)

    async def get_latest_components(self, limit: int, kind: ComponentKind | None = None) -> list[Component]:
        components = await self.uow.components.find_all(lifecycle.LISTED_STATUSES, kind)
        return sorted(components, key=lambda c: c.created_at, reverse=True)[:limit]

    async def get_stats(self) -> ComponentStats:
        return ComponentStats(
            tools_published=await self.uow.components.count_distinct_names(
                lifecycle.LISTED_STATUSES, ComponentKind.TOOL
            ),
            workflows_published=await self.uow.components.count_distinct_names(
                lifecycle.LISTED_STATUSES, ComponentKind.WORKFLOW
            ),
            contributors=await self.uow.components.count_distinct_contributors(lifecycle.LISTED_STATUSES),
        )

    # --- reading -------------------------------------------------------------------------

    async def get_component(self, component_id: uuid.UUID, kind: ComponentKind | None = None) -> Component:
        """The component with this id - and, when `kind` is given, only if it is that kind:
        a kind-specific endpoint treats the other kind's id as unknown."""
        component = await self.uow.components.find_by_id(component_id)
        if component is None or (kind is not None and component.kind != kind):
            raise ComponentNotFoundError(component_id, kind.value.capitalize() if kind is not None else "Component")
        return component

    async def get_visible_component(
        self, component_id: uuid.UUID, current_user: User | None, kind: ComponentKind | None = None
    ) -> Component:
        component = await self.get_component(component_id, kind)
        if not self.is_visible(component, current_user):
            raise ComponentNotFoundError(component_id, kind.value.capitalize() if kind is not None else "Component")
        return component

    @staticmethod
    def is_visible(component: Component, current_user: User | None) -> bool:
        return is_readable_by(current_user, component)

    async def get_versions(self, component: Component) -> list[Component]:
        return await self.uow.components.find_versions_by_name(component.name)

    async def get_visible_versions(self, component: Component, current_user: User | None) -> list[Component]:
        versions = await self.get_versions(component)
        return [v for v in versions if self.is_visible(v, current_user)]

    async def load_tree(self, component: Component) -> Component:
        """`component` with its whole composite below it loaded - see ComponentsRepository.load_tree."""
        return await self.uow.components.load_tree(component)

    # --- names ---------------------------------------------------------------------------

    async def find_latest_version_by_name(self, name: str, exclude_id: uuid.UUID | None = None) -> Component | None:
        """The newest version of the lineage holding this exact name, if it exists.

        `exclude_id` leaves out the lineage that version belongs to - a component trivially
        holds its own name, so a rename check has to skip it or it would always collide.
        """
        latest = await self.uow.components.find_latest_by_name(name)
        if latest is None or exclude_id is None:
            return latest
        excluded = await self.uow.components.find_by_id(exclude_id)
        return None if excluded is not None and excluded.name == latest.name else latest

    async def find_visible_latest_version_by_name(
        self, name: str, current_user: User | None, exclude_id: uuid.UUID | None = None
    ) -> Component | None:
        """The newest version of this lineage, but only if the caller may see it.

        A name can be held by someone else's unpublished draft. The name is still taken -
        it is a global key across both kinds (favourites reference components by name, and
        uq_components_name_version pins one row per name+version) - but the caller has no
        business learning anything about a draft that is not theirs, and linking them to a
        component they cannot open is a dead end.
        """
        existing = await self.find_latest_version_by_name(name, exclude_id)
        if existing is None or not self.is_visible(existing, current_user):
            return None
        return existing

    async def require_name_available(
        self, name: str, hint: str = "choose a different name", exclude_id: uuid.UUID | None = None
    ) -> None:
        """Enforces the lineage-name uniqueness in the service, so a collision comes back as
        a clean 409 rather than an IntegrityError from the database."""
        if await self.find_latest_version_by_name(name, exclude_id) is not None:
            raise ComponentNameAlreadyExistsError(name, hint)

    # --- ports ---------------------------------------------------------------------------

    @staticmethod
    def parse_ports(cwl_content: str, context: str, source: ComponentSource) -> list[Parameter]:
        """The ports of any CWL document - a tool's inputs/outputs, or a workflow's."""
        try:
            parameters = extract_parameters(cwl_content)
        except ValueError as err:
            raise InvalidCwlError(context, str(err)) from err

        # the packager writes formats it cannot vouch for - only a human-authored document's
        # formats are trusted
        if source == ComponentSource.AUTOMATED_PACKAGING:
            for parameter in parameters:
                parameter.format = None
        return parameters

    @staticmethod
    def ontology_url_for(cwl_content: str) -> str | None:
        """The ontology a document's formats belong to - see Component.ontology_url."""
        return resolve_ontology_url(extract_schema_urls(cwl_content))

    async def resolve_format_labels(self, ontology_url: str | None, parameters: list[Parameter]) -> None:
        """Fills format_label in place - shared by create and the parse previews, so what
        the user reviews is what gets saved."""
        # a format identifier only has a label within an ontology - without one (no
        # $schemas in the CWL) there is nothing to resolve against
        formats = {p.format for p in parameters if p.format}
        if ontology_url is None or not formats:
            return
        labels = await self.format_service_client.resolve_labels(formats, ontology_url)
        for parameter in parameters:
            if parameter.format:
                parameter.format_label = labels.get(parameter.format)

    async def read_ports(self, cwl_content: str, context: str, source: ComponentSource) -> Ports:
        """A document's ports and ontology, their format labels resolved. Asks the format
        service, so a use case calls it before opening its unit of work - a transaction
        must never wait on HTTP. Then assign_ports, inside it."""
        parameters = self.parse_ports(cwl_content, context, source)
        ontology_url = self.ontology_url_for(cwl_content)
        await self.resolve_format_labels(ontology_url, parameters)
        return Ports(parameters=parameters, ontology_url=ontology_url)

    @staticmethod
    def assign_ports(component: Component, ports: Ports) -> None:
        """Give `component` the ports read_ports read from its CWL - one component per read,
        since the parameters become its rows."""
        component.parameters = ports.parameters
        component.ontology_url = ports.ontology_url

    @staticmethod
    def truncate_description(description: str | None) -> str | None:
        # explicit user-submitted descriptions are already length-validated at the DTO
        # boundary (a no-op here) - this only actually kicks in for descriptions pulled
        # from the CWL's own `doc:` field or a repo's README during packaging, neither of
        # which the user directly typed, so silently truncating beats a hard failure
        return description if description is None else description[:MAX_DESCRIPTION_LENGTH]

    # --- lifecycle -----------------------------------------------------------------------

    async def publish(
        self, component: Component, current_user_id: uuid.UUID, publish_components: bool = False
    ) -> Component:
        """Make a component public - and deprecate the older versions of its lineage that are
        still published, since this one supersedes them.

        A tool simply flips. A workflow takes its whole tree into account: a public
        workflow whose steps run draft components would be broken for every other user -
        drafts are owner-only - so every component below it must be published too, at any
        depth. `publish_components` opts into publishing them as part of this action;
        without it the draft components are reported and nothing is changed.
        """
        if lifecycle.is_public(component):
            return component

        # a tool has no tree - load_tree leaves it as it is, and the check passes trivially
        await self.load_tree(component)
        check = lifecycle.can_publish(component, current_user_id)
        if check.root_unsettled:
            raise WorkflowNotReadyToPublishError(component.id)
        if check.unsettled_nested:
            raise NestedWorkflowsNotReadyError(check.unsettled_nested)
        if check.deprecated_children:
            raise WorkflowRunsDeprecatedComponentsError([_label_with_note(c) for c in check.deprecated_children])
        if check.foreign_drafts:
            raise UnpublishableWorkflowComponentsError(check.foreign_drafts)
        if check.own_drafts and not publish_components:
            raise WorkflowHasUnpublishedComponentsError(sorted({c.name for c in check.own_drafts}))
        if missing := lifecycle.without_domains([component, *check.own_drafts]):
            raise ComponentsWithoutDomainsError([_label(c) for c in missing])

        published = [*check.own_drafts, component]
        for c in published:
            await self._require_not_superseded(c)
        lifecycle.mark_published(published)
        superseded = await self._superseded_by_publishing(published)
        for older, newest in superseded:
            lifecycle.mark_superseded([older], newest)
        await self.uow.components.add_all([*published, *(older for older, _ in superseded)])
        return component

    async def get_publish_impact(self, component: Component, actor_id: uuid.UUID) -> list[SupersededVersion]:
        """The older versions publishing `component` would deprecate - shown before the publish,
        like get_impact before an unpublish. Covers the same set publish() makes public: the
        component and, for a workflow, the actor's own drafts below it (published along with
        it). Whether the publish is allowed at all is publish()'s answer, not this one's."""
        if lifecycle.is_public(component):
            return []
        await self.load_tree(component)
        check = lifecycle.can_publish(component, actor_id)
        impact = []
        for older, newest in await self._superseded_by_publishing([*check.own_drafts, component]):
            steps = await self.uow.workflows.find_steps_by_component_id(older.id)
            parents = {step.parent.id for step in steps if step.parent is not None}
            impact.append(SupersededVersion(component=older, superseded_by=newest, workflow_count=len(parents)))
        return impact

    async def _require_not_superseded(self, component: Component) -> None:
        newer = lifecycle.newer_published(component, await self.uow.components.find_versions_by_name(component.name))
        if newer is not None:
            raise SupersededVersionError(component.name, component.version, newer.version)

    async def _superseded_by_publishing(self, published: list[Component]) -> list[tuple[Component, Component]]:
        """(older, newest) for the still-published older versions of every lineage in
        `published` - publishing deprecates them: a new version replaces them in the list, and
        must keep doing so after an unpublish. Shared by publish and its preview, so the
        dialog names exactly what the publish then does."""
        newest_by_name: dict[str, Component] = {}
        for c in published:
            if c.name not in newest_by_name or c.version > newest_by_name[c.name].version:
                newest_by_name[c.name] = c
        superseded: list[tuple[Component, Component]] = []
        for newest in sorted(newest_by_name.values(), key=lambda c: c.name):
            versions = await self.uow.components.find_versions_by_name(newest.name)
            superseded.extend((older, newest) for older in lifecycle.superseded_by(newest, versions))
        return superseded

    async def unpublish(
        self, component: Component, current_user_id: uuid.UUID, unpublish_parents: bool = False
    ) -> Component:
        """Inverse of publish - only the creator can see the component again. Idempotent.

        Never breaks a public workflow running it: see _require_retractable. A deprecated
        version is undeprecated first - the table has no way from it back to draft."""
        if lifecycle.is_draft(component):
            return component
        if not lifecycle.can_transition(component, ComponentStatus.DRAFT):
            raise lifecycle.IllegalStatusTransitionError(component, ComponentStatus.DRAFT)
        # past its window others may run, nest or cite it - it can only be deprecated now
        if not lifecycle.within_unpublish_window(component, datetime.now(UTC), unpublish_window()):
            raise UnpublishWindowClosedError(_label(component))
        own_parents = await self._require_retractable(component, current_user_id, unpublish_parents)
        lifecycle.mark_draft([component, *own_parents])
        await self.uow.components.add_all([component, *own_parents])
        return component

    async def _require_retractable(
        self, component: Component, actor_id: uuid.UUID, unpublish_parents: bool
    ) -> list[Component]:
        """The rule shared by unpublish and delete - both take a version out of public view.

        Every public workflow running it, at any depth, would break. Other users' block it:
        only their owners may take them down. The actor's own go down with it, but only
        when opted into - the impact endpoint shows them beforehand, so the refusal here is
        for races. Returns those own workflows.
        """
        impact = lifecycle.retract_impact(
            await self.uow.components.find_ancestors(component.id), actor_id, datetime.now(UTC), unpublish_window()
        )
        if impact.foreign:
            raise ComponentUsedByOthersError([f"{_label(w)} by {_owner_name(w)}" for w in impact.foreign])
        if impact.own_deprecated:
            raise ComponentHasDeprecatedParentsError([_label(w) for w in impact.own_deprecated])
        if impact.own_locked:
            raise ComponentHasLockedParentsError([_label(w) for w in impact.own_locked])
        if impact.own and not unpublish_parents:
            raise ComponentHasPublicParentsError([_label(w) for w in impact.own])
        return impact.own

    async def deprecate(self, component: Component, note: str | None) -> Component:
        """Retract a public version without breaking anything: it stays readable and keeps
        working wherever it already runs, but is no longer listed or offered for new use -
        so, unlike unpublishing, no workflow above it needs a check. Deprecating again only
        replaces the note."""
        lifecycle.mark_deprecated(component, (note or "").strip() or None)
        return await self.uow.components.add(component)

    async def undeprecate(self, component: Component) -> Component:
        await self._require_not_superseded(component)
        lifecycle.mark_undeprecated(component)
        return await self.uow.components.add(component)

    async def update_description(self, component: Component, description: str | None) -> Component:
        component.description = description
        return await self.uow.components.add(component)

    async def update_domains(self, component: Component, domains: list[str] | None) -> Component:
        if not domains:
            raise MissingCommandPayloadError(ComponentCommandType.UPDATE_DOMAIN, "domains")
        component.domains = [ComponentDomain(domain=d) for d in domains]
        return await self.uow.components.add(component)

    async def add_favorite(self, component: Component, user_id: uuid.UUID) -> Component:
        # favoriting is scoped to the whole lineage (name), not the specific version row the
        # star was clicked on - so every version favorites together
        await self.uow.favorites.add(user_id, component.name)
        return component

    async def remove_favorite(self, component: Component, user_id: uuid.UUID) -> Component:
        await self.uow.favorites.remove(user_id, component.name)
        return component

    async def execute_command(
        self, component: Component, command: ComponentCommand, current_user_id: uuid.UUID
    ) -> Component:
        """Run one command of COMPONENT_COMMANDS as one transaction. The handlers it
        dispatches to (publish, deprecate, add_favorite, ...) never commit themselves."""
        spec = COMPONENT_COMMANDS[command.type]
        async with self.uow:
            component = await spec.run(self, component, command, current_user_id)
            await self.uow.commit()
        return await self.reload(component)

    async def reload(self, component: Component) -> Component:
        """`component` freshly read with one composite level loaded - for the response after
        a write, see ComponentsRepository.find_by_id_fresh."""
        reloaded = await self.uow.components.find_by_id_fresh(component.id)
        assert reloaded is not None
        return reloaded

    # --- favorites -----------------------------------------------------------------------

    async def favorited_names(self, user: User | None) -> set[str]:
        return await self.uow.favorites.find_favorited_names(user.id) if user is not None else set()

    # --- usages and deletion -------------------------------------------------------------

    async def list_usages(self, component: Component, current_user: User | None) -> list[ComponentUsage]:
        """The workflows whose steps run any version of `component`'s lineage - its parents in
        the composite, for the detail page's "Used in these workflows". Same visibility as
        get_visible_component: published workflows, plus the user's own drafts."""
        rows = await self.uow.workflows.find_usages_of_lineage(
            component.name, current_user.id if current_user is not None else None
        )
        usages: dict[uuid.UUID, ComponentUsage] = {}
        for row in rows:  # ordered by workflow name and version, then child version
            usage = usages.get(row.workflow_id)
            if usage is None:
                usages[row.workflow_id] = ComponentUsage(
                    workflow_id=row.workflow_id,
                    workflow_name=row.workflow_name,
                    workflow_version=row.workflow_version,
                    workflow_status=row.workflow_status,
                    component_versions=[row.component_version],
                )
            else:
                usage.component_versions.append(row.component_version)
        return list(usages.values())

    async def get_impact(self, component: Component, current_user: User) -> ComponentImpact:
        """What unpublishing or deleting exactly this version touches - shown before either.

        The same answer serves both: the public workflows above it decide whether it may be
        taken out of public view at all (see _require_retractable), and the direct usages
        are what a delete additionally unmatches."""
        retract = lifecycle.retract_impact(
            await self.uow.components.find_ancestors(component.id),
            current_user.id,
            datetime.now(UTC),
            unpublish_window(),
        )
        impact = ComponentImpact(
            own_public_ancestors=sorted(
                [*retract.own, *retract.own_deprecated, *retract.own_locked], key=lambda a: (a.name, a.version)
            ),
            unpublishable_ancestor_ids={a.id for a in retract.own},
            foreign_public_ancestors=retract.foreign,
        )

        parents: dict[uuid.UUID, Component] = {}
        for step in await self.uow.workflows.find_steps_by_component_id(component.id):
            if step.parent is not None:
                parents[step.parent.id] = step.parent
        for parent in sorted(parents.values(), key=lambda w: (w.name, w.version)):
            if self.is_visible(parent, current_user):
                impact.workflows.append(
                    ComponentUsage(
                        workflow_id=parent.id,
                        workflow_name=parent.name,
                        workflow_version=parent.version,
                        workflow_status=parent.status,
                        component_versions=[component.version],
                    )
                )
            else:
                impact.hidden_workflow_count += 1

        component_id = str(component.id)
        for draft in await self.uow.drafts.find_all_mentioning(component_id):
            if component_id not in canvas_component_ids(draft.canvas_state):
                continue
            if draft.created_by_id == current_user.id:
                impact.own_drafts.append(DraftRef(draft_id=draft.id, name=draft.name))
            else:
                impact.other_draft_count += 1
        impact.own_drafts.sort(key=lambda d: d.name)
        return impact

    async def _detach(self, component_id: uuid.UUID) -> None:
        """Unmatch every step pinned to a component version that is about to be deleted -
        a tool or a nested workflow alike.

        The FK's ON DELETE SET NULL alone would leave such steps CONFIRMED/SUGGESTED with
        no component. Their workflows' status is _remove's concern. Deliberately never rebinds to another
        version of the lineage - the user picks the replacement. Builder drafts need no
        cascade: their canvas is checked for missing components whenever it is opened.
        """
        steps = await self.uow.workflows.find_steps_by_component_id(component_id)
        if not steps:
            return
        for step in steps:
            lifecycle.unbind_step(step)
        await self.uow.workflows.add_steps(steps, [])

    async def remove(
        self,
        component: Component,
        deleted_by_id: uuid.UUID,
        delete_linked_draft: bool = False,
        unpublish_parents: bool = False,
    ) -> bool:
        """Delete one component version, cascading into everything that references it.

        Refused when public workflows of other users run it, at any depth; the deleter's
        own ones become drafts with `unpublish_parents` (see _require_retractable). The
        steps pinned to it are unmatched (see _detach), and the lineage's favorites
        go with its last version. For a workflow, `delete_linked_draft` also deletes the
        builder canvas it was synced from - the mirror of WorkflowDraftService.delete_draft's
        delete_linked_workflow: both directions of the draft <-> workflow link are opt-in,
        so neither side's delete silently destroys the other. Returns whether a draft was
        deleted.

        All of it is one transaction: either the component and everything cascading from it
        is gone, or nothing is.
        """
        async with self.uow:
            deleted_draft = await self._remove(component, deleted_by_id, delete_linked_draft, unpublish_parents)
            await self.uow.commit()
        return deleted_draft

    async def _remove(
        self,
        component: Component,
        deleted_by_id: uuid.UUID,
        delete_linked_draft: bool = False,
        unpublish_parents: bool = False,
    ) -> bool:
        # a public version may be referenced by others - it is only ever deprecated
        if not lifecycle.is_draft(component):
            raise OnlyDraftsCanBeDeletedError(_label(component))
        versions = await self.get_versions(component)
        # read before the row goes away - the FK is ON DELETE SET NULL on the workflow side,
        # so nothing else recovers which draft this came from
        draft_id = component.workflow.draft_id if component.workflow is not None else None
        name = component.name

        # before _detach - unbinding the steps is what makes them stop pointing upwards
        own_parents = await self._require_retractable(component, deleted_by_id, unpublish_parents)
        await self._detach(component.id)
        # every public workflow above it, not just the direct parents: a parent becoming a
        # draft leaves the public workflow nesting that parent running a draft as well
        lifecycle.mark_draft(own_parents)
        await self.uow.components.add_all(own_parents)
        await self.uow.components.delete(component)
        if len(versions) == 1:
            await self.uow.favorites.delete_by_name(name)

        if not delete_linked_draft or draft_id is None:
            return False
        draft = await self.uow.drafts.find_by_id(draft_id)
        if draft is None or draft.created_by_id != deleted_by_id:
            return False
        await self.uow.drafts.delete(draft)
        return True

    async def remove_synced_from_draft(self, draft_id: uuid.UUID, owner_id: uuid.UUID) -> int:
        """Delete every draft workflow version synced from this builder draft that the user
        owns. Returns how many were removed. Runs inside the caller's unit of work.

        Public versions stay - only drafts are ever deleted; they just lose the link to the
        canvas. Never takes public workflows above them down - a version still nested in one
        makes the whole call fail (see _require_retractable)."""
        removed = 0
        for workflow in await self.uow.workflows.find_all_synced_from_draft(draft_id):
            if workflow.created_by_id == owner_id and lifecycle.is_draft(workflow):
                await self._remove(workflow, owner_id)
                removed += 1
        return removed

    # --- download ------------------------------------------------------------------------

    async def get_download(self, component: Component) -> Download:
        """Either kind as a zip that runs as it is: a tool with its .cwl, every file it
        imports and a job file (inputs.yaml); a workflow with its pipeline, every step
        document of its tree and every file any of them imports - each nested workflow in a
        folder of its own (see ArchiveLayout) - and a job file for its inputs."""
        if component.is_tool:
            return self._tool_download(component)

        await self.load_tree(component)
        # same archive layout and naming as the builder's "Export CWL" (assemble_cwl_zip)
        try:
            layout = ArchiveLayout.of(component)
        except ConflictingTreeFileError as err:
            raise (ConflictingAuxiliaryFileError if err.imported else ConflictingStepFileError)(err.path) from err
        filename, content = assemble_cwl_zip(
            component.name,
            retarget_steps(
                inject_description(component.cwl_content, component.description), layout.retargets.get("", {})
            ),
            self.laid_out_documents(layout),
            sorted(layout.imported.items()),
            inputs_yaml=generate_workflow_inputs_yaml(component.name, self._inputs_document(component.cwl_content)),
        )
        return Download(filename=filename, content=content, media_type="application/zip")

    @staticmethod
    def _tool_download(tool: Component) -> Download:
        base_name = f"{tool.name}-v{tool.version}"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{base_name}.cwl", inject_description(tool.cwl_content, tool.description))
            zf.writestr("inputs.yaml", generate_inputs_yaml(tool.parameters, tool.name, tool.version))
            for file in sorted(tool.files, key=lambda f: f.path):
                zf.writestr(file.path, file.content)
        return Download(filename=f"{base_name}.zip", content=buffer.getvalue(), media_type="application/zip")

    @staticmethod
    def _inputs_document(cwl_content: str) -> dict[str, Any]:
        """A stored workflow's inputs in the shape generate_workflow_inputs_yaml reads -
        builder-generated or hand-written, as its document declares them."""
        inputs: dict[str, Any] = {}
        for name, (cwl_type, default) in extract_input_declarations(cwl_content).items():
            inputs[name] = {"type": cwl_type} if default is None else {"type": cwl_type, "default": default}
        return {"inputs": inputs}

    @staticmethod
    def laid_out_documents(layout: ArchiveLayout) -> list[tuple[str, str]]:
        """(path, CWL) of every document below the root of `layout`, sorted - each nested
        workflow's steps pointed into its folder, each with its current description. Shared
        with the builder's export."""
        return [
            (
                path,
                retarget_steps(
                    inject_description(component.cwl_content, component.description), layout.retargets.get(path, {})
                ),
            )
            for path, component in sorted(layout.documents.items())
        ]


#: Every command a component understands, whatever its kind - see app.application.commands.registry
COMPONENT_COMMANDS: dict[ComponentCommandType, CommandSpec[ComponentsService, ComponentCommand]] = {
    ComponentCommandType.ADD_FAVORITE: CommandSpec(
        rel="favorite", allowed=is_logged_in, run=lambda s, c, cmd, user: s.add_favorite(c, user)
    ),
    ComponentCommandType.REMOVE_FAVORITE: CommandSpec(
        rel="unfavorite", allowed=is_logged_in, run=lambda s, c, cmd, user: s.remove_favorite(c, user)
    ),
    ComponentCommandType.PUBLISH: CommandSpec(
        rel="publish",
        allowed=is_owner,
        available=is_publishable,
        run=lambda s, c, cmd, user: s.publish(c, user, cmd.publish_components),
    ),
    ComponentCommandType.UNPUBLISH: CommandSpec(
        rel="unpublish",
        allowed=is_owner,
        available=within_unpublish_window_now,
        run=lambda s, c, cmd, user: s.unpublish(c, user, cmd.unpublish_parents),
    ),
    ComponentCommandType.UPDATE_DESCRIPTION: CommandSpec(
        rel="updateDescription", allowed=is_owner, run=lambda s, c, cmd, user: s.update_description(c, cmd.description)
    ),
    ComponentCommandType.UPDATE_DOMAIN: CommandSpec(
        rel="updateDomain", allowed=is_owner, run=lambda s, c, cmd, user: s.update_domains(c, cmd.domains)
    ),
    ComponentCommandType.DEPRECATE: CommandSpec(
        rel="deprecate",
        allowed=is_owner,
        available=is_deprecatable,
        run=lambda s, c, cmd, user: s.deprecate(c, cmd.deprecation_note),
    ),
    ComponentCommandType.UNDEPRECATE: CommandSpec(
        rel="undeprecate",
        allowed=is_owner,
        available=is_undeprecatable,
        run=lambda s, c, cmd, user: s.undeprecate(c),
    ),
}

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends

from app.application.exception.workflow_draft_exceptions import (
    ExportValidationError,
    WorkflowDraftNotFoundError,
)
from app.application.service.compatibility_service import CompatibilityService
from app.application.service.components_service import ComponentsService
from app.application.service.workflows_service import StepBinding, WorkflowsService
from app.application.unit_of_work import UnitOfWork
from app.domain.canvas.validation import (
    CanvasProblem,
    CanvasProblemType,
    component_problems,
    connection_problem,
    disconnected_problems,
    name_problems,
    shared_input_problems,
    unconnected_input_problems,
    wires,
)
from app.domain.composite import lifecycle
from app.domain.composite.tree import ArchiveLayout, ConflictingTreeFileError
from app.domain.models.component import Component, ComponentSource
from app.domain.models.parameter import ParameterDirection
from app.domain.models.workflow_draft import WorkflowDraft
from app.infrastructure.cwl.canvas_graph import (
    CanvasCycleError,
    CanvasFormatError,
    canvas_component_ids,
    node_component_id,
    parse_canvas,
    topological_sort,
)
from app.infrastructure.cwl.cwl_parser import (
    extract_input_declarations,
    extract_input_secondary_files,
    extract_output_types,
)
from app.infrastructure.cwl.workflow_generator import (
    PortSpec,
    assemble_cwl_zip,
    assign_step_ids,
    build_workflow_document,
    generate_workflow_inputs_yaml,
    render_workflow_cwl,
    safe_workflow_slug,
)
from app.infrastructure.db.unit_of_work import SqlUnitOfWork

logger = logging.getLogger("app.application.service.workflow_draft_service")


def _is_file_type(cwl_type: str) -> bool:
    return cwl_type.strip().lower().startswith("file")


@dataclass(frozen=True)
class _GeneratedWorkflow:
    """A canvas turned into a Workflow document, with what it was built from - export
    and sync each need a different part of it, so the canvas is parsed only once."""

    document: dict[str, Any]
    #: in topological order - the order the steps are numbered and stored in
    ordered_nodes: list[dict[str, Any]]
    components: dict[str, Component]
    ports: dict[str, PortSpec]


@dataclass(frozen=True)
class _CheckedCanvas:
    """A canvas and everything wrong with it. The parts export builds from are set only
    when nothing blocks."""

    problems: list[CanvasProblem]
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    #: in topological order - None when the canvas has a cycle
    ordered_nodes: list[dict[str, Any]] | None
    components: dict[str, Component]

    def blocking(self, for_sync: bool = False) -> list[CanvasProblem]:
        """What stops an export - or, `for_sync`, a sync (see CanvasProblem.blocks_sync)."""
        return [p for p in self.problems if (p.blocks_sync if for_sync else p.blocking)]


class WorkflowDraftService:
    def __init__(
        self,
        uow: UnitOfWork,
        components_service: ComponentsService,
        workflows_service: WorkflowsService,
        compatibility_service: CompatibilityService,
    ):
        self.uow = uow
        self.components_service = components_service
        self.workflows_service = workflows_service
        self.compatibility_service = compatibility_service

    @staticmethod
    def get_service(
        uow: Annotated[UnitOfWork, Depends(SqlUnitOfWork.get_unit_of_work)],
        components_service: Annotated[ComponentsService, Depends(ComponentsService.get_service)],
        workflows_service: Annotated[WorkflowsService, Depends(WorkflowsService.get_service)],
        compatibility_service: Annotated[CompatibilityService, Depends(CompatibilityService.get_service)],
    ) -> "WorkflowDraftService":
        return WorkflowDraftService(uow, components_service, workflows_service, compatibility_service)

    async def list_my_drafts(self, user_id: uuid.UUID) -> list[WorkflowDraft]:
        return await self.uow.drafts.find_all_by_user(user_id)

    async def linked_workflows(self, draft_ids: set[uuid.UUID]) -> dict[uuid.UUID, Component]:
        """{draft_id: newest workflow version} for the drafts synced to a My Components entry."""
        return await self.workflows_service.linked_workflows(draft_ids)

    async def locked_names(self, workflows: Iterable[Component]) -> set[str]:
        """The lineages among `workflows` whose name is fixed - see lifecycle.name_locked: a
        version of them is public, so the builder must not offer to rename the canvas."""
        names = sorted({w.name for w in workflows})
        return await self.uow.components.find_names_with_status(names, lifecycle.PUBLIC_STATUSES)

    async def get_draft(self, draft_id: uuid.UUID) -> WorkflowDraft:
        """Fetch one draft - who may open it is the router's check (WorkflowDraftPermissionValidator)."""
        draft = await self.uow.drafts.find_by_id(draft_id)
        if draft is None:
            raise WorkflowDraftNotFoundError(draft_id)
        return draft

    async def create_draft(
        self,
        name: str,
        canvas_state: str,
        node_count: int,
        user_id: uuid.UUID,
    ) -> WorkflowDraft:
        draft = WorkflowDraft(
            name=name,
            canvas_state=canvas_state,
            node_count=node_count,
            created_by_id=user_id,
        )
        async with self.uow:
            await self.uow.drafts.add(draft)
            await self.uow.commit()
        return draft

    async def update_draft(
        self,
        draft: WorkflowDraft,
        name: str,
        canvas_state: str,
        node_count: int,
    ) -> WorkflowDraft:
        # full replacement, not a patch - the editor always sends its complete canvas
        draft.name = name
        draft.canvas_state = canvas_state
        draft.node_count = node_count
        async with self.uow:
            await self.uow.drafts.add(draft)
            await self.uow.commit()
        return draft

    async def delete_draft(self, draft: WorkflowDraft, delete_linked_workflow: bool = False) -> None:
        # by default the FK is ON DELETE SET NULL, so the synced My Components copy just
        # loses its "edit in builder" link and stays. The user can opt to drop it too -
        # every version synced from this canvas. One transaction either way.
        async with self.uow:
            if delete_linked_workflow:
                await self.components_service.remove_synced_from_draft(draft.id, draft.created_by_id)
            await self.uow.drafts.delete(draft)
            await self.uow.commit()

    async def missing_component_ids(self, draft: WorkflowDraft) -> list[str]:
        """The componentIds on the draft's canvas that no longer resolve - lets the builder
        flag deleted components as soon as a draft is opened, not only on export."""
        _found, missing = await self.canvas_components(draft)
        return missing

    async def canvas_components(self, draft: WorkflowDraft) -> tuple[dict[str, Component], list[str]]:
        """({component_id: Component}, [unresolvable ids]) for the components on the draft's
        canvas - what opening it shows: the current ports of each, and which are gone."""
        return await self._resolve_components(draft, canvas_component_ids(draft.canvas_state))

    async def _resolve_components(
        self, draft: WorkflowDraft, component_ids: list[str]
    ) -> tuple[dict[str, Component], list[str]]:
        """({component_id: Component}, [unresolvable ids]) for the ids on a canvas.

        Only what the canvas's owner may read resolves - a canvas is client-written JSON, so
        an id of someone else's draft on it must not export that draft's CWL or bind a step
        to it. Such an id is missing like a deleted one (the readability rule of
        registry.is_readable_by, compared by id: the draft's creator may not be loaded)."""
        components: dict[str, Component] = {}
        missing: list[str] = []

        for raw_id in dict.fromkeys(component_ids):
            try:
                component_id = uuid.UUID(raw_id)
            except (ValueError, AttributeError, TypeError):
                missing.append(str(raw_id))
                continue
            component = await self.uow.components.find_by_id(component_id)
            readable = component is not None and (
                lifecycle.is_public(component) or component.created_by_id == draft.created_by_id
            )
            if not readable:
                missing.append(str(raw_id))
            else:
                components[raw_id] = component
        return components, missing

    @staticmethod
    def _to_port_spec(component: Component) -> PortSpec:
        # uniform over the composite: a nested workflow exposes its ports exactly like a tool
        spec = PortSpec(name=component.name, ontology_url=component.ontology_url, version=component.version)
        declarations = extract_input_declarations(component.cwl_content)
        output_types = extract_output_types(component.cwl_content)
        spec.secondary_files = extract_input_secondary_files(component.cwl_content)
        for parameter in component.parameters:
            if parameter.format and _is_file_type(parameter.cwl_type):
                spec.formats[parameter.name] = parameter.format
            if parameter.direction == ParameterDirection.OUTPUT:
                spec.outputs[parameter.name] = output_types.get(parameter.name) or parameter.cwl_type
            elif _is_file_type(parameter.cwl_type):
                spec.file_inputs[parameter.name] = parameter.cwl_type
            else:
                spec.config_inputs[parameter.name] = parameter.cwl_type
                if parameter.name in declarations:
                    declared_type, default = declarations[parameter.name]
                    spec.config_types[parameter.name] = declared_type
                    if default is not None:
                        spec.config_defaults[parameter.name] = default
        return spec

    async def export_to_zip(self, draft: WorkflowDraft) -> tuple[str, bytes]:
        """Generate the main Workflow CWL plus one file per step and its job file, zipped.

        A node running a workflow brings its whole tree along - the nested pipeline, the
        step documents below it and anything they import - in a folder of its own, where
        its `run:` lines resolve (see ArchiveLayout).

        Returns (filename, zip_bytes). Raises ExportValidationError for anything that
        makes the canvas unexportable.
        """
        generated = await self._build_workflow_document(draft)
        step_ids = assign_step_ids(generated.ordered_nodes, generated.ports)
        # the archive's copy of the document: a node running a workflow points into its folder
        steps = {step_id: dict(step) for step_id, step in generated.document["steps"].items()}
        layout = ArchiveLayout()
        try:
            for node in generated.ordered_nodes:
                cid = node_component_id(node)
                step = steps[step_ids[node["id"]]]
                step["run"] = layout.place(generated.components[cid], step["run"], "")
        except ConflictingTreeFileError as err:
            # two versions of one lineage get files of their own (run_filenames) - what is left
            # is two components that import different files under one path
            what = "imported files" if err.imported else "documents"
            raise ExportValidationError(
                f"Two different {what} on the canvas need the path '{err.path}' in one archive"
            ) from err
        files = self.components_service.laid_out_documents(layout)
        filename, zip_bytes = assemble_cwl_zip(
            draft.name,
            render_workflow_cwl({**generated.document, "steps": steps}),
            files,
            sorted(layout.imported.items()),
            inputs_yaml=generate_workflow_inputs_yaml(draft.name, generated.document),
        )
        logger.info(f"Generated archive for draft {draft.id}: {len(files)} step file(s)")
        return filename, zip_bytes

    async def export_inputs_yaml(self, draft: WorkflowDraft) -> tuple[str, str]:
        """The job file for the exported workflow - one placeholder per workflow input.

        Returns (filename, yaml). Built from the same document as export_to_zip, so it
        always matches the .cwl that export produces.
        """
        generated = await self._build_workflow_document(draft)
        return (
            f"{safe_workflow_slug(draft.name)}-inputs.yaml",
            generate_workflow_inputs_yaml(draft.name, generated.document),
        )

    async def validate(self, draft: WorkflowDraft) -> list[CanvasProblem]:
        """Everything wrong with the saved canvas - the blocking problems export and sync
        refuse over, and the warnings the builder asks the user to confirm. Asks the format
        service about the connections, so it must not run inside a unit of work."""
        return (await self._check_canvas(draft)).problems

    async def _check_canvas(self, draft: WorkflowDraft) -> _CheckedCanvas:
        try:
            nodes, edges = parse_canvas(draft.canvas_state)
        except CanvasFormatError as err:
            return _CheckedCanvas([CanvasProblem(CanvasProblemType.UNREADABLE_CANVAS, str(err))], [], [], None, {})
        if not nodes:
            # nothing else is worth reporting against an empty canvas
            problem = CanvasProblem(CanvasProblemType.NO_NODES, "The canvas is empty. Add at least one component.")
            return _CheckedCanvas([problem], nodes, edges, None, {})

        linked = {n["id"]: cid for n in nodes if (cid := node_component_id(n)) is not None}
        components, _missing = await self._resolve_components(draft, list(linked.values()))
        # node id -> its component, None for a node whose component doesn't resolve
        node_components = {n["id"]: components.get(linked.get(n["id"], "")) for n in nodes}

        problems = [
            *name_problems(draft.name),
            *component_problems(nodes, node_components, set(linked)),
            *disconnected_problems(nodes, edges, node_components),
            *shared_input_problems(nodes, edges, node_components),
        ]
        ordered_nodes: list[dict[str, Any]] | None
        try:
            ordered_nodes = topological_sort(nodes, edges)
        except CanvasCycleError as err:
            ordered_nodes = None
            problems.append(CanvasProblem(CanvasProblemType.CYCLE, str(err)))

        canvas_wires = wires(nodes, edges, node_components)
        checks = await self.compatibility_service.check_port_pairs([w.ports for w in canvas_wires])
        problems += [p for w, c in zip(canvas_wires, checks, strict=True) if (p := connection_problem(w, c))]
        problems += unconnected_input_problems(nodes, edges, node_components)
        return _CheckedCanvas(problems, nodes, edges, ordered_nodes, components)

    async def _build_workflow_document(self, draft: WorkflowDraft, for_sync: bool = False) -> _GeneratedWorkflow:
        """The draft's canvas as a Workflow document, plus what it was built from. Raises
        ExportValidationError when validate finds anything blocking - for a sync, by its
        stricter rule - so a canvas written straight through the API gets no further than
        one from the builder."""
        checked = await self._check_canvas(draft)
        blocking = checked.blocking(for_sync)
        if blocking or checked.ordered_nodes is None:
            raise ExportValidationError(" ".join(p.message for p in blocking))

        components = checked.components
        for component in components.values():
            await self.components_service.load_tree(component)
        ports = {cid: self._to_port_spec(component) for cid, component in components.items()}

        document = build_workflow_document(
            workflow_name=draft.name,
            ordered_nodes=checked.ordered_nodes,
            edges=checked.edges,
            ports=ports,
            has_subworkflows=any(c.is_workflow for c in components.values()),
        )
        return _GeneratedWorkflow(document, checked.ordered_nodes, components, ports)

    async def sync_to_my_components(self, draft: WorkflowDraft) -> Component:
        """Mirror the draft's generated archive into the user's My Components list.

        Not the same as making a workflow public - that stays a separate, explicit action
        on its My Components page (WorkflowsService.publish). This only materialises the
        canvas as a DRAFT workflow.

        Deliberately separate from export: downloading a file should not create rows.
        Idempotent per draft - the Builder calls this on every Save, so the first call
        creates the workflow and later ones re-sync it (see
        WorkflowsService.upsert_from_draft) rather than piling up near-duplicates.

        Each step is bound to exactly the component its node was dropped from - the canvas
        already knows, so nothing is matched by file name.
        """
        generated = await self._build_workflow_document(draft, for_sync=True)
        step_ids = assign_step_ids(generated.ordered_nodes, generated.ports)
        bindings = [
            StepBinding(
                step_id=step_ids[node["id"]],
                # what the generated document runs it as - see run_filenames
                run_reference=generated.document["steps"][step_ids[node["id"]]]["run"],
                component_id=uuid.UUID(node_component_id(node)),
            )
            for node in generated.ordered_nodes
        ]

        pipeline_content = render_workflow_cwl(generated.document)
        # before the transaction opens - it asks the format service for port labels
        ports = await self.components_service.read_ports(pipeline_content, "Workflow", ComponentSource.WORKFLOW_BUILDER)
        async with self.uow:
            workflow = await self.workflows_service.upsert_from_draft(
                pipeline_content=pipeline_content,
                ports=ports,
                bindings=bindings,
                name=draft.name,
                # the link the UI follows back into the builder, and the key this upsert is on
                draft_id=draft.id,
                # the canvas's owner - drafts are owner-only, so that is who saved it
                created_by_id=draft.created_by_id,
            )
            await self.uow.commit()
        workflow = await self.components_service.reload(workflow)
        logger.info(f"Synced draft {draft.id} into My Components as workflow {workflow.id}")
        return workflow

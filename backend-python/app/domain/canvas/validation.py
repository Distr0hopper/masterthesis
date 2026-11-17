from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.domain.compatibility.port import Port, data_inputs
from app.domain.compatibility.port_check import ConnectionStatus, PortCheck, connection_ports
from app.domain.models.component import Component

#: the name the builder gives a canvas nobody has named yet
DEFAULT_WORKFLOW_NAME = "untitled-workflow"


class CanvasProblemType(StrEnum):
    UNREADABLE_CANVAS = "unreadable-canvas"
    NO_NODES = "no-nodes"
    UNRESOLVED_COMPONENT = "unresolved-component"
    MISSING_COMPONENT = "missing-component"
    CYCLE = "cycle"
    #: two edges into one input - CWL takes one source per step input
    SHARED_INPUT = "shared-input"
    INCOMPATIBLE_CONNECTION = "incompatible-connection"
    # warnings from here on: valid CWL, just worth a second look
    DISCONNECTED_NODE = "disconnected-node"
    UNVERIFIED_CONNECTION = "unverified-connection"
    UNCONNECTED_INPUT = "unconnected-input"
    #: a warning for an export, but it blocks a sync - see CanvasProblem.blocks_sync
    DEFAULT_NAME = "default-name"


#: warnings for an export that still stop a sync - see CanvasProblem.blocks_sync
_SYNC_BLOCKERS = frozenset({CanvasProblemType.DEFAULT_NAME})

_WARNINGS = frozenset(
    {
        CanvasProblemType.DISCONNECTED_NODE,
        CanvasProblemType.UNVERIFIED_CONNECTION,
        CanvasProblemType.UNCONNECTED_INPUT,
        CanvasProblemType.DEFAULT_NAME,
    }
)


@dataclass(frozen=True)
class CanvasProblem:
    type: CanvasProblemType
    message: str
    #: the canvas node it is about, so the builder can point at it
    node_id: str | None = None
    #: the canvas edge it is about
    edge_id: str | None = None

    @property
    def blocking(self) -> bool:
        """Whether it stops export (and sync) - a warning only asks to confirm."""
        return self.type not in _WARNINGS

    @property
    def blocks_sync(self) -> bool:
        """Whether it stops a sync: everything that stops an export, and the placeholder name.
        A sync makes the canvas a workflow in My Components, and its name the lineage's -
        fixed once a version is public, so a placeholder must never become one. An exported
        archive's name matters to nobody."""
        return self.blocking or self.type in _SYNC_BLOCKERS


@dataclass(frozen=True)
class Wire:
    """A canvas edge between two resolved nodes, with the ports it joins - or the verdict
    when one of them doesn't exist."""

    edge_id: str | None
    source_name: str
    target_name: str
    ports: tuple[Port, Port] | PortCheck


def node_name(node: dict[str, Any], component: Component | None = None) -> str:
    """How a node reads in a message: its canvas label, else its component's name. A
    missing component contributes nothing - it may be someone else's draft."""
    data = node.get("data")
    label = data.get("label") if isinstance(data, dict) else None
    if isinstance(label, str) and label:
        return f'"{label}"'
    return f'"{component.name}"' if component is not None else "A component"


def _on_canvas(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The edges whose both ends are nodes on the canvas - the only ones export wires up."""
    node_ids = {n["id"] for n in nodes}
    return [e for e in edges if e.get("source") in node_ids and e.get("target") in node_ids]


def name_problems(name: str) -> list[CanvasProblem]:
    if name.strip() not in ("", DEFAULT_WORKFLOW_NAME):
        return []
    return [
        CanvasProblem(
            CanvasProblemType.DEFAULT_NAME,
            f'The workflow is still called "{DEFAULT_WORKFLOW_NAME}" - give it a name of its own. '
            "It is not saved to My Components under this one.",
        )
    ]


def component_problems(
    nodes: list[dict[str, Any]], node_components: Mapping[str, Component | None], linked: set[str]
) -> list[CanvasProblem]:
    """A node without a component, or whose component no longer resolves for the canvas's
    owner. `linked` are the ids of the nodes that name a component at all."""
    problems: list[CanvasProblem] = []
    for node in nodes:
        if node["id"] not in linked:
            problems.append(
                CanvasProblem(
                    CanvasProblemType.UNRESOLVED_COMPONENT,
                    f"{node_name(node)} has no linked component in the repository.",
                    node_id=node["id"],
                )
            )
        elif node_components.get(node["id"]) is None:
            problems.append(
                CanvasProblem(
                    CanvasProblemType.MISSING_COMPONENT,
                    f"{node_name(node)} was deleted from the repository. "
                    "Remove it from the canvas or replace it with another component.",
                    node_id=node["id"],
                )
            )
    return problems


def disconnected_problems(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], node_components: Mapping[str, Component | None]
) -> list[CanvasProblem]:
    """A node no edge touches - valid CWL, it just runs beside the rest, but almost always one
    that was dropped and forgotten, so it is reported to make it a deliberate choice."""
    # a single-node workflow is legitimately edge-free, so only flag islands in a graph
    if len(nodes) < 2:
        return []
    connected = {end for e in _on_canvas(nodes, edges) for end in (e["source"], e["target"])}
    return [
        CanvasProblem(
            CanvasProblemType.DISCONNECTED_NODE,
            f"{node_name(node, node_components.get(node['id']))} is not connected to any other component.",
            node_id=node["id"],
        )
        for node in nodes
        if node["id"] not in connected
    ]


def unconnected_input_problems(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], node_components: Mapping[str, Component | None]
) -> list[CanvasProblem]:
    """A File input nothing feeds becomes an input of the whole workflow - valid CWL, but
    usually a forgotten wire, so it is reported to make it a deliberate choice."""
    filled = {(e["target"], e.get("targetHandle")) for e in _on_canvas(nodes, edges)}
    problems: list[CanvasProblem] = []
    for node in nodes:
        component = node_components.get(node["id"])
        if component is None:
            continue
        for port in data_inputs([Port.of(component, p) for p in component.parameters]):
            if (node["id"], port.name) not in filled:
                problems.append(
                    CanvasProblem(
                        CanvasProblemType.UNCONNECTED_INPUT,
                        f'{node_name(node, component)} input "{port.name}" is not connected - '
                        "it will become an input of the whole workflow.",
                        node_id=node["id"],
                    )
                )
    return problems


def shared_input_problems(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], node_components: Mapping[str, Component | None]
) -> list[CanvasProblem]:
    """An input more than one edge feeds. The builder refuses the second edge, but a canvas
    written straight through the API may carry one, and export would wire up only one of
    them - so it blocks rather than silently dropping a connection."""
    by_id = {n["id"]: n for n in nodes}
    feeding: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for edge in _on_canvas(nodes, edges):
        if edge.get("targetHandle"):
            feeding.setdefault((edge["target"], edge["targetHandle"]), []).append(edge)
    return [
        CanvasProblem(
            CanvasProblemType.SHARED_INPUT,
            f'{node_name(by_id[target], node_components.get(target))} input "{port_name}" is fed by '
            f"{len(fed_by)} connections - an input takes only one. Remove all but one of them.",
            node_id=target,
            edge_id=fed_by[1].get("id") if isinstance(fed_by[1].get("id"), str) else None,
        )
        for (target, port_name), fed_by in feeding.items()
        if len(fed_by) > 1
    ]


def wires(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], node_components: Mapping[str, Component | None]
) -> list[Wire]:
    """Every edge between two nodes whose component resolved - an edge touching a missing
    one is already reported through that node."""
    by_id = {n["id"]: n for n in nodes}
    result: list[Wire] = []
    for edge in _on_canvas(nodes, edges):
        source, target = node_components.get(edge["source"]), node_components.get(edge["target"])
        if source is None or target is None:
            continue
        result.append(
            Wire(
                edge_id=edge.get("id") if isinstance(edge.get("id"), str) else None,
                source_name=node_name(by_id[edge["source"]], source),
                target_name=node_name(by_id[edge["target"]], target),
                ports=connection_ports(source, edge.get("sourceHandle"), target, edge.get("targetHandle")),
            )
        )
    return result


def connection_problem(wire: Wire, check: PortCheck) -> CanvasProblem | None:
    """An incompatible connection blocks; an unverified one is allowed, but flagged."""
    if check.status == ConnectionStatus.COMPATIBLE:
        return None
    problem_type = (
        CanvasProblemType.INCOMPATIBLE_CONNECTION
        if check.status == ConnectionStatus.INCOMPATIBLE
        else CanvasProblemType.UNVERIFIED_CONNECTION
    )
    return CanvasProblem(
        problem_type, f"{wire.source_name} → {wire.target_name}: {check.message}", edge_id=wire.edge_id
    )

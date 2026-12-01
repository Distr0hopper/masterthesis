from typing import Any

from app.domain.canvas.validation import (
    CanvasProblem,
    CanvasProblemType,
    Wire,
    component_problems,
    connection_problem,
    disconnected_problems,
    name_problems,
    shared_input_problems,
    unconnected_input_problems,
    wires,
)
from app.domain.compatibility.port_check import PortCheck, UnverifiedReason
from app.domain.models.parameter import ParameterDirection
from tests.db_factories import port, tool

SOURCE = tool("read-tracks", None, ports=(port("out", ParameterDirection.OUTPUT),))
SINK = tool("clean-tracks", None, ports=(port("in", ParameterDirection.INPUT), port("extra", ParameterDirection.INPUT)))


def node(node_id: str, label: str | None = None) -> dict[str, Any]:
    return {"id": node_id, "data": {"label": label} if label else {}}


def edge(source: str, target: str, source_handle: str = "out", target_handle: str = "in") -> dict[str, Any]:
    return {
        "id": f"{source}-{target}",
        "source": source,
        "target": target,
        "sourceHandle": source_handle,
        "targetHandle": target_handle,
    }


def types(problems: list[CanvasProblem]) -> list[CanvasProblemType]:
    return [p.type for p in problems]


def test_only_a_blank_or_default_name_is_flagged_and_it_blocks_only_a_sync() -> None:
    assert name_problems("Track pipeline") == []
    for name in ("untitled-workflow", "  "):
        [problem] = name_problems(name)
        assert problem.type == CanvasProblemType.DEFAULT_NAME
        # an export goes through; the name of a lineage may not be a placeholder
        assert not problem.blocking
        assert problem.blocks_sync


def test_a_node_without_a_component_and_one_whose_component_is_gone_both_block() -> None:
    nodes = [node("a", "Reader"), node("b"), node("c")]
    problems = component_problems(nodes, {"a": SOURCE, "b": None, "c": None}, linked={"a", "b"})

    assert types(problems) == [CanvasProblemType.MISSING_COMPONENT, CanvasProblemType.UNRESOLVED_COMPONENT]
    assert [p.node_id for p in problems] == ["b", "c"]
    # a gone component is never named - it may be someone else's draft
    assert problems[0].message.startswith("A component was deleted")
    assert all(p.blocking for p in problems)


def test_a_gone_component_is_named_by_the_label_the_builder_stored_on_its_node() -> None:
    # the builder stores the component's name as the node's label when it is dropped
    [problem] = component_problems([node("b", "clean-tracks")], {"b": None}, linked={"b"})

    assert problem.message.startswith('"clean-tracks" was deleted')


def test_islands_are_a_warning_and_a_single_node_is_none() -> None:
    components = {"a": SOURCE, "b": SINK, "c": SINK}
    assert disconnected_problems([node("a")], [], components) == []

    # an edge to a node no longer on the canvas connects nothing
    problems = disconnected_problems([node("a"), node("b"), node("c")], [edge("a", "b"), edge("c", "gone")], components)
    assert [p.node_id for p in problems] == ["c"]
    assert problems[0].message == '"clean-tracks" is not connected to any other component.'
    # valid CWL - the node just runs beside the rest
    assert not problems[0].blocking


def test_every_unfed_file_input_is_a_warning() -> None:
    problems = unconnected_input_problems([node("a"), node("b")], [edge("a", "b")], {"a": SOURCE, "b": SINK})

    assert types(problems) == [CanvasProblemType.UNCONNECTED_INPUT]
    assert '"extra"' in problems[0].message
    assert not problems[0].blocking


def test_an_input_fed_by_two_edges_blocks_once_per_input() -> None:
    nodes = [node("a"), node("c"), node("b")]
    components = {"a": SOURCE, "c": SOURCE, "b": SINK}
    # the builder refuses the second edge; a canvas written through the API may still carry one
    edges = [edge("a", "b"), edge("c", "b"), edge("a", "b", target_handle="extra") | {"id": "a-b-extra"}]

    [problem] = shared_input_problems(nodes, edges, components)

    assert (problem.type, problem.node_id, problem.edge_id) == (CanvasProblemType.SHARED_INPUT, "b", "c-b")
    assert problem.message.startswith('"clean-tracks" input "in" is fed by 2 connections')
    assert problem.blocking
    # an edge to a node no longer on the canvas feeds nothing
    assert shared_input_problems(nodes, [edge("a", "b"), edge("gone", "b")], components) == []


def test_wires_skip_edges_touching_a_missing_component_and_flag_unknown_ports() -> None:
    nodes = [node("a"), node("b"), node("c")]
    found = wires(
        nodes,
        [edge("a", "b"), edge("a", "c"), edge("a", "b", target_handle="renamed")],
        {"a": SOURCE, "b": SINK, "c": None},
    )

    assert [w.edge_id for w in found] == ["a-b", "a-b"]
    assert isinstance(found[0].ports, tuple)
    assert found[1].ports == PortCheck.incompatible("Unknown port - the component may have changed.")


def test_an_incompatible_connection_blocks_and_an_unverified_one_warns() -> None:
    wire = Wire(edge_id="e0", source_name='"a"', target_name='"b"', ports=PortCheck.compatible())

    assert connection_problem(wire, PortCheck.compatible()) is None
    incompatible = connection_problem(wire, PortCheck.incompatible("Incompatible types - File cannot feed File[]"))
    unverified = connection_problem(wire, PortCheck.unverified(UnverifiedReason.MISSING_FORMATS))
    assert incompatible is not None and unverified is not None
    assert (incompatible.type, incompatible.blocking, incompatible.edge_id) == (
        CanvasProblemType.INCOMPATIBLE_CONNECTION,
        True,
        "e0",
    )
    assert incompatible.message == '"a" → "b": Incompatible types - File cannot feed File[]'
    assert (unverified.type, unverified.blocking) == (CanvasProblemType.UNVERIFIED_CONNECTION, False)

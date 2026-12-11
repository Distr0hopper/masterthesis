from dataclasses import replace

from app.domain.compatibility.port import FormatLookup, FormatPair, Port, no_lookup
from app.domain.compatibility.port_check import ConnectionStatus, check_ports, cwl_types_compatible, format_pair_for
from app.domain.models.component import Component
from app.domain.models.parameter import ParameterDirection

#: the ports a step wires its `run:` to by name - (inputs its `in:` feeds, outputs its `out:` takes)
Wiring = tuple[list[str], list[str]]


def is_optional_type(cwl_type: str) -> bool:
    """`File?`, or a union with null (stored as `null,File`) - the runner passes null when unwired."""
    normalized = cwl_type.replace(" ", "").lower()
    return normalized.endswith("?") or "null" in normalized.split(",")


def _ports(component: Component) -> dict[tuple[ParameterDirection, str], Port]:
    return {(p.direction, p.name): Port.of(component, p) for p in component.parameters}


def _pairs(replacement: Component, wiring: Wiring, original: list[Port] | None) -> list[tuple[str, Port, Port]]:
    """(label, source, target) for every wired port both the original and the replacement
    have. What fed the original's input now feeds the replacement's; the replacement's
    output now feeds wherever the original's did - so each pair reads as a connection."""
    if original is None:
        return []
    ports = _ports(replacement)
    before = {(p.direction, p.name): p for p in original}
    wired_inputs, wired_outputs = wiring
    pairs: list[tuple[str, Port, Port]] = []
    for name in dict.fromkeys(wired_inputs):
        key = (ParameterDirection.INPUT, name)
        if key in before and key in ports:
            pairs.append((f"input '{name}'", replace(before[key], direction=ParameterDirection.OUTPUT), ports[key]))
    for name in dict.fromkeys(wired_outputs):
        key = (ParameterDirection.OUTPUT, name)
        if key in before and key in ports:
            pairs.append((f"output '{name}'", ports[key], replace(before[key], direction=ParameterDirection.INPUT)))
    return pairs


def format_questions(replacement: Component, wiring: Wiring, original: list[Port] | None) -> set[FormatPair]:
    """What step_fit_problems has to ask the format service - answered before it runs."""
    return {
        pair for _, source, target in _pairs(replacement, wiring, original) if (pair := format_pair_for(source, target))
    }


def step_fit_problems(
    replacement: Component, wiring: Wiring, original: list[Port] | None, lookup: FormatLookup = no_lookup
) -> list[str]:
    """Why `replacement` can't run a step the workflow wires by `wiring`. The stored
    workflow keeps the step's `in:`/`out:` as they are, so each of these would only break
    it in the runner:

    - a wired port the replacement doesn't have
    - a required input of the replacement - no default, not optional - the step doesn't wire
    - a wired port whose type or format doesn't fit `original`, the ports the step was
      written for. Decided by the builder's rules (check_ports): only a definite misfit
      counts - a port without a format, or a format the service couldn't check, passes.
      Unlike in the builder, this holds for an output without a format too, since one side
      of each pair only stands in for the port at the other end.
      Without `original` (a step bound to nothing yet) this one is skipped.
    """
    ports = _ports(replacement)
    wired_inputs, wired_outputs = wiring
    problems = [
        *(
            f"input '{n}' does not exist"
            for n in dict.fromkeys(wired_inputs)
            if (ParameterDirection.INPUT, n) not in ports
        ),
        *(
            f"output '{n}' does not exist"
            for n in dict.fromkeys(wired_outputs)
            if (ParameterDirection.OUTPUT, n) not in ports
        ),
    ]
    problems += [
        f"input '{p.name}' is required, but the step does not wire it"
        for p in replacement.parameters
        if p.direction == ParameterDirection.INPUT
        and p.name not in wired_inputs
        and p.default_value is None
        and not is_optional_type(p.cwl_type)
    ]
    for label, source, target in _pairs(replacement, wiring, original):
        if source.is_data or target.is_data:
            if not source.format:
                # one side of each pair is a port of `original`, which only stands in for the
                # port at the other end of the connection - a missing format there is unknown,
                # not a file without one, so check_ports' refusal of such a file doesn't apply
                target = replace(target, format=None, ontology_url=None)
            verdict = check_ports(source, target, lookup)
            if verdict.status == ConnectionStatus.INCOMPATIBLE:
                problems.append(f"{label}: {verdict.message}")
        elif not cwl_types_compatible(source.cwl_type, target.cwl_type):
            problems.append(f"{label}: Incompatible types - {source.cwl_type} cannot feed {target.cwl_type}")
    return problems

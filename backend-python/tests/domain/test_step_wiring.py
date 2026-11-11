"""Whether a component chosen for a step fits how the stored workflow wires that step: the
wired ports exist, nothing required is left unwired, and types and formats fit what the
step was written for."""

from app.domain.compatibility.port import FormatPair, Port
from app.domain.compatibility.step_wiring import format_questions, is_optional_type, step_fit_problems
from app.domain.models.parameter import Parameter, ParameterDirection
from tests.db_factories import EO, EO_FORMAT, port, tool

IN, OUT = ParameterDirection.INPUT, ParameterDirection.OUTPUT
#: the step `clean` wires input `tracks` and output `cleaned`
WIRING = (["tracks"], ["cleaned"])


def ports_of(*parameters: Parameter) -> list[Port]:
    """The ports a step was written for - what the archive's file declared."""
    return [Port(p.name, p.cwl_type, p.direction, p.format, ontology_url=EO if p.format else None) for p in parameters]


ORIGINAL = ports_of(port("tracks", IN, "GeoJSON"), port("cleaned", OUT, "GeoJSON"))


def test_a_component_with_the_same_ports_fits() -> None:
    same = tool("clean", None, ports=(port("tracks", IN, "GeoJSON"), port("cleaned", OUT, "GeoJSON")))
    assert step_fit_problems(same, WIRING, ORIGINAL) == []


def test_a_wired_port_the_component_lacks_does_not_fit() -> None:
    other = tool("clean", None, ports=(port("input_rds", IN), port("cleaned", OUT)))
    # its own input is required, so it is left unwired as well
    assert step_fit_problems(other, WIRING, ORIGINAL) == [
        "input 'tracks' does not exist",
        "input 'input_rds' is required, but the step does not wire it",
    ]


def test_a_required_input_the_step_does_not_wire_does_not_fit() -> None:
    needs_more = tool(
        "clean",
        None,
        ports=(
            port("tracks", IN, "GeoJSON"),
            port("cleaned", OUT, "GeoJSON"),
            port("threshold", IN, cwl_type="double"),
            # unwired, but the runner copes: optional, or with a default
            port("label", IN, cwl_type="string?"),
            port("mode", IN, cwl_type="null,string"),
            Parameter(name="window", cwl_type="int", default_value="5", direction=IN),
        ),
    )
    assert step_fit_problems(needs_more, WIRING, ORIGINAL) == [
        "input 'threshold' is required, but the step does not wire it"
    ]


def test_a_wired_port_of_another_type_does_not_fit() -> None:
    original = ports_of(port("tracks", IN), port("cleaned", OUT), port("speed", IN, cwl_type="double"))
    other_types = tool(
        "clean",
        None,
        ports=(port("tracks", IN, cwl_type="string"), port("cleaned", OUT), port("speed", IN, cwl_type="int")),
    )
    assert step_fit_problems(other_types, (["tracks", "speed"], ["cleaned"]), original) == [
        "input 'tracks': Incompatible types - File cannot feed string",
        "input 'speed': Incompatible types - double cannot feed int",
    ]


def test_only_a_definite_format_misfit_does_not_fit() -> None:
    raster = tool("clean", None, ports=(port("tracks", IN, "GeoTIFF"), port("cleaned", OUT, "GeoJSON")))
    question = FormatPair(EO_FORMAT + "GeoJSON", EO_FORMAT + "GeoTIFF", EO)
    assert format_questions(raster, WIRING, ORIGINAL) == {question}

    # the format service says GeoJSON can't feed GeoTIFF
    assert step_fit_problems(raster, WIRING, ORIGINAL, {question: False}.get) == [
        f"input 'tracks': Incompatible formats - {EO_FORMAT}GeoJSON cannot feed {EO_FORMAT}GeoTIFF"
    ]
    # it could not answer, or a port has no format at all - unverified, not refused
    assert step_fit_problems(raster, WIRING, ORIGINAL) == []
    untyped = tool("clean", None, ports=(port("tracks", IN), port("cleaned", OUT)))
    assert step_fit_problems(untyped, WIRING, ORIGINAL) == []


def test_an_output_has_to_fit_where_the_original_one_went() -> None:
    other_output = tool("clean", None, ports=(port("tracks", IN, "GeoJSON"), port("cleaned", OUT, "GeoTIFF")))
    question = FormatPair(EO_FORMAT + "GeoTIFF", EO_FORMAT + "GeoJSON", EO)
    assert format_questions(other_output, WIRING, ORIGINAL) == {question}
    assert len(step_fit_problems(other_output, WIRING, ORIGINAL, {question: False}.get)) == 1


def test_without_what_the_step_was_written_for_only_names_and_required_inputs_count() -> None:
    other_types = tool("clean", None, ports=(port("tracks", IN, cwl_type="string"), port("cleaned", OUT)))
    assert step_fit_problems(other_types, WIRING, None) == []


def test_optional_types() -> None:
    assert is_optional_type("File?") and is_optional_type("null,File") and is_optional_type("string[]?")
    assert not is_optional_type("File") and not is_optional_type("string[]")

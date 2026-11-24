import yaml

from app.domain.models.parameter import Parameter, ParameterDirection
from app.infrastructure.cwl.cwl_parser import (
    extract_input_secondary_files,
    extract_output_types,
    extract_parameters,
    generate_inputs_yaml,
    inject_cwl_version,
    inject_description,
    same_cwl_content,
)

TOOL = "cwlVersion: v1.2\nclass: CommandLineTool\nbaseCommand: [echo]\ninputs: {}\noutputs: {}\n"
UMLAUTS = "Hier ist eine äußerst längere Description mit vielen Umlauten wie Öl, Übung und Grüße"


def test_description_keeps_umlauts_readable() -> None:
    cwl = inject_description(TOOL, UMLAUTS)
    assert UMLAUTS in cwl
    assert "\\x" not in cwl
    assert yaml.safe_load(cwl)["doc"] == UMLAUTS


def test_escaped_doc_from_older_uploads_comes_out_readable() -> None:
    # CWL stored before the fix carries the escaped form - it must download readable now
    stored = TOOL + 'doc: "Hier ist eine \\xE4u\\xDFerst l\\xE4ngere Description"\n'
    cwl = inject_description(stored, "Hier ist eine äußerst längere Description")
    assert "äußerst längere" in cwl
    assert "\\x" not in cwl


def test_a_document_already_carrying_the_description_comes_back_byte_for_byte() -> None:
    stored = TOOL + "doc: Cleans the track  # written by hand\n"
    assert inject_description(stored, "Cleans the track") == stored
    assert inject_description(TOOL + "# no doc\n", None) == TOOL + "# no doc\n"


def test_an_edited_description_replaces_the_stored_doc() -> None:
    cwl = inject_description(TOOL + "doc: Old\n", "New")
    assert yaml.safe_load(cwl)["doc"] == "New"
    assert "doc" not in yaml.safe_load(inject_description(TOOL + "doc: Old\n", None))


def test_cwl_version_injection_keeps_umlauts_readable() -> None:
    cwl = inject_cwl_version(TOOL.replace("cwlVersion: v1.2\n", "") + f"doc: {UMLAUTS}\n", "v1.2")
    assert UMLAUTS in cwl
    assert "\\x" not in cwl


def test_inputs_yaml_keeps_umlauts_in_string_defaults() -> None:
    parameter = Parameter(name="label", cwl_type="string", default_value="Grüße", direction=ParameterDirection.INPUT)
    inputs = generate_inputs_yaml([parameter], "tool", 1)
    assert "label: Grüße" in inputs


def test_defaults_are_stored_the_way_the_builder_reads_them() -> None:
    tool = TOOL.replace(
        "inputs: {}",
        "inputs:\n"
        "  keep: {type: boolean, default: true}\n"
        "  speed: {type: double, default: 20.5}\n"
        "  ids: {type: 'string[]', default: [a, b]}\n"
        "  unit: {type: string, default: m}",
    )
    defaults = {p.name: p.default_value for p in extract_parameters(tool)}
    # JSON for anything that isn't text - `true`, never Python's `True`
    assert defaults == {"keep": "true", "speed": "20.5", "ids": '["a", "b"]', "unit": "m"}


def _input(name: str, cwl_type: str, default: str | None = None, description: str | None = None) -> Parameter:
    return Parameter(
        name=name, cwl_type=cwl_type, default_value=default, description=description, direction=ParameterDirection.INPUT
    )


def test_inputs_yaml_lists_only_inputs() -> None:
    output = Parameter(name="output_rds", cwl_type="File", direction=ParameterDirection.OUTPUT)
    job = yaml.safe_load(generate_inputs_yaml([_input("input_rds", "File"), output], "tool", 1))
    # outputs are cwltool's to write - a placeholder for them would only mislead
    assert job == {"input_rds": {"class": "File", "path": "/path/to/input"}}


def test_inputs_yaml_takes_each_default_typed() -> None:
    parameters = [
        _input("keep", "boolean", "true"),
        # stored before the parser wrote JSON - still read as the boolean it is
        _input("legacy", "boolean", "True"),
        _input("window", "int", "5"),
        _input("speed", "double", "20.5"),
        _input("ids", "string[]", '["a", "b"]'),
    ]
    job = yaml.safe_load(generate_inputs_yaml(parameters, "tool", 1))
    assert job == {"keep": True, "legacy": True, "window": 5, "speed": 20.5, "ids": ["a", "b"]}


def test_an_input_without_a_default_is_left_null_and_says_so() -> None:
    inputs = generate_inputs_yaml([_input("maxspeed", "double"), _input("strict", "boolean")], "tool", 1)
    # no made-up 0 or false that would run silently with the wrong configuration
    assert yaml.safe_load(inputs) == {"maxspeed": None, "strict": None}
    assert "maxspeed: null  # double, no default - set a value" in inputs


def test_an_input_left_null_carries_its_doc() -> None:
    # a MoveApps file setting: the packager's doc says it can't be passed in
    note = "Not supported: a file for this setting cannot be passed in, the app runs without one.\nA CSV of stops"
    inputs = generate_inputs_yaml(
        [_input("stops", "string?", description=note), _input("window", "int", "5", "Ignored")], "tool", 1
    )
    assert (
        "# Not supported: a file for this setting cannot be passed in, the app runs without one.\n"
        "# A CSV of stops\n"
        "stops: null  # string?, no default\n"
    ) in inputs
    # an input with a default needs no explaining
    assert "Ignored" not in inputs
    assert yaml.safe_load(inputs) == {"stops": None, "window": 5}


# --- comparing two CWL texts ------------------------------------------------------------

REFORMATTED_TOOL = """
baseCommand:
  - echo
class: CommandLineTool
cwlVersion: v1.2
inputs: {}
outputs: {}
"""


def test_reformatting_a_document_is_no_change() -> None:
    # reindented, keys reordered, flow list written as block list
    assert same_cwl_content(TOOL, REFORMATTED_TOOL)


def test_changing_what_a_document_says_is_a_change() -> None:
    assert not same_cwl_content(TOOL, TOOL.replace("echo", "cat"))


def test_the_description_doc_is_no_change_of_content() -> None:
    # a downloaded document carries the current description - uploaded again, it is unchanged
    assert same_cwl_content(TOOL, TOOL + "doc: Edited after publishing\n")
    assert same_cwl_content(TOOL + "doc: Old\n", TOOL + "doc: New\n")


def test_the_doc_of_a_port_is_content() -> None:
    with_port = TOOL.replace("inputs: {}", "inputs:\n  x:\n    type: string\n    doc: Old")
    assert not same_cwl_content(with_port, with_port.replace("doc: Old", "doc: New"))


def test_text_that_isnt_yaml_is_compared_as_text() -> None:
    broken = "class: [unclosed"
    assert same_cwl_content(broken, broken)
    assert not same_cwl_content(broken, broken + " ")


def test_the_name_type_shorthand_keeps_its_type() -> None:
    from app.infrastructure.cwl.cwl_parser import extract_parameters

    cwl = """\
cwlVersion: v1.2
class: CommandLineTool
inputs:
  tracks: File
  maybe: File?
  ids: string[]
  speed: {type: double, default: 20}
  bare:
outputs:
  cleaned: File
"""
    types = {(p.name, p.direction): p.cwl_type for p in extract_parameters(cwl)}
    assert types == {
        ("tracks", ParameterDirection.INPUT): "File",
        ("maybe", ParameterDirection.INPUT): "File",
        ("ids", ParameterDirection.INPUT): "string[]",
        ("speed", ParameterDirection.INPUT): "double",
        ("bare", ParameterDirection.INPUT): "string",
        ("cleaned", ParameterDirection.OUTPUT): "File",
    }


def test_output_types_keep_what_the_parameter_flattens() -> None:
    cwl = """\
cwlVersion: v1.2
class: CommandLineTool
inputs: {}
outputs:
  log: File?
  km: {type: double, outputBinding: {glob: result.json}}
  console: stdout
  files: {type: {type: array, items: File}}
"""
    assert extract_output_types(cwl) == {
        "log": "File?",
        "km": "double",
        "console": "stdout",
        "files": {"type": "array", "items": "File"},
    }


def test_output_types_of_a_broken_document_are_empty() -> None:
    assert extract_output_types("outputs: [unclosed") == {}


def test_secondary_files_are_read_as_the_document_declares_them() -> None:
    content = """
cwlVersion: v1.2
class: CommandLineTool
baseCommand: [true]
inputs:
  shapefile:
    type: File
    secondaryFiles: [^.shx, ^.dbf, ^.cpg?]
  lines:
    type: File
    secondaryFiles:
    - pattern: ^.prj
      required: false
  plain:
    type: File
outputs: {}
"""
    found = extract_input_secondary_files(content)
    assert found == {
        "shapefile": ["^.shx", "^.dbf", "^.cpg?"],
        "lines": [{"pattern": "^.prj", "required": False}],
    }
    # plain lists and dicts, not ruamel's - the generator dumps them with PyYAML
    assert type(found["shapefile"]) is list and type(found["lines"][0]) is dict


def test_secondary_files_of_an_unreadable_document_are_none() -> None:
    assert extract_input_secondary_files("not: [valid") == {}

